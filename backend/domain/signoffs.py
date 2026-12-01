from pydantic import BaseModel, Field

from core.errors import DomainError
from domain.fits import case, slot, state


class SignatureForm(BaseModel):
    slot_id: int = Field(gt=0)


def sign(conn, ref, slot_id, actor):
    from domain.regime import revoke_open_for_frame

    case(conn, ref, lock=True)
    current = slot(conn, ref)
    if current["id"] != slot_id:
        raise DomainError(409, "Sign only the newly checked board in the active turn")
    if current["state"] == "signed":
        return conn.execute("SELECT * FROM exhibit_mount_signatures WHERE fit_ref=%s", (ref,)).fetchone()
    if current["state"] != "ready_to_sign":
        raise DomainError(409, "A clear empty-frame check is required before exhibit handoff")
    # Only a sign-off that actually settles revokes a pending row proposal.
    revoke_open_for_frame(conn, ref, "A sign-off settled before the regime change")
    generation = current["forecast_generation"]
    receipt = conn.execute(
        """INSERT INTO exhibit_mount_signatures (fit_ref,slot_id,generation,signed_by)
           VALUES (%s,%s,%s,%s) RETURNING *""", (ref, slot_id, generation, actor),
    ).fetchone()
    state(conn, slot_id, "signed")
    return receipt
