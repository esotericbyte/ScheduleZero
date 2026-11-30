"""The registered handlers."""
import asyncio
from collections import Counter
from datetime import datetime, timezone

from fastapi import APIRouter

from ...dispatch_protocol import PROTOCOL_DIRECT
from ..dependencies import HandlerProbeDep, RegistryDep, RunTrackerDep
from ..schemas import HandlerInfo, HandlerListResponse, HandlerStatus

router = APIRouter(prefix="/api", tags=["handlers"])


def _status(answered: bool, runs_in_flight: int) -> HandlerStatus:
    if answered:
        return "Connected"
    return "Busy" if runs_in_flight else "Disconnected"


@router.get("/handlers", response_model=HandlerListResponse)
async def list_handlers(
    registry: RegistryDep, probe: HandlerProbeDep, runs: RunTrackerDep
) -> HandlerListResponse:
    """Every registered handler, with whether it answers a ping right now."""
    # Copy what is needed under the lock and probe outside it, so that a slow
    # handler does not hold up a registration.
    with registry.lock:
        entries = [
            (
                handler_id,
                info.get("address"),
                list(info.get("methods", [])),
                int(info.get("protocol") or PROTOCOL_DIRECT),
            )
            for handler_id, info in registry.registry.items()
        ]
    in_flight = Counter(runs.waited_for().values())
    checked_at = datetime.now(timezone.utc)

    # The probe blocks for up to its timeout and opens a socket of its own,
    # never the one a running job is using. Each runs in a worker thread, all
    # at once, so a page of dead handlers costs one timeout and not one each.
    async def answers(address: str | None) -> bool:
        return bool(address) and await asyncio.to_thread(probe, address)

    answered = await asyncio.gather(*(answers(address) for _, address, _, _ in entries))

    return HandlerListResponse(
        checked_at=checked_at,
        handlers=[
            HandlerInfo(
                id=handler_id,
                address=address,
                methods=methods,
                status=_status(ok, in_flight[handler_id]),
                protocol=protocol,
                runs_in_flight=in_flight[handler_id],
            )
            for (handler_id, address, methods, protocol), ok in zip(entries, answered)
        ],
    )
