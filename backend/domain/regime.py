"""Row-wide conditioning-regime proposals.

A proposal files the backing board and conditioning reading of every unsigned
empty frame in a display row, predicts the upper 95% bounds for each corner
lift and each adjacent-corner gap, and — only when every frame stays inside
its limits and the requested climate lies inside the measured envelope —
activates a fresh forecast generation for the whole row at once.

A sign-off or a board exchange that settles first revokes a pending proposal.
A rejected or failed calculation never adds a forecast generation, and a failed
calculation is retried from the stored snapshot rather than re-reading the rack.
"""
from decimal import Decimal
from hashlib import sha256
import json
import re

from pydantic import AliasChoices, BaseModel, ConfigDict, Field, ValidationError, model_validator
from psycopg.types.json import Jsonb

from core.errors import DomainError
from domain.conditioning import Climate, CORNERS, notes
from domain.fits import case, slot
from domain.gp import infer

REF_PATTERN = r"^[A-Z][A-Z0-9-]{2,29}$"


class FrameRequest(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, populate_by_name=True)
    ref: str = Field(pattern=REF_PATTERN, validation_alias=AliasChoices("ref", "fit_ref", "trial_ref"))
    humidity_pct: Decimal | None = Field(
        default=None, ge=25, le=80, decimal_places=2,
        validation_alias=AliasChoices("humidity_pct", "humidity"),
    )
    dwell_hours: Decimal | None = Field(default=None, ge=1, le=96, decimal_places=2)
    board_code: str | None = Field(
        default=None, pattern=r"^[A-Z][A-Z0-9-]{2,23}$",
        validation_alias=AliasChoices("board_code", "board"),
    )


class ProposalRequest(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, populate_by_name=True, extra="allow")
    ref: str | None = Field(default=None, pattern=REF_PATTERN,
                            validation_alias=AliasChoices("ref", "proposal_ref", "code"))
    row_code: str = Field(default="", max_length=60,
                          validation_alias=AliasChoices("row_code", "row", "shelf_code"))
    humidity_pct: Decimal | None = Field(
        default=None, ge=25, le=80, decimal_places=2,
        validation_alias=AliasChoices("humidity_pct", "humidity"),
    )
    dwell_hours: Decimal | None = Field(default=None, ge=1, le=96, decimal_places=2)
    frames: list[FrameRequest] = Field(default_factory=list)
    frame_refs: list[str] = Field(default_factory=list)
    fit_refs: list[str] = Field(default_factory=list)
    trial_refs: list[str] = Field(default_factory=list)

    @model_validator(mode="before")
    @classmethod
    def accept_bare_refs(cls, data):
        if isinstance(data, dict) and isinstance(data.get("frames"), list):
            data = {**data, "frames": [
                {"ref": item} if isinstance(item, str) else item for item in data["frames"]
            ]}
        return data

    @model_validator(mode="after")
    def resolve(self):
        for value in self.frame_refs + self.fit_refs + self.trial_refs:
            if not re.match(REF_PATTERN, value):
                raise ValueError(f"Frame trial reference {value!r} is not valid")
            self.frames.append(FrameRequest(ref=value))
        if not self.frames:
            raise ValueError("A regime proposal needs at least one frame trial")
        for entry in self.frames:
            if entry.humidity_pct is None or entry.dwell_hours is None:
                if self.humidity_pct is None or self.dwell_hours is None:
                    raise ValueError(
                        f"Frame {entry.ref} needs its own humidity and dwell reading, "
                        "or a row-wide humidity and dwell"
                    )
        return self


def climate_for(proposal, entry):
    humidity = entry.humidity_pct if entry.humidity_pct is not None else proposal.humidity_pct
    dwell = entry.dwell_hours if entry.dwell_hours is not None else proposal.dwell_hours
    try:
        return Climate(humidity_pct=humidity, dwell_hours=dwell)
    except ValidationError as exc:
        raise DomainError(409, exc.errors()[0]["msg"]) from None


def snapshot(conn, board_code):
    return [
        {
            "humidity_pct": float(note["humidity_pct"]),
            "dwell_hours": float(note["dwell_hours"]),
            "northwest_mm": float(note["northwest_mm"]),
            "northeast_mm": float(note["northeast_mm"]),
            "southwest_mm": float(note["southwest_mm"]),
            "southeast_mm": float(note["southeast_mm"]),
            "measured_by": note["measured_by"],
        }
        for note in notes(conn, board_code)
    ]


