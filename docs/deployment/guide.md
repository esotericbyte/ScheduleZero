# 🚀 Multiple Deployment Support

ScheduleZero now supports running multiple simultaneous deployments with completely separate configurations!

## Available Deployments

### 1. **default** (Development)
- Web: `http://127.0.0.1:8888`
- ZMQ: `tcp://127.0.0.1:4242`
- Database: `schedulezero_jobs.db`
- Logs: Console only
- Registry: `handler_registry.yaml`

### 2. **clock** (DingDong Clock)
- Web: `http://127.0.0.1:8889`
- ZMQ: `tcp://127.0.0.1:4243`
- Database: `deployments/clock/schedulezero_jobs.db`
- Logs: `deployments/clock/logs/server.log`
- Registry: `deployments/clock/handler_registry.yaml`

### 3. **production** (Production Ready)
- Web: `http://127.0.0.1:8888`
- ZMQ: `tcp://127.0.0.1:4242`
- Database: `deployments/production/schedulezero_jobs.db`
- Logs: `deployments/production/logs/server.log`
- Registry: `deployments/production/handler_registry.yaml`

### 4. **test** (Testing)
- Web: `http://127.0.0.1:8890`
- ZMQ: `tcp://127.0.0.1:4244`
- Database: `deployments/test/schedulezero_jobs.db`
- Logs: `deployments/test/logs/server.log`
- Registry: `deployments/test/handler_registry.yaml`

## Starting Deployments

### Using the Governor

The governor is the `schedulezero` command (`src/schedule_zero/cli_governor.py`). Run it from the repository root: it keeps its logs and PID files under `deployments/<name>/` relative to the current directory. The deployment is `--deployment <name>`, or else the `SCHEDULEZERO_DEPLOYMENT` environment variable, or else `default`. The governor sets `SCHEDULEZERO_DEPLOYMENT` to that name in the environment of every unit it starts, so the server runs the profile the governor was given.

```bash
# Start a deployment and supervise it in the foreground
uv run schedulezero start --deployment clock

# From another terminal: status, and stop
uv run schedulezero status --deployment clock
uv run schedulezero stop --deployment clock
```

`start` with no process name starts every unit, the server first, then stays in the foreground and checks the units every 10 seconds, starting again any that has died and logging how it exited (`<unit> exited with code <n> after <s> s`). It has no restart limit and no backoff. A unit counts as started if it is still running 0.5 seconds after it was started; there is no readiness check. Only one supervising `start` runs per deployment: a second one is refused while the first is alive. This foreground run is the only supervision there is: `start <unit>`, `start-server`, `start-handlers`, `ensure` and `restart` start what is missing and exit, leaving the units they start running unsupervised unless a supervising `start` is already running. `ensure` says which units it started, or that all were already running.

The units are fixed in the code. Every deployment has a `server` unit; the `clock` deployment also has a `handler-dingdong` unit that runs the test bed's ding-dong server in its deploy mode (`uv run --project testbed sz-testbed serve --deploy`), which registers as `ding-dong-handler` on 4245. No other handler can be added through the governor.

Each unit runs in a process group of its own. Its PID file holds the group's ID, which is the PID of the command the governor started (the `uv run` process), and the unit counts as running while any process in that group is alive. Stopping a unit sends SIGTERM to that command (`uv run` passes it on), waits up to 15 seconds for the whole group to exit, then kills the group and waits 5 seconds more. So a process that outlives its `uv run` wrapper is still found and stopped.

To stop a supervised run, press Ctrl+C in its terminal, send the governor SIGTERM, or run `uv run schedulezero stop --deployment <name>` from another terminal. That command sends SIGTERM to the governor named in `governor.pid` and waits for it to exit; the governor stops the handlers, then the server, removes its PID files and exits. `stop` then stops any unit still recorded in a PID file, such as one started by `ensure` with no governor running. `stop <unit>` stops that one unit; while a governor supervises the deployment it starts the unit again at its next check, and the command says so.

`status` from another terminal reads the PID files, so it shows `(file)` PIDs, with the uptime taken from when the PID file was written. It names the supervising governor's PID, or says no governor is running. Only the supervising `start` writes or removes `governor.pid`.

### Manual Start (Development Only)

For development debugging, you can start components individually:

```powershell
# Start server only
$env:SCHEDULEZERO_DEPLOYMENT='clock'
uv run python -m schedule_zero.server

# In another terminal, start handler manually
$env:DING_DONG_DEPLOY='true'
uv run python tests/ding_dong_handler.py
```

## Running Multiple Deployments Simultaneously

**YES!** You can run all of them at the same time because they use different ports!

**Example: Run both default AND clock deployments:**

```powershell
# Terminal 1 - Start clock deployment
uv run schedulezero start --deployment clock

# Terminal 2 - Start default deployment
uv run schedulezero start --deployment default
```

Now you have:
- Default server on port 8888
- Clock server on port 8889
- They can't interfere with each other!

## Handler Management

The governor does not read `handler_registry.yaml`; that file is the server's record of the handlers that have registered with it. The only handler the governor starts is the ding-dong handler in the `clock` deployment. Other handlers are started by hand and register with the server themselves.

