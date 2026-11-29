"""The registered handlers."""
from fastapi import APIRouter

from ..dependencies import HandlerProbeDep, RegistryDep
from ..schemas import HandlerInfo, HandlerListResponse

router = APIRouter(prefix="/api", tags=["handlers"])


# A plain function, not a coroutine: the liveness probe blocks, and FastAPI
# runs plain route functions in its thread pool, off the event loop.
@router.get("/handlers", response_model=HandlerListResponse)
def list_handlers(registry: RegistryDep, probe: HandlerProbeDep) -> HandlerListResponse:
    """Every registered handler, with whether it answers a ping right now."""
    # Copy what is needed under the lock and probe outside it, so that a slow
    # handler does not hold up a registration.
    with registry.lock:
        entries = [
            (handler_id, info.get("address"), list(info.get("methods", [])))
            for handler_id, info in registry.registry.items()
        ]

    return HandlerListResponse(
        handlers=[
            HandlerInfo(
                id=handler_id,
                address=address,
                methods=methods,
                status="Connected" if address and probe(address) else "Disconnected",
            )
            for handler_id, address, methods in entries
        ]
    )
