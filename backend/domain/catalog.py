from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field

from core.errors import DomainError


class BoardForm(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)
    code: str = Field(pattern=r"^[A-Z][A-Z0-9-]{2,23}$")
    stock_ref: str = Field(min_length=2, max_length=60)
    width_mm: int = Field(ge=80, le=1600)
    height_mm: int = Field(ge=80, le=1600)


class FrameForm(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)
    code: str = Field(pattern=r"^[A-Z][A-Z0-9-]{2,23}$")
    exhibit: str = Field(min_length=3, max_length=70)
    opening_width_mm: int = Field(ge=80, le=1600)
    opening_height_mm: int = Field(ge=80, le=1600)
    lift_max_mm: Decimal = Field(gt=0, le=10, decimal_places=3)
    edge_spread_max_mm: Decimal = Field(gt=0, le=10, decimal_places=3)


def board(conn, code, *, lock=False):
    query = "SELECT * FROM mount_boards WHERE code=%s"
    row = conn.execute(query + (" FOR UPDATE" if lock else ""), (code,)).fetchone()
    if row is None:
        raise DomainError(404, "Backing board not found")
    return row


def frame(conn, code):
    row = conn.execute("SELECT * FROM test_frames WHERE code=%s", (code,)).fetchone()
    if row is None:
        raise DomainError(404, "Empty exhibition frame not found")
    return row


def create_board(conn, form):
    return conn.execute(
        """INSERT INTO mount_boards (code,stock_ref,width_mm,height_mm)
           VALUES (%(code)s,%(stock_ref)s,%(width_mm)s,%(height_mm)s) RETURNING *""", form.model_dump(),
    ).fetchone()


def create_frame(conn, form):
    return conn.execute(
        """INSERT INTO test_frames (code,exhibit,opening_width_mm,opening_height_mm,lift_max_mm,edge_spread_max_mm)
           VALUES (%(code)s,%(exhibit)s,%(opening_width_mm)s,%(opening_height_mm)s,
                   %(lift_max_mm)s,%(edge_spread_max_mm)s) RETURNING *""", form.model_dump(),
    ).fetchone()
