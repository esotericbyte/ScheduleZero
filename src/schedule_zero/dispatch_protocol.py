"""The messages a job travels in, between the server and a handler.

Both ends import this module, so it holds names and nothing else.

A job is two exchanges.

1. The server sends the request to the handler's socket::

       {"method": "...", "params": {...}, "run_id": "<run identity>"}

   and the handler answers at once with an acknowledgement, before it does
   any of the work::

       {"accepted": true, "run_id": "<the same run identity>"}

2. When the work has ended, the handler sends a completion report to the
   server's registration socket::

       {"method": "report_completion",
        "params": {"run_id": "...", "handler_id": "...",
                   "outcome": "success" | "error",
                   "result": {...}, "error": null | "...",
                   "started_at": "<ISO 8601>", "ended_at": "<ISO 8601>"}}

   and the server answers ``{"success": true, ...}``, or
   ``{"success": false, "error": "..."}`` for a run it did not dispatch, a run
   that has already been completed, or a report it cannot read.

A request without ``run_id`` is a direct call: the handler does the work and
answers with the result. A handler that does not know ``run_id`` answers every
request that way, and the server accepts such an answer as the completion.
"""

# What a handler says of itself when it registers. A handler that says
# nothing answers every request with the result and sends no reports.
PROTOCOL_DIRECT = 1
# The handler acknowledges a request that carries a run identity and reports
# the completion to the registration socket.
PROTOCOL_ACKNOWLEDGED = 2

RUN_ID = "run_id"
ACCEPTED = "accepted"
REPORT_COMPLETION = "report_completion"

OUTCOME_SUCCESS = "success"
OUTCOME_ERROR = "error"


def acknowledgement(run_id: str, *, duplicate: bool = False) -> dict:
    """What a handler answers to a request it has taken on."""
    message = {ACCEPTED: True, RUN_ID: run_id}
    if duplicate:
        # The same run arrived twice; it is run once.
        message["duplicate"] = True
    return message


def is_acknowledgement(reply: object, run_id: str) -> bool:
    """Say whether ``reply`` acknowledges this run and is not its result.

    A handler that does not know the protocol never saw the run identity as
    something to return, so its result cannot be mistaken for this.
    """
    return (
        isinstance(reply, dict)
        and reply.get(ACCEPTED) is True
        and reply.get(RUN_ID) == run_id
    )
