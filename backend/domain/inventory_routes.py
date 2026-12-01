from fastapi import APIRouter, Depends, Query

from core.access import allow
from core.db import transaction
from domain.catalog import BoardForm, FrameForm, board, create_board, create_frame, frame
from domain.conditioning import ClimateNote, notes, record

router = APIRouter(tags=["Inventory and conditioning"])


@router.get("/boards")
def boards(limit: int = Query(40, ge=1, le=100), _user=Depends(allow())):
    with transaction() as conn:
        return conn.execute("SELECT * FROM mount_boards ORDER BY code LIMIT %s", (limit,)).fetchall()


@router.get("/boards/{code}")
def backing_board(code: str, _user=Depends(allow())):
    with transaction() as conn:
        return board(conn, code)


@router.post("/boards", status_code=201)
def add_board(form: BoardForm, _user=Depends(allow("admin"))):
    with transaction() as conn:
        return create_board(conn, form)


@router.get("/frames/{code}")
def empty_frame(code: str, _user=Depends(allow())):
    with transaction() as conn:
        return frame(conn, code)


@router.post("/frames", status_code=201)
def add_frame(form: FrameForm, _user=Depends(allow("admin"))):
    with transaction() as conn:
        return create_frame(conn, form)


@router.get("/boards/{code}/conditioning")
def readings(code: str, _user=Depends(allow())):
    with transaction() as conn:
        board(conn, code)
        return notes(conn, code)


@router.post("/boards/{code}/conditioning", status_code=201)
def measure(code: str, form: ClimateNote, user=Depends(allow("operator"))):
    with transaction() as conn:
        return record(conn, code, form, user["username"])