def digest(readings):
    return sha256(json.dumps(readings, sort_keys=True).encode()).hexdigest()


def enqueue_job(conn, proposal_id):
    from core.jobs import enqueue

    return enqueue(conn, "predict_regime_proposal", {"proposal_id": proposal_id})


def auto_ref(conn):
    for number in range(1, 10000):
        candidate = f"REG-{number:04d}"
        if conn.execute(
            "SELECT 1 FROM regime_proposals WHERE ref=%s", (candidate,),
        ).fetchone() is None:
            return candidate
    raise DomainError(409, "No free conditioning-regime proposal reference")


def load(conn, proposal_id):
    row = conn.execute("SELECT * FROM regime_proposals WHERE id=%s", (proposal_id,)).fetchone()
    if row is None:
        raise DomainError(404, "Conditioning-regime proposal not found")
    return row


def open_proposal(conn, form, actor):
    snapshots = []
    seen = set()
    for entry in sorted(form.frames, key=lambda item: item.ref):
        if entry.ref in seen:
            raise DomainError(409, "Each frame trial may appear only once in a regime proposal")
        seen.add(entry.ref)
        trial = case(conn, entry.ref, lock=True)
        active = slot(conn, entry.ref)
        if active is None:
            raise DomainError(409, "Frame trial has no active backing board")
        if active["state"] == "signed":
            raise DomainError(409, "A signed frame cannot join a conditioning-regime proposal")
        if entry.board_code is not None and entry.board_code != active["board_code"]:
            raise DomainError(409, "The proposed backing board is not this frame's active board")
        if conn.execute(
            "SELECT 1 FROM regime_proposal_frames WHERE fit_ref=%s AND open", (entry.ref,)
        ).fetchone():
            raise DomainError(409, "Frame already belongs to an open regime proposal")
        opening = conn.execute(
            "SELECT lift_max_mm,edge_spread_max_mm FROM test_frames WHERE code=%s",
            (trial["frame_code"],),
        ).fetchone()
        climate = climate_for(form, entry)
        snapshots.append({
            "fit_ref": entry.ref, "slot_id": active["id"], "board_code": active["board_code"],
            "turn_no": active["turn_no"], "lift_max_mm": opening["lift_max_mm"],
            "edge_spread_max_mm": opening["edge_spread_max_mm"],
            "humidity_pct": climate.humidity_pct, "dwell_hours": climate.dwell_hours,
            "readings": snapshot(conn, active["board_code"]),
        })

    proposal = conn.execute(
        """INSERT INTO regime_proposals (ref,row_code,humidity_pct,dwell_hours,created_by)
           VALUES (%s,%s,%s,%s,%s) RETURNING *""",
        (form.ref, form.row_code, form.humidity_pct, form.dwell_hours, actor),
    ).fetchone()
    for item in snapshots:
        conn.execute(
            """INSERT INTO regime_proposal_frames
               (proposal_id,fit_ref,slot_id,board_code,turn_no,lift_max_mm,edge_spread_max_mm,
                humidity_pct,dwell_hours,note_count,note_digest,readings)
               VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)""",
            (proposal["id"], item["fit_ref"], item["slot_id"], item["board_code"],
             item["turn_no"], item["lift_max_mm"], item["edge_spread_max_mm"],
             item["humidity_pct"], item["dwell_hours"], len(item["readings"]),
             digest(item["readings"]), Jsonb(item["readings"])),
        )
    job = enqueue_job(conn, proposal["id"])
    conn.execute("UPDATE regime_proposals SET job_id=%s WHERE id=%s", (job["id"], proposal["id"]))
    return verdict(conn, proposal["id"])


