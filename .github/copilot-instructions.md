# GitHub Copilot Instructions for ScheduleZero

## Critical Rules

### pyproject.toml - UV-MANAGED SECTIONS
**NEVER MANUALLY EDIT UV-MANAGED SECTIONS OF pyproject.toml!**
- uv-managed sections: `[project.dependencies]`, `[dependency-groups]`, `[tool.uv.sources]`, `[build-system]`
- **ONLY** use `uv add` or `uv remove` commands to change dependencies
- **NEVER** directly edit the dependencies array or the dependency groups
- Manual edits allowed ONLY in: `[tool.pytest.ini_options]`, `[project.scripts]`
- If dependencies need changes: Use `uv add package` or `uv remove package`
- LLM models tend to violate this rule - be vigilant!

### README.md
**WE ARE NOT ADDING DETAILS TO THE README!**
- ask for agreement before making changes
- Keep README.md concise
- Do not add verbose explanations
- Do not expand documentation in README
- README is a brief high-level overview

### Process Management - ABSOLUTE RULES
**NEVER EVER use `Stop-Process -Name python` or kill all Python processes!**
- This is EXTREMELY DANGEROUS and will kill ALL Python processes on the system
- This can destroy the user's other work, Jupyter notebooks, other projects, etc.
- This is a TRUST violation - the user will stop trusting you if you do this

**Proper Process Management:**
- Use PID files: Store process IDs in `deployments/{deployment}/pids/` directory
- PID file format: `{service}.pid` (e.g., `server.pid`, `handler.pid`)
- Only kill processes whose PIDs are in OUR pid files
- Always check if process is actually ours before killing
- ALWAYS ask user before killing ANY process
- Use `Get-Process -Id $pid` to check specific process, not all processes

### Testing
- Clean up test artifacts (database files, test outputs) between test runs

### APScheduler 4.x
- MUST use `async with scheduler:` context manager
- Cannot call scheduler methods without the context manager
- Database URL must be `sqlite+aiosqlite:///` for async support
- Requires `LoopSafeJobExecutor()` configured (`src/schedule_zero/local_job_executor.py`): APScheduler's own `AsyncJobExecutor()` runs a synchronous function on the event loop
- Must call `await scheduler.start_in_background()` to actually process schedules

## Project Structure
- Python project using uv for dependency management, on free-threaded CPython 3.14 (`.python-version`)
- ZeroMQ for handler communication
- FastAPI served by uvicorn for web server
- APScheduler 4.x for job scheduling
- Structured logging with custom logger
- Multi-deployment support (default, production, clock, test)

## Frontend Architecture
- **SvelteKit static single-page app in `frontend/`** (TypeScript, Svelte 5, Skeleton 5, TanStack Table, Lucide icons); the server serves its build at `/` beside the JSON API (`src/schedule_zero/web/`)
- **Superseded:** the earlier server-rendered design; its specifications are in `archive/docs/` and `archive/specs/`
