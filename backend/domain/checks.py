from core.errors import DomainError
from domain.catalog import frame
from domain.conditioning import Climate, FourCorners
from domain.fits import case, slot, state
from domain.projections import forecast


class DryFitForm(FourCorners, Climate):
    """All simulated clamp readings and the climate at which they were obtained."""


def compare(form, limits):
    nw, ne, sw, se = form.northwest_mm, form.northeast_mm, form.southwest_mm, form.southeast_mm
    highest = max(nw, ne, sw, se)
    edge_spread = max(abs(nw - ne), abs(sw - se), abs(nw - sw), abs(ne - se))
    clear = highest <= limits["lift_max_mm"] and edge_spread <= limits["edge_spread_max_mm"]
    return highest, edge_spread, clear


def check(conn, ref, form, actor):
    trial = case(conn, ref, lock=True)
    current = slot(conn, ref)
    if current["state"] != "awaiting_check":
        raise DomainError(409, "A first empty-frame check requires this turn's completed forecast")
    opening = frame(conn, trial["frame_code"])
    generation = current["forecast_generation"]
    expected = forecast(conn, current["id"], opening["lift_max_mm"], generation=generation,
                        spread_max=opening["edge_spread_max_mm"])
    if (form.humidity_pct, form.dwell_hours) != (expected["humidity_pct"], expected["dwell_hours"]):
        raise DomainError(409, "Empty-frame check must use the turn's conditioned humidity and dwell")
    high, span, clear = compare(form, opening)
    readout = conn.execute(
        """INSERT INTO empty_frame_checks
           (slot_id,generation,northwest_mm,northeast_mm,southwest_mm,southeast_mm,
            maximum_lift_mm,maximum_edge_spread_mm,checked_by,outcome)
           VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) RETURNING *""",
        (current["id"], generation, form.northwest_mm, form.northeast_mm, form.southwest_mm,
         form.southeast_mm, high, span, actor, "clear_mock" if clear else "edge_binds"),
    ).fetchone()
    return {"board": state(conn, current["id"], "ready_to_sign" if clear else "swap_needed"),
            "check": readout}


def read_check(conn, ref):
    case(conn, ref)
    current = slot(conn, ref)
    item = conn.execute(
        "SELECT * FROM empty_frame_checks WHERE slot_id=%s AND generation=%s",
        (current["id"], current["forecast_generation"]),
    ).fetchone()
    if item is None:
        raise DomainError(404, "Active backing board has no empty-frame check")
    return item