def analyse(frame):
    """Predict one frame's corner lifts and adjacent-corner gaps from its snapshot.

    Envelope/validation failures are a rejection of the proposal, not a failed
    calculation: they are reported as a non-clear frame.
    """
    try:
        target = Climate(humidity_pct=frame["humidity_pct"], dwell_hours=frame["dwell_hours"])
        fitted = infer(frame["readings"], target)
    except DomainError as exc:
        return {"clear": False, "reason": exc.detail, "corners": [], "edges": [], "sigma": None}
    except ValidationError as exc:
        return {"clear": False, "reason": exc.errors()[0]["msg"],
                "corners": [], "edges": [], "sigma": None}
    lift_limit = Decimal(frame["lift_max_mm"])
    spread_limit = Decimal(frame["edge_spread_max_mm"])
    corners = [
        {"corner": corner, "estimate_mm": mean, "upper_mm": upper,
         "limit_mm": lift_limit, "clear": upper <= float(lift_limit)}
        for corner, mean, upper in zip(CORNERS, fitted.means, fitted.bounds())
    ]
    edges = [
        {"edge": edge, "estimate_mm": gap, "upper_mm": upper,
         "limit_mm": spread_limit, "clear": upper <= float(spread_limit)}
        for edge, gap, upper in fitted.edge_bounds()
    ]
    clear = all(item["clear"] for item in corners + edges)
    reason = None if clear else "A predicted 95% upper bound exceeds this frame's empty-frame limit"
    return {"clear": clear, "reason": reason, "corners": corners, "edges": edges,
            "sigma": fitted.sigma_mm}


def record_analysis(conn, proposal_id, frame, result):
    conn.execute(
        """UPDATE regime_proposal_frames SET outcome=%s, reason=%s, posterior_sigma_mm=%s
           WHERE proposal_id=%s AND fit_ref=%s""",
        ("pass" if result["clear"] else "fail", result["reason"], result["sigma"],
         proposal_id, frame["fit_ref"]),
    )
    conn.execute(
        "DELETE FROM regime_proposal_corners WHERE proposal_id=%s AND fit_ref=%s",
        (proposal_id, frame["fit_ref"]),
    )
    conn.execute(
        "DELETE FROM regime_proposal_edges WHERE proposal_id=%s AND fit_ref=%s",
        (proposal_id, frame["fit_ref"]),
    )
    with conn.cursor() as cursor:
        cursor.executemany(
            """INSERT INTO regime_proposal_corners
               (proposal_id,fit_ref,corner,estimate_mm,upper_mm,limit_mm,clear)
               VALUES (%s,%s,%s,%s,%s,%s,%s)""",
            [(proposal_id, frame["fit_ref"], item["corner"], item["estimate_mm"],
              item["upper_mm"], item["limit_mm"], item["clear"]) for item in result["corners"]],
        )
        cursor.executemany(
            """INSERT INTO regime_proposal_edges
               (proposal_id,fit_ref,edge,estimate_mm,upper_mm,limit_mm,clear)
               VALUES (%s,%s,%s,%s,%s,%s,%s)""",
            [(proposal_id, frame["fit_ref"], item["edge"], item["estimate_mm"],
              item["upper_mm"], item["limit_mm"], item["clear"]) for item in result["edges"]],
        )


def activate(conn, frame, result):
    """Write the row's new forecast generation for one frame and open a re-check."""
    active = slot(conn, frame["fit_ref"])
    generation = active["forecast_generation"] + 1
    conn.execute(
        """INSERT INTO fit_forecasts
           (slot_id,generation,humidity_pct,dwell_hours,note_count,note_digest,posterior_sigma_mm)
           VALUES (%s,%s,%s,%s,%s,%s,%s)""",
        (frame["slot_id"], generation, frame["humidity_pct"], frame["dwell_hours"],
         frame["note_count"], frame["note_digest"], result["sigma"]),
    )
    with conn.cursor() as cursor:
        cursor.executemany(
            "INSERT INTO forecast_corners (slot_id,generation,corner,estimate_mm,upper_mm) "
            "VALUES (%s,%s,%s,%s,%s)",
            [(frame["slot_id"], generation, item["corner"], item["estimate_mm"], item["upper_mm"])
             for item in result["corners"]],
        )
        cursor.executemany(
            "INSERT INTO forecast_edges (slot_id,generation,edge,estimate_mm,upper_mm) "
            "VALUES (%s,%s,%s,%s,%s)",
            [(frame["slot_id"], generation, item["edge"], item["estimate_mm"], item["upper_mm"])
             for item in result["edges"]],
        )
    conn.execute(
        "UPDATE fit_boards SET forecast_generation=%s, state='awaiting_check' WHERE id=%s",
        (generation, frame["slot_id"]),
    )
    return generation


