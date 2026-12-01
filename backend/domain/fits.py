from pydantic import BaseModel, ConfigDict, Field

from core.errors import DomainError
from domain.catalog import board, frame


class FitForm(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)
    ref: str = Field(pattern=r"^[A-Z][A-Z0-9-]{2,29}$")
    frame_code: str = Field(pattern=r"^[A-Z][A-Z0-9-]{2,23}$")
    board_code: str = Field(pattern=r"^[A-Z][A-Z0-9-]{2,23}$")


class BoardExchange(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)
    board_code: str = Field(pattern=r"^[A-Z][A-Z0-9-]{2,23}$")


def case(conn, ref, *, lock=False):
    query = "SELECT * FROM frame_fits WHERE ref=%s"
    row = conn.execute(query + (" FOR UPDATE" if lock else ""), (ref,)).fetchone()
    if row is None:
        raise DomainError(404, "Frame trial not found")
    return row


def slot(conn, ref):
    return conn.execute(
        "SELECT * FROM fit_boards WHERE fit_ref=%s AND active", (ref,),
    ).fetchone()


def state(conn, slot_id, target):
    return conn.execute(
        "UPDATE fit_boards SET state=%s WHERE id=%s RETURNING *", (target, slot_id),
    ).fetchone()


def compatible(conn, opening, board_code):
    item = board(conn, board_code, lock=True)
    gaps = (opening["opening_width_mm"] - item["width_mm"],
            opening["opening_height_mm"] - item["height_mm"])
    if not all(1 <= gap <= 4 for gap in gaps):
        raise DomainError(409, "Backing board does not meet this frame's simulated opening tolerance")
    if conn.execute("SELECT 1 FROM fit_boards WHERE board_code=%s AND active", (board_code,)).fetchone():
        raise DomainError(409, "Backing board is already reserved in a frame trial")


def assign(conn, ref, board_code, turn_no, actor):
    return conn.execute(
        """INSERT INTO fit_boards (fit_ref,board_code,turn_no,assigned_by)
           VALUES (%s,%s,%s,%s) RETURNING *""", (ref, board_code, turn_no, actor),
    ).fetchone()


def open_case(conn, form, actor):
    opening = frame(conn, form.frame_code)
    compatible(conn, opening, form.board_code)
    item = conn.execute(
        "INSERT INTO frame_fits (ref,frame_code,created_by) VALUES (%s,%s,%s) RETURNING *",
        (form.ref, form.frame_code, actor),
    ).fetchone()
    return {**item, "active_board": assign(conn, form.ref, form.board_code, 1, actor)}


def replace(conn, ref, substitute, actor):
    from domain.regime import revoke_open_for_frame

    current = case(conn, ref, lock=True)
    previous = slot(conn, ref)
    if previous["state"] != "swap_needed":
        raise DomainError(409, "Only a failed empty-frame check permits replacement")
    if conn.execute(
        "SELECT 1 FROM fit_boards WHERE fit_ref=%s AND board_code=%s", (ref, substitute.board_code),
    ).fetchone():
        raise DomainError(409, "An exchanged board cannot return to the same frame trial")
    compatible(conn, frame(conn, current["frame_code"]), substitute.board_code)
    # Only an exchange that actually settles revokes a pending row proposal.
    revoke_open_for_frame(conn, ref, "A board exchange settled before the regime change")
    conn.execute("UPDATE fit_boards SET active=false WHERE id=%s", (previous["id"],))
    return assign(conn, ref, substitute.board_code, previous["turn_no"] + 1, actor)


def history(conn, ref):
    item = case(conn, ref)
    item["turns"] = conn.execute(
        """SELECT b.id,b.board_code,b.turn_no,b.assigned_by,b.active,b.state,b.forecast_generation,
                  c.generation AS check_generation,c.outcome,c.maximum_lift_mm,c.maximum_edge_spread_mm
           FROM fit_boards b LEFT JOIN empty_frame_checks c
             ON c.slot_id=b.id AND c.generation=b.forecast_generation
           WHERE b.fit_ref=%s ORDER BY b.turn_no""", (ref,),
    ).fetchall()
    item["checks"] = conn.execute(
        """SELECT c.slot_id,c.generation,c.outcome,c.maximum_lift_mm,c.maximum_edge_spread_mm
           FROM empty_frame_checks c JOIN fit_boards b ON b.id=c.slot_id
           WHERE b.fit_ref=%s ORDER BY c.slot_id,c.generation""", (ref,),
    ).fetchall()
    item["forecasts"] = conn.execute(
        """SELECT f.slot_id,f.generation,f.humidity_pct,f.dwell_hours,f.posterior_sigma_mm
           FROM fit_forecasts f JOIN fit_boards b ON b.id=f.slot_id
           WHERE b.fit_ref=%s ORDER BY f.slot_id,f.generation""", (ref,),
    ).fetchall()
    item["signature"] = conn.execute(
        "SELECT * FROM exhibit_mount_signatures WHERE fit_ref=%s", (ref,),
    ).fetchone()
    item["proposals"] = conn.execute(
        """SELECT p.ref,p.row_code,p.status,p.reason,p.humidity_pct,p.dwell_hours,
                  f.turn_no,f.board_code,f.outcome AS frame_outcome,f.generation
           FROM regime_proposals p JOIN regime_proposal_frames f ON f.proposal_id=p.id
           WHERE f.fit_ref=%s ORDER BY p.id""", (ref,),
    ).fetchall()
    return item
