from decimal import Decimal

from pydantic import BaseModel, Field

from core.errors import DomainError
from domain.catalog import board

CORNERS = {
    "NW": "northwest_mm",
    "NE": "northeast_mm",
    "SW": "southwest_mm",
    "SE": "southeast_mm",
}


class Climate(BaseModel):
    humidity_pct: Decimal = Field(ge=25, le=80, decimal_places=2)
    dwell_hours: Decimal = Field(ge=1, le=96, decimal_places=2)


class FourCorners(BaseModel):
    northwest_mm: Decimal = Field(ge=0, le=10, decimal_places=3)
    northeast_mm: Decimal = Field(ge=0, le=10, decimal_places=3)
    southwest_mm: Decimal = Field(ge=0, le=10, decimal_places=3)
    southeast_mm: Decimal = Field(ge=0, le=10, decimal_places=3)


class ClimateNote(Climate, FourCorners):
    pass


def notes(conn, code):
    return conn.execute(
        "SELECT * FROM humidity_notes WHERE board_code=%s ORDER BY humidity_pct,dwell_hours", (code,),
    ).fetchall()


def record(conn, code, form, actor):
    board(conn, code, lock=True)
    if len(notes(conn, code)) >= 60:
        raise DomainError(409, "The backing board already has 60 conditioning readings")
    return conn.execute(
        """INSERT INTO humidity_notes
           (board_code,humidity_pct,dwell_hours,northwest_mm,northeast_mm,southwest_mm,southeast_mm,measured_by)
           VALUES (%(board_code)s,%(humidity_pct)s,%(dwell_hours)s,%(northwest_mm)s,%(northeast_mm)s,
                   %(southwest_mm)s,%(southeast_mm)s,%(actor)s) RETURNING *""",
        {**form.model_dump(), "board_code": code, "actor": actor},
    ).fetchone()