def revoke(conn, proposal_id, reason):
    conn.execute(
        """UPDATE regime_proposals SET status='revoked', reason=%s, decided_at=now()
           WHERE id=%s AND status IN ('pending','failed')""", (reason, proposal_id),
    )
    conn.execute(
        """UPDATE regime_proposal_frames SET outcome='revoked', reason=%s, open=false
           WHERE proposal_id=%s AND outcome='pending'""", (reason, proposal_id),
    )
    conn.execute(
        "DELETE FROM regime_proposal_corners WHERE proposal_id=%s", (proposal_id,),
    )
    conn.execute(
        "DELETE FROM regime_proposal_edges WHERE proposal_id=%s", (proposal_id,),
    )


def revoke_open_for_frame(conn, fit_ref, reason):
    """Revoke every proposal that still lists this frame as open."""
    rows = conn.execute(
        "SELECT DISTINCT proposal_id FROM regime_proposal_frames WHERE fit_ref=%s AND open",
        (fit_ref,),
    ).fetchall()
    for row in rows:
        with conn.transaction():
            revoke(conn, row["proposal_id"], reason)


def evaluate(conn, proposal_id):
    """Worker entry point: settle a pending proposal from its stored snapshot."""
    proposal = load(conn, proposal_id)
    if proposal["status"] != "pending":
        return verdict(conn, proposal_id)

    frames = conn.execute(
        "SELECT * FROM regime_proposal_frames WHERE proposal_id=%s ORDER BY fit_ref",
        (proposal_id,),
    ).fetchall()
    results = [(frame, analyse(frame)) for frame in frames]

    # Lock the row's trials before writing any verdict.  A sign-off or board
    # exchange takes the same frame lock, so whichever transaction settles first
    # wins and the other observes the settled state.
    for frame, _result in results:
        case(conn, frame["fit_ref"], lock=True)

    if proposal_is_revoked(conn, proposal_id):
        return verdict(conn, proposal_id)

    if not all(result["clear"] for _frame, result in results):
        for frame, result in results:
            record_analysis(conn, proposal_id, frame, result)
        conn.execute(
            """UPDATE regime_proposals SET status='rejected', reason=%s, decided_at=now()
               WHERE id=%s""",
            ("At least one frame did not clear the proposed conditioning regime", proposal_id),
        )
        conn.execute("UPDATE regime_proposal_frames SET open=false WHERE proposal_id=%s", (proposal_id,))
        return verdict(conn, proposal_id)

    # Every frame clears the prediction.  If any trial has moved on since the
    # snapshot was taken — signed, exchanged, or exchanged-and-rechecked — the
    # row can no longer switch as a set, so the proposal is revoked and the old
    # readings stay on file.
    settled_elsewhere = False
    for frame, _result in results:
        active = slot(conn, frame["fit_ref"])
        # Dry fits may continue while the proposal is pending; only a sign-off,
        # a board exchange, or a replaced board changes the frame's identity.
        if (active is not None and active["id"] == frame["slot_id"]
                and active["board_code"] == frame["board_code"]
                and active["turn_no"] == frame["turn_no"]
                and active["state"] != "signed"):
            continue
        settled_elsewhere = True
        break
    if settled_elsewhere:
        revoke(conn, proposal_id, "A frame in this row changed before the regime change settled")
        return verdict(conn, proposal_id)

    for frame, result in results:
        record_analysis(conn, proposal_id, frame, result)
    for frame, result in results:
        generation = activate(conn, frame, result)
        conn.execute(
            """UPDATE regime_proposal_frames SET outcome='pass', generation=%s
               WHERE proposal_id=%s AND fit_ref=%s""",
            (generation, proposal_id, frame["fit_ref"]),
        )
    conn.execute(
        "UPDATE regime_proposals SET status='accepted', decided_at=now() WHERE id=%s",
        (proposal_id,),
    )
    conn.execute("UPDATE regime_proposal_frames SET open=false WHERE proposal_id=%s", (proposal_id,))
    return verdict(conn, proposal_id)


def proposal_is_revoked(conn, proposal_id):
    row = conn.execute(
        "SELECT status FROM regime_proposals WHERE id=%s", (proposal_id,),
    ).fetchone()
    if row is None or row["status"] != "pending":
        return True
    if conn.execute(
        "SELECT 1 FROM regime_proposal_frames WHERE proposal_id=%s AND outcome='revoked'",
        (proposal_id,),
    ).fetchone():
        return True
    return False


