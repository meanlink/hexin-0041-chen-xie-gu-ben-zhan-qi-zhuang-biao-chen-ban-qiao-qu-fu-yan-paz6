from fastapi import APIRouter, Depends, Query

from core.access import allow
from core.db import transaction
from core.errors import DomainError
from domain.regime import ProposalRequest, auto_ref, open_proposal, retry, verdict as _verdict

router = APIRouter(prefix="/regimes", tags=["Conditioning regimes"])


@router.post("", status_code=202)
def propose(form: ProposalRequest, user=Depends(allow("operator"))):
    with transaction() as conn:
        if form.ref is None:
            form.ref = auto_ref(conn)
        return open_proposal(conn, form, user["username"])


@router.get("")
def proposals(limit: int = Query(30, ge=1, le=100), _user=Depends(allow())):
    with transaction() as conn:
        rows = conn.execute(
            "SELECT id FROM regime_proposals ORDER BY id DESC LIMIT %s", (limit,),
        ).fetchall()
        return [_verdict(conn, row["id"]) for row in rows]


@router.get("/{ref}")
def read_proposal(ref: str, _user=Depends(allow())):
    with transaction() as conn:
        row = conn.execute(
            "SELECT id FROM regime_proposals WHERE ref=%s", (ref,),
        ).fetchone()
        if row is None:
            raise DomainError(404, "Conditioning-regime proposal not found")
        return _verdict(conn, row["id"])


@router.post("/{ref}/retry", status_code=202)
def retry_proposal(ref: str, user=Depends(allow("operator"))):
    with transaction() as conn:
        return retry(conn, ref, user["username"])
