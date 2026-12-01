from hashlib import sha256
import json

from core.errors import DomainError
from domain.catalog import frame
from domain.conditioning import CORNERS, notes
from domain.fits import case, slot, state
from domain.gp import infer


def generation_of(conn, slot_id):
    row = conn.execute(
        "SELECT forecast_generation FROM fit_boards WHERE id=%s", (slot_id,),
    ).fetchone()
    if row is None:
        raise DomainError(404, "Active backing board has no forecast")
    return row["forecast_generation"]


def forecast(conn, slot_id, lift_max, generation=None, spread_max=None):
    if generation is None:
        generation = generation_of(conn, slot_id)
    item = conn.execute(
        "SELECT * FROM fit_forecasts WHERE slot_id=%s AND generation=%s", (slot_id, generation),
    ).fetchone()
    if item is None:
        raise DomainError(404, "Active backing board has no forecast")
    item["corners"] = conn.execute(
        """SELECT corner,estimate_mm,upper_mm FROM forecast_corners
           WHERE slot_id=%s AND generation=%s ORDER BY corner""", (slot_id, generation),
    ).fetchall()
    item["edges"] = conn.execute(
        """SELECT edge,estimate_mm,upper_mm FROM forecast_edges
           WHERE slot_id=%s AND generation=%s ORDER BY edge""", (slot_id, generation),
    ).fetchall()
    spread_limit = spread_max
    binds = any(row["upper_mm"] > lift_max for row in item["corners"])
    if spread_limit is not None:
        binds = binds or any(row["upper_mm"] > spread_limit for row in item["edges"])
    item["advice"] = "inspect_clamp_edge" if binds else "routine_empty_check"
    return item


def current_forecast(conn, ref):
    current = case(conn, ref)
    active = slot(conn, ref)
    opening = frame(conn, current["frame_code"])
    return forecast(conn, active["id"], opening["lift_max_mm"],
                    generation=active["forecast_generation"], spread_max=opening["edge_spread_max_mm"])


def predict(conn, ref, slot_id, target):
    current = case(conn, ref, lock=True)
    active = slot(conn, ref)
    if active["id"] != slot_id:
        raise DomainError(409, "Backing board changed after this forecast was queued")
    opening = frame(conn, current["frame_code"])
    generation = active["forecast_generation"]
    # A board turn keeps one frozen forecast per generation.  A row-regime
    # acceptance is the only thing that opens a new generation, so an ordinary
    # queue request either finds this turn's forecast or writes generation 1.
    existing = conn.execute(
        "SELECT humidity_pct,dwell_hours FROM fit_forecasts WHERE slot_id=%s AND generation=%s",
        (slot_id, generation),
    ).fetchone()
    if existing:
        if existing != target.model_dump():
            raise DomainError(409, "A board turn has a frozen conditioning forecast")
        return forecast(conn, slot_id, opening["lift_max_mm"], generation=generation,
                        spread_max=opening["edge_spread_max_mm"])
    if generation > 0:
        raise DomainError(409, "A board turn has a frozen conditioning forecast")
    measured = notes(conn, active["board_code"])
    result = infer(measured, target)
    fingerprint = sha256(json.dumps(measured, sort_keys=True, default=str).encode()).hexdigest()
    generation = 1
    conn.execute(
        """INSERT INTO fit_forecasts (slot_id,generation,humidity_pct,dwell_hours,note_count,note_digest,posterior_sigma_mm)
           VALUES (%s,%s,%s,%s,%s,%s,%s)""",
        (slot_id, generation, target.humidity_pct, target.dwell_hours, len(measured),
         fingerprint, result.sigma_mm),
    )
    with conn.cursor() as cursor:
        cursor.executemany(
            "INSERT INTO forecast_corners (slot_id,generation,corner,estimate_mm,upper_mm) VALUES (%s,%s,%s,%s,%s)",
            [(slot_id, generation, corner, mean, upper)
             for corner, mean, upper in zip(CORNERS, result.means, result.bounds())],
        )
        cursor.executemany(
            "INSERT INTO forecast_edges (slot_id,generation,edge,estimate_mm,upper_mm) VALUES (%s,%s,%s,%s,%s)",
            [(slot_id, generation, edge, gap, upper) for edge, gap, upper in result.edge_bounds()],
        )
    conn.execute(
        "UPDATE fit_boards SET forecast_generation=%s WHERE id=%s", (generation, slot_id),
    )
    state(conn, slot_id, "awaiting_check")
    return forecast(conn, slot_id, opening["lift_max_mm"], generation=generation,
                    spread_max=opening["edge_spread_max_mm"])