def mark_failed(conn, proposal_id):
    """Record that the calculation failed; no forecast generation is written."""
    if conn.execute(
        "SELECT 1 FROM regime_proposal_frames WHERE proposal_id=%s AND open", (proposal_id,)
    ).fetchone():
        conn.execute(
            """UPDATE regime_proposals SET status='failed', decided_at=now()
               WHERE id=%s AND status='pending'""", (proposal_id,),
        )


def retry(conn, proposal_ref, actor):
    proposal = conn.execute(
        "SELECT * FROM regime_proposals WHERE ref=%s", (proposal_ref,),
    ).fetchone()
    if proposal is None:
        raise DomainError(404, "Conditioning-regime proposal not found")
    conn.execute("SELECT 1 FROM regime_proposals WHERE id=%s FOR UPDATE", (proposal["id"],))
    if proposal["status"] not in ("pending", "failed"):
        raise DomainError(409, "Only a pending conditioning-regime proposal can be retried")
    if conn.execute(
        "SELECT 1 FROM regime_proposal_frames WHERE proposal_id=%s AND outcome='revoked'",
        (proposal["id"],),
    ).fetchone():
        raise DomainError(409, "The regime proposal was revoked")
    job = conn.execute(
        "SELECT id, status FROM jobs WHERE id=%s", (proposal["job_id"],),
    ).fetchone()
    if job is not None and job["status"] == "queued":
        raise DomainError(409, "The regime calculation is still running")
    if job is not None and job["status"] != "failed":
        raise DomainError(409, "The regime calculation did not fail")
    # Requeue against the stored snapshot; never append a generation here.
    new_job = enqueue_job(conn, proposal["id"])
    conn.execute(
        """UPDATE regime_proposals SET job_id=%s, attempt=attempt+1, status='pending',
                  decided_at=NULL WHERE id=%s""",
        (new_job["id"], proposal["id"]),
    )
    return verdict(conn, proposal["id"])


def verdict(conn, proposal_id):
    proposal = load(conn, proposal_id)
    job = None
    if proposal["job_id"] is not None:
        job = conn.execute(
            "SELECT id,status,error FROM jobs WHERE id=%s", (proposal["job_id"],),
        ).fetchone()
    frames = conn.execute(
        "SELECT * FROM regime_proposal_frames WHERE proposal_id=%s ORDER BY fit_ref",
        (proposal_id,),
    ).fetchall()
    for frame in frames:
        frame.pop("readings", None)
        frame["corners"] = conn.execute(
            """SELECT corner,estimate_mm,upper_mm,limit_mm,clear FROM regime_proposal_corners
               WHERE proposal_id=%s AND fit_ref=%s ORDER BY corner""",
            (proposal_id, frame["fit_ref"]),
        ).fetchall()
        frame["edges"] = conn.execute(
            """SELECT edge,estimate_mm,upper_mm,limit_mm,clear FROM regime_proposal_edges
               WHERE proposal_id=%s AND fit_ref=%s ORDER BY edge""",
            (proposal_id, frame["fit_ref"]),
        ).fetchall()
    outcomes = {frame["outcome"] for frame in frames}
    cleared = outcomes == {"pass"}
    detail = ", ".join(
        f"{frame['fit_ref']}: {frame['reason']}"
        for frame in frames if frame["outcome"] != "pass" and frame["reason"]
    ) or None
    return {
        "proposal": {**proposal, "job": job},
        "frames": frames,
        "verdict": proposal["status"],
        "cleared": cleared,
        "detail": detail,
    }


def for_frame(conn, fit_ref, proposal_ref=None):
    case(conn, fit_ref)
    if proposal_ref is None:
        row = conn.execute(
            """SELECT p.id FROM regime_proposals p JOIN regime_proposal_frames f
               ON f.proposal_id=p.id WHERE f.fit_ref=%s ORDER BY p.id DESC LIMIT 1""",
            (fit_ref,),
        ).fetchone()
    else:
        row = conn.execute(
            """SELECT p.id FROM regime_proposals p JOIN regime_proposal_frames f
               ON f.proposal_id=p.id WHERE f.fit_ref=%s AND p.ref=%s""",
            (fit_ref, proposal_ref),
        ).fetchone()
    if row is None:
        return None
    result = verdict(conn, row["id"])
    result["frames"] = [frame for frame in result["frames"] if frame["fit_ref"] == fit_ref]
    return result