### Scheduling Jobs

Once the governor is running, you can schedule jobs for any registered handler:

```powershell
# Schedule DingDong chimes (connects to clock deployment)
$env:DING_DONG_DEPLOY='true'
uv run python tests/schedule_ding_dongs.py

# Check status
$env:DING_DONG_DEPLOY='true'
uv run python tests/check_ding_dongs.py
```

### Manual Handler Start (Development Only)

For debugging, you can start handlers manually:

```powershell
# Start handler in TEST mode (connects to default deployment)
uv run python tests/ding_dong_handler.py

# Start handler in DEPLOY mode (connects to clock deployment)
$env:DING_DONG_DEPLOY='true'
uv run python tests/ding_dong_handler.py
```

## Environment Variable Overrides

You can override any config value:

```powershell
$env:SCHEDULEZERO_DEPLOYMENT='clock'
$env:SCHEDULEZERO_PORT='9999'           # Override web port
$env:SCHEDULEZERO_ZMQ_PORT='5555'       # Override ZMQ port
$env:SCHEDULEZERO_LOG_FILE='custom.log' # Custom log file
$env:LOG_LEVEL='DEBUG'                   # Change log level

uv run python -m schedule_zero.server
```

## Benefits

### Isolation
- Each deployment has its own database
- Each deployment has its own logs
- Each deployment has its own handler registry
- No cross-contamination!

### Flexibility
- Run production and development simultaneously
- Test new features without affecting production
- Run dedicated servers for specific handlers (like DingDong clock)

### Safety
- Crash in test deployment? Production keeps running
- Development experiments won't affect your running clock
- Clear separation of concerns

## Log Files

Each deployment writes structured logs with full context (file:line:function):

```powershell
# View clock server logs
cat deployments/clock/logs/server/server.log

# View the governor's own log
cat deployments/clock/logs/governor.log

# View the output the governor captured from the ding-dong handler
cat deployments/clock/logs/handlers/ding-dong-handler/process.log

# Tail logs in real-time
Get-Content deployments/clock/logs/server/server.log -Wait

# View production logs
cat deployments/production/logs/server/server.log
```

### Log Format

All logs include full execution context:
```
2024-01-15 14:30:25.123 [INFO] Server [server.py:45:start] Starting ScheduleZero server
2024-01-15 14:30:26.456 [INFO] Handler [ding_dong_handler.py:78:play_chime] Playing chime sound
```

## Databases

Each deployment has its own SQLite database:

```powershell
# Check clock database
sqlite3 deployments/clock/schedulezero_jobs.db "SELECT * FROM schedules"

# Check production database
sqlite3 deployments/production/schedulezero_jobs.db "SELECT * FROM schedules"
```

## Complete Example: 2-Day Clock Test

1. **Start clock deployment (server + handlers supervised):**
```powershell
uv run schedulezero start --deployment clock
```

2. **Schedule 2 days of chimes:**
```powershell
$env:DING_DONG_DEPLOY='true'
uv run python tests/schedule_ding_dongs.py
```

3. **Check status anytime:**
```powershell
# Check processes
uv run schedulezero status --deployment clock

# Check scheduled jobs
$env:DING_DONG_DEPLOY='true'
uv run python tests/check_ding_dongs.py

# View web UI
# Open http://127.0.0.1:8889
```

4. **Monitor logs:**
```powershell
Get-Content deployments/clock/logs/handlers/ding-dong-handler/process.log -Wait
```

5. **Meanwhile, you can start other deployments too!**
```powershell
uv run schedulezero start --deployment default
```

## Troubleshooting

### Check Process Status
```powershell
uv run schedulezero status --deployment clock
```

### View Process IDs
```powershell
cat deployments/clock/pids/governor.pid
cat deployments/clock/pids/server.pid
cat deployments/clock/pids/handler-dingdong.pid
```

Each unit's PID file holds the ID of the unit's process group, which is the PID of the `uv run` command the governor started; the Python process it runs is in the same group.

### Manual Cleanup (if governor fails)

`uv run schedulezero stop --deployment clock` stops the governor and every unit recorded in a PID file. If the PID files are gone, list a unit's processes by the group ID it had and stop them by PID:

```bash
# The processes of one unit's group (Linux), then stop each by its PID
ps -eo pid,pgid,args | awk '$2 == <group id>'
kill <pid>
```

### Check Port Availability
```powershell
# Check if ports are in use
netstat -an | Select-String "8889|4243"
```

### ZMQ Socket Issues
If you see "Operation cannot be accomplished in current state" errors:
1. Stop the deployment: `uv run schedulezero stop --deployment clock`, or Ctrl+C in the governor's terminal
2. Wait 5 seconds for sockets to close
3. Restart: `uv run schedulezero start --deployment clock`

## Summary

✅ The governor's foreground `start` run restarts a dead server or ding-dong handler within about 10 seconds  
✅ Multiple deployments run simultaneously, each on its own profile's ports  
✅ Each has separate ports, databases, logs  
✅ Full logging context (file:line:function)  

**Happy multi-deployment scheduling!** 🎉
