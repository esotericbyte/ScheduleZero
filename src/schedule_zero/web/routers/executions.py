"""The execution log: what ran, how it ended, and counts over it.

These read the in-memory ``JobExecutionLog``, which holds the most recent
records only and is empty after a restart.
"""
from typing import Annotated

from fastapi import APIRouter, Query

from ...logging_config import get_logger
from ..dependencies import ExecutionLogDep
from ..schemas import (
    ExecutionErrorsResponse,
    ExecutionListResponse,
    ExecutionsClearedResponse,
    ExecutionStatsResponse,
    ExecutionStatus,
)

logger = get_logger(__name__, component="ExecutionsAPI")

router = APIRouter(prefix="/api/executions", tags=["executions"])

MAX_HISTORY_LIMIT = 1000
MAX_ERRORS_LIMIT = 500


@router.get("", response_model=ExecutionListResponse)
async def execution_history(
    execution_log: ExecutionLogDep,
    limit: Annotated[
        int, Query(ge=0, description=f"Most records to return; capped at {MAX_HISTORY_LIMIT}.")
    ] = 100,
    handler_id: Annotated[
        str | None, Query(description="Only this handler's records.")
    ] = None,
    job_id: Annotated[
        str | None,
        Query(description="Only this job's records. Ignored when handler_id is given."),
    ] = None,
    status: Annotated[
        ExecutionStatus | None,
        Query(description="Only records in this state, among those the limit kept."),
    ] = None,
) -> ExecutionListResponse:
    """Recent executions, newest first."""
    limit = min(limit, MAX_HISTORY_LIMIT)

    if handler_id:
        records = execution_log.get_by_handler(handler_id, limit)
    elif job_id:
        records = execution_log.get_by_job(job_id, limit)
    else:
        records = execution_log.get_recent(limit)

    if status:
        records = [record for record in records if record["status"] == status]

    return ExecutionListResponse(count=len(records), limit=limit, records=records)


@router.get(
    "/stats",
    response_model=ExecutionStatsResponse,
    # An empty log answers with five fields and no nulls for the rest.
    response_model_exclude_unset=True,
)
async def execution_stats(execution_log: ExecutionLogDep) -> ExecutionStatsResponse:
    """Counts, rates and the average duration over the records in memory."""
    return ExecutionStatsResponse(**execution_log.get_stats())


@router.get("/errors", response_model=ExecutionErrorsResponse)
async def execution_errors(
    execution_log: ExecutionLogDep,
    limit: Annotated[
        int, Query(ge=0, description=f"Most errors to return; capped at {MAX_ERRORS_LIMIT}.")
    ] = 50,
) -> ExecutionErrorsResponse:
    """Recent executions that ended in an error, newest first."""
    limit = min(limit, MAX_ERRORS_LIMIT)
    errors = execution_log.get_errors(limit)
    return ExecutionErrorsResponse(count=len(errors), limit=limit, errors=errors)


@router.post("/clear", response_model=ExecutionsClearedResponse)
async def clear_executions(execution_log: ExecutionLogDep) -> ExecutionsClearedResponse:
    """Forget every record in memory."""
    execution_log.clear()
    logger.info("Execution history cleared via API", method="clear_executions")
    return ExecutionsClearedResponse(
        status="success", message="Execution history cleared"
    )
