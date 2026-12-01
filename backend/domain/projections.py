from hashlib import sha256
import json

from core.errors import DomainError
from domain.catalog import frame
from domain.conditioning import CORNERS, notes
from domain.fits import case, slot, state
from domain.gp import infer


def forecast(conn, slot_id, lift_max):
    item = conn.execute("SELECT * FROM fit_forecasts WHERE slot_id=%s", (slot_id,)).fetchone()
    if item is None:
        raise DomainError(404, "Active backing board has no forecast")
    item["corners"] = conn.execute(
        "SELECT corner,estimate_mm,upper_mm FROM forecast_corners WHERE slot_id=%s ORDER BY corner", (slot_id,),
    ).fetchall()
    item["advice"] = "inspect_clamp_edge" if any(
        row["upper_mm"] > lift_max for row in item["corners"]
    ) else "routine_empty_check"
    return item


def current_forecast(conn, ref):
    current = case(conn, ref)
    return forecast(conn, slot(conn, ref)["id"], frame(conn, current["frame_code"])["lift_max_mm"])


def predict(conn, ref, slot_id, target):
    current = case(conn, ref, lock=True)
    active = slot(conn, ref)
    if active["id"] != slot_id:
        raise DomainError(409, "Backing board changed after this forecast was queued")
    opening = frame(conn, current["frame_code"])
    existing = conn.execute(
        "SELECT humidity_pct,dwell_hours FROM fit_forecasts WHERE slot_id=%s", (slot_id,),
    ).fetchone()
    if existing:
        if existing != target.model_dump():
            raise DomainError(409, "A board turn has a frozen conditioning forecast")
        return forecast(conn, slot_id, opening["lift_max_mm"])
    measured = notes(conn, active["board_code"])
    result = infer(measured, target)
    fingerprint = sha256(json.dumps(measured, sort_keys=True, default=str).encode()).hexdigest()
    conn.execute(
        """INSERT INTO fit_forecasts (slot_id,humidity_pct,dwell_hours,note_count,note_digest,posterior_sigma_mm)
           VALUES (%s,%s,%s,%s,%s,%s)""",
        (slot_id, target.humidity_pct, target.dwell_hours, len(measured), fingerprint, result.sigma_mm),
    )
    with conn.cursor() as cursor:
        cursor.executemany(
            "INSERT INTO forecast_corners (slot_id,corner,estimate_mm,upper_mm) VALUES (%s,%s,%s,%s)",
            [(slot_id, corner, mean, upper)
             for corner, mean, upper in zip(CORNERS, result.means, result.bounds())],
        )
    state(conn, slot_id, "awaiting_check")
    return forecast(conn, slot_id, opening["lift_max_mm"])
