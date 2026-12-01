from fastapi import APIRouter, Depends, Query

from core.access import allow
from core.db import transaction
from core.errors import DomainError
from core.jobs import enqueue
from domain.checks import DryFitForm, check, read_check
from domain.conditioning import Climate
from domain.fits import BoardExchange, FitForm, case, history, open_case, replace, slot
from domain.projections import current_forecast
from domain.regime import for_frame
from domain.signoffs import SignatureForm, sign

router = APIRouter(prefix="/fits", tags=["Empty-frame trials"])


@router.post("", status_code=201)
def start_trial(form: FitForm, user=Depends(allow("operator"))):
    with transaction() as conn:
        return open_case(conn, form, user["username"])


@router.get("/{ref}")
def trial_history(ref: str, _user=Depends(allow())):
    with transaction() as conn:
        return history(conn, ref)


@router.get("/{ref}/regime")
def trial_regime(ref: str, proposal: str | None = Query(default=None), _user=Depends(allow())):
    with transaction() as conn:
        row = for_frame(conn, ref, proposal)
        if row is None:
            raise DomainError(404, "This frame has no conditioning-regime proposal")
        return row


@router.post("/{ref}/forecast", status_code=202)
def queue_forecast(ref: str, form: Climate, _user=Depends(allow("operator"))):
    with transaction() as conn:
        case(conn, ref)
        return enqueue(conn, "predict_backing_warp", {
            "ref": ref, "slot_id": slot(conn, ref)["id"], "climate": form.model_dump(mode="json"),
        })


@router.get("/{ref}/forecast")
def read_forecast(ref: str, _user=Depends(allow())):
    with transaction() as conn:
        return current_forecast(conn, ref)


@router.get("/{ref}/dry-fit")
def active_check(ref: str, _user=Depends(allow())):
    with transaction() as conn:
        return read_check(conn, ref)


@router.post("/{ref}/dry-fit", status_code=201)
def check_empty_frame(ref: str, form: DryFitForm, user=Depends(allow("operator"))):
    with transaction() as conn:
        return check(conn, ref, form, user["username"])


@router.post("/{ref}/replace", status_code=201)
def replace_board(ref: str, form: BoardExchange, user=Depends(allow("admin"))):
    with transaction() as conn:
        return replace(conn, ref, form, user["username"])


@router.post("/{ref}/sign")
def approve_condition(ref: str, form: SignatureForm, user=Depends(allow("admin"))):
    with transaction() as conn:
        return sign(conn, ref, form.slot_id, user["username"])
