from fastapi.encoders import jsonable_encoder

from core.errors import DomainError
from domain.conditioning import Climate
from domain.projections import predict

REGIME_JOB = "predict_regime_proposal"


def run(conn, kind, payload):
    if kind == "predict_backing_warp":
        return jsonable_encoder(predict(
            conn, payload["ref"], payload["slot_id"], Climate.model_validate(payload["climate"]),
        ))
    if kind == REGIME_JOB:
        from domain.regime import evaluate

        return jsonable_encoder(evaluate(conn, payload["proposal_id"]))
    raise DomainError(400, "Worker action is unavailable")


def mark_failed(conn, job, error):
    """Mark the row proposal failed so an operator can retry the same snapshot."""
    if job["kind"] != REGIME_JOB:
        return
    from domain.regime import mark_failed as fail_proposal

    fail_proposal(conn, job["payload"]["proposal_id"])
