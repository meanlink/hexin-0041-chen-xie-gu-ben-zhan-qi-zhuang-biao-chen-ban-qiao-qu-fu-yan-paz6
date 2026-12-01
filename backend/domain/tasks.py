from fastapi.encoders import jsonable_encoder

from core.errors import DomainError
from domain.conditioning import Climate
from domain.projections import predict


def run(conn, kind, payload):
    if kind != "predict_backing_warp":
        raise DomainError(400, "Worker action is unavailable")
    return jsonable_encoder(predict(
        conn, payload["ref"], payload["slot_id"], Climate.model_validate(payload["climate"]),
    ))
