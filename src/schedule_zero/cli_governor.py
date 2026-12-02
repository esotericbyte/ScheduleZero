"""
ScheduleZero Governor Process - Production-Ready Process Supervisor

Manages server and handler processes with proper PID tracking, signal handling,
and graceful shutdown. Suitable for systemd service deployment.

Features:
- PID file management for all supervised processes
- Proper OS signal handling (SIGTERM, SIGINT, SIGQUIT)
- Graceful shutdown with timeout and force-kill fallback
- Process health monitoring and automatic restart
- Idempotent operations (safe to run multiple times)

Each unit runs in a process group of its own, and its PID file holds that
group's ID, which is the PID of the command the governor started (for
``uv run ...`` the uv process). Stopping a unit signals that command and,
if the group has not emptied within the timeout, kills the whole group, so a
process that outlives its ``uv run`` wrapper is still stopped. A unit counts
as running while any process in its group is alive.

Only ``start`` with no unit name supervises. It records its own PID in
``governor.pid``; every other invocation reads that file and leaves it alone.
``stop`` from another invocation asks that governor to stop the deployment
(SIGTERM) and waits for it to exit.
"""
import subprocess
import sys
import time
import signal
import argparse
import os
import atexit
from pathlib import Path
from datetime import datetime
from typing import Optional

from schedule_zero.logging_config import setup_logging, get_logger
from schedule_zero.deployment_config import get_deployment_config

# Will be set when we know the deployment name
DEPLOYMENT = None
logger = None

# Seconds a unit gets after SIGTERM before its group is killed, and after that.
STOP_TIMEOUT_S = 15
KILL_TIMEOUT_S = 5


def init_logging(deployment_name: str):
    """Initialize logging for the given deployment."""
    global DEPLOYMENT, logger
    DEPLOYMENT = get_deployment_config(deployment_name)
    
    # Setup governor logging
    log_dir = Path("deployments") / deployment_name / "logs"
    log_dir.mkdir(parents=True, exist_ok=True)
    setup_logging(level="INFO", log_file=str(log_dir / "governor.log"), format_style="detailed")
    logger = get_logger(__name__, component="Governor", obj_id=deployment_name)


def _pid_alive(pid: int) -> bool:
    """Whether a process with this PID exists and may be signalled by us."""
    if os.name == 'nt':
        import ctypes
        handle = ctypes.windll.kernel32.OpenProcess(1, False, pid)
        if handle:
            ctypes.windll.kernel32.CloseHandle(handle)
            return True
        return False
    try:
        os.kill(pid, 0)
        return True
    except (ProcessLookupError, PermissionError):
        return False


def _group_alive(pgid: int) -> bool:
    """Whether any process of the unit whose group ID is ``pgid`` is alive."""
    if os.name == 'nt':
        return _pid_alive(pgid)
    try:
        os.killpg(pgid, 0)
        return True
    except (ProcessLookupError, PermissionError):
        return False


def _signal_group(pgid: int, sig: int) -> None:
    if os.name == 'nt':
        subprocess.run(['taskkill', '/PID', str(pgid), '/T'] + (['/F'] if sig == signal.SIGKILL else []),
                       capture_output=True, timeout=10)
        return
    try:
        os.killpg(pgid, sig)
    except (ProcessLookupError, PermissionError):
        pass


def _wait_group_gone(pgid: int, timeout: float, leader: Optional[subprocess.Popen]) -> bool:
    """Wait until no process of the group is left. Reaps ``leader`` if it is our child."""
    deadline = time.monotonic() + timeout
    while True:
        if leader is not None:
            leader.poll()
        if not _group_alive(pgid):
            return True
        if time.monotonic() >= deadline:
            return False
        time.sleep(0.1)


def _stop_group(name: str, pgid: int, leader: Optional[subprocess.Popen], timeout: float) -> bool:
    """Stop one unit's process group: SIGTERM, wait, then SIGKILL the group. True when it is gone."""
    if leader is not None and leader.poll() is None:
        # The command the governor started (``uv run`` passes SIGTERM on).
        logger.info(f"Sending SIGTERM to {name}", method="stop", pgid=pgid)
        leader.terminate()
    elif _pid_alive(pgid):
        logger.info(f"Sending SIGTERM to {name}", method="stop", pgid=pgid)
        try:
            os.kill(pgid, signal.SIGTERM)
        except (ProcessLookupError, PermissionError):
            pass
    else:
        # The command has exited but something it started is still in the group.
        logger.warning(f"{name}: its command has exited but processes remain in its group; "
                       f"sending SIGTERM to the group", method="stop", pgid=pgid)
        _signal_group(pgid, signal.SIGTERM)

    if _wait_group_gone(pgid, timeout, leader):
        logger.info(f"{name} stopped gracefully", method="stop", pgid=pgid)
        return True

    logger.warning(f"{name} did not stop within {timeout} s, sending SIGKILL to its process group",
                   method="stop", pgid=pgid)
    _signal_group(pgid, signal.SIGKILL)
    if _wait_group_gone(pgid, KILL_TIMEOUT_S, leader):
        logger.info(f"{name} force killed", method="stop", pgid=pgid)
        return True
    logger.error(f"{name} could not be killed!", method="stop", pgid=pgid)
    return False


class ProcessManager:
    """Manages a subprocess with logging, PID tracking, and health monitoring."""
    
    def __init__(self, name: str, command: list[str], log_file: Path, pid_dir: Path,
                 env: Optional[dict[str, str]] = None):
        self.name = name
        self.command = command
        self.log_file = log_file
        self.pid_file = pid_dir / f"{name}.pid"
        # Set in the unit's environment on top of the governor's own.
        self.env = env or {}
        self.process = None
        self.log_handle = None
        self.start_time = None
        self._exit_reported = False
        
        # Ensure PID directory exists
        self.pid_file.parent.mkdir(parents=True, exist_ok=True)
        
    def start(self):
        """Start the process (idempotent)."""
        if self.is_running():
            logger.info(f"{self.name} already running", method="start", pgid=self.get_pid_from_file())
            return False
        
        # Clean up old process if exists
        if self.process:
            self.process = None
        if self.log_handle:
            self.log_handle.close()
            self.log_handle = None
        
        # Open log file
        self.log_file.parent.mkdir(parents=True, exist_ok=True)
        self.log_handle = open(self.log_file, 'a', buffering=1)
        
        # Start process
        logger.info(f"Starting {self.name}", method="start", command=' '.join(self.command))
        
        try:
            self.process = subprocess.Popen(
                self.command,
                stdout=self.log_handle,
                stderr=subprocess.STDOUT,
                cwd=Path.cwd(),
                env={**os.environ, **self.env},
                # A process group of its own, so that the whole unit can be
                # signalled and found again from its PID file.
                start_new_session=os.name != 'nt',
                creationflags=subprocess.CREATE_NEW_PROCESS_GROUP if os.name == 'nt' else 0
            )
            self.start_time = datetime.now()
            self._exit_reported = False
            
            # Write PID file
            self._write_pid_file()
            
            # Verify it started
            time.sleep(0.5)  # Brief check
            if self.process.poll() is None:
                # Only that: there is no readiness check, and a unit that dies
                # later is reported when the governor next looks at it.
                logger.info(f"{self.name} started; still running after 0.5 s", method="start",
                           pid=self.process.pid, pid_file=str(self.pid_file))
                return True
            else:
                logger.error(f"{self.name} failed to start (exited immediately with code "
                             f"{self.process.returncode})", method="start")
                self._exit_reported = True
                self._cleanup_pid_file()
                return False
                
        except Exception as e:
            logger.error(f"Failed to start {self.name}: {e}", method="start", exc_info=True)
            self._cleanup_pid_file()
            return False
    
    def stop(self, timeout=STOP_TIMEOUT_S) -> bool:
        """Stop the unit, whether this invocation started it or another did. True if it was running."""
        own = self.process is not None and (self.process.poll() is None or _group_alive(self.process.pid))
        pgid = self.process.pid if own else self.get_pid_from_file()
        if pgid is None or not _group_alive(pgid):
            logger.info(f"{self.name} not running", method="stop")
            self._cleanup_pid_file()
            return False
        
        logger.info(f"Stopping {self.name}", method="stop", pgid=pgid,
                    started_by="this governor" if own else "another invocation")
        try:
            gone = _stop_group(self.name, pgid, self.process if own else None, timeout)
        except Exception as e:
            logger.error(f"Error stopping {self.name}: {e}", method="stop", exc_info=True)
            gone = False
        finally:
            if self.log_handle:
                self.log_handle.close()
                self.log_handle = None
        self._exit_reported = True
        if gone:
            self._cleanup_pid_file()
        return True
    
    def _write_pid_file(self):
        """Write PID to file for external monitoring."""
        if self.process:
            try:
                with open(self.pid_file, 'w') as f:
                    f.write(str(self.process.pid))
                logger.debug(f"PID file written", method="_write_pid_file", 
                           pid_file=str(self.pid_file), pid=self.process.pid)
            except Exception as e:
                logger.warning(f"Failed to write PID file {self.pid_file}: {e}", 
                             method="_write_pid_file")
    
    def _cleanup_pid_file(self):
        """Remove PID file."""
        if self.pid_file.exists():
            try:
                self.pid_file.unlink()
                logger.debug(f"PID file removed", method="_cleanup_pid_file", 
                           pid_file=str(self.pid_file))
            except Exception as e:
                logger.warning(f"Failed to remove PID file {self.pid_file}: {e}", 
                             method="_cleanup_pid_file")
    
    def get_pid_from_file(self) -> Optional[int]:
        """Get PID from file if it exists."""
        if self.pid_file.exists():
            try:
                with open(self.pid_file, 'r') as f:
                    return int(f.read().strip())
            except (ValueError, OSError) as e:
                logger.warning(f"Invalid PID file {self.pid_file}: {e}", 
                             method="get_pid_from_file")
                self._cleanup_pid_file()
        return None
    
    def is_running(self):
        """Check if any process of the unit is running."""
        if self.process is not None:
            if self.process.poll() is None:
                return True
            if not self._exit_reported:
                self._exit_reported = True
                ran = (datetime.now() - self.start_time).total_seconds() if self.start_time else 0
                logger.warning(f"{self.name} exited with code {self.process.returncode} "
                               f"after {ran:.1f} s", method="is_running", pid=self.process.pid)
        
        # The PID file covers a unit another invocation started, and one whose
        # started command has exited while something it started lives on.
        pid = self.get_pid_from_file()
        if pid:
            if _group_alive(pid):
                if self.process is None or self.process.pid != pid:
                    logger.debug(f"{self.name} running, started by another invocation",
                                 method="is_running", pgid=pid)
                return True
            # Process doesn't exist, cleanup stale PID file
            self._cleanup_pid_file()
        
        return False
    
    def get_uptime(self):
        """Get process uptime in seconds."""
        if not self.is_running():
            return 0
        if self.process is not None and self.process.poll() is None and self.start_time:
            return (datetime.now() - self.start_time).total_seconds()
        try:
            # Started by another invocation: the PID file was written at its start.
            return time.time() - self.pid_file.stat().st_mtime
        except OSError:
            return 0


class Governor:
    """Production-ready process supervisor for ScheduleZero components."""
    
    def __init__(self, deployment_name: str):
        self.deployment_name = deployment_name
        self.config = get_deployment_config(deployment_name)
        self.processes: dict[str, ProcessManager] = {}
        self.running = False
        self.shutdown_requested = False
        self.supervising = False
        
        # PID file management
        self.pid_dir = Path(f"deployments/{deployment_name}/pids")
        self.main_pid_file = self.pid_dir / "governor.pid"
        self.pid_dir.mkdir(parents=True, exist_ok=True)
    
    def running_supervisor(self) -> Optional[int]:
        """The PID of the governor supervising this deployment, if one is running."""
        try:
            pid = int(self.main_pid_file.read_text().strip())
        except (OSError, ValueError):
            return None
        if pid == os.getpid():
            return pid
        if not _pid_alive(pid):
            return None
        cmdline = Path(f"/proc/{pid}/cmdline")
        if cmdline.exists():
            # A PID can be reused; only a schedulezero process counts.
            try:
                text = cmdline.read_bytes()
            except OSError:
                return None
            if b"schedulezero" not in text and b"cli_governor" not in text:
                return None
        return pid
    
    def become_supervisor(self) -> bool:
        """Record this process as the deployment's governor and take over its signals.

        False when another governor already supervises the deployment.
        """
        other = self.running_supervisor()
        if other is not None and other != os.getpid():
            logger.error(f"A governor (PID {other}) already supervises {self.deployment_name}",
                         method="become_supervisor", pid=other)
            return False
        self.supervising = True
        
        # Write our own PID file
        self._write_main_pid()
        
        # Setup comprehensive signal handlers
        signal.signal(signal.SIGINT, self._handle_signal)
        signal.signal(signal.SIGTERM, self._handle_signal)
        if hasattr(signal, 'SIGQUIT'):  # Unix only
            signal.signal(signal.SIGQUIT, self._handle_signal)
        
        # Cleanup on exit
        atexit.register(self._cleanup_on_exit)
        return True
    
    def _write_main_pid(self):
        """Write governor's PID to file."""
        try:
            with open(self.main_pid_file, 'w') as f:
                f.write(str(os.getpid()))
            logger.info(f"Governor PID written", method="_write_main_pid", 
                       pid=os.getpid(), pid_file=str(self.main_pid_file))
        except Exception as e:
            logger.warning(f"Failed to write governor PID file: {e}", method="_write_main_pid")
    
    def _cleanup_main_pid(self):
        """Remove governor's PID file, if it is still ours."""
        if not self.supervising:
            return
        try:
            if int(self.main_pid_file.read_text().strip()) != os.getpid():
                return
            self.main_pid_file.unlink()
            logger.debug(f"Governor PID file removed", method="_cleanup_main_pid")
        except (OSError, ValueError) as e:
            logger.debug(f"Governor PID file not removed: {e}", method="_cleanup_main_pid")
    
    def _cleanup_on_exit(self):
        """Cleanup function called on exit."""
        logger.info("Governor cleanup on exit", method="_cleanup_on_exit")
        self._cleanup_main_pid()
    
    def _handle_signal(self, signum, frame):
        """Handle shutdown signals with proper daemon behavior."""
        if self.shutdown_requested:
            logger.warning(f"Signal {signum} received during shutdown, force exiting", 
                          method="_handle_signal")
            self._force_exit(2)  # Exit code 2 for forced shutdown
            return
        
        self.shutdown_requested = True
        signal_name = {
            signal.SIGINT: "SIGINT",
            signal.SIGTERM: "SIGTERM", 
            getattr(signal, 'SIGQUIT', -1): "SIGQUIT"
        }.get(signum, f"Signal {signum}")
        
        logger.info(f"Received {signal_name}, initiating graceful shutdown", 
                   method="_handle_signal", signal=signal_name, pid=os.getpid())
        
        try:
            # Graceful shutdown
            self.stop_all()
            self._cleanup_main_pid()
            logger.info("Graceful shutdown completed successfully", method="_handle_signal")
            sys.exit(0)  # Clean exit
            
        except Exception as e:
            logger.error(f"Error during graceful shutdown: {e}", method="_handle_signal", exc_info=True)
            self._force_exit(1)  # Exit code 1 for errors
    
    def _force_exit(self, exit_code: int):
        """Force exit with cleanup."""
        logger.error(f"Force exiting with code {exit_code}", method="_force_exit")
        try:
            # Force stop all processes
            for process_mgr in self.processes.values():
                pgid = process_mgr.get_pid_from_file()
                if pgid is not None:
                    _signal_group(pgid, signal.SIGKILL)
            self._cleanup_main_pid()
        except:
            pass  # Best effort cleanup
        os._exit(exit_code)
    
    def add_process(self, name: str, command: list[str], log_file: Path):
        """Add a process to be managed."""
        # Every unit is told which deployment it belongs to; the server reads
        # its profile (ports, database, log file) from this variable.
        self.processes[name] = ProcessManager(
            name, command, log_file, self.pid_dir,
            env={"SCHEDULEZERO_DEPLOYMENT": self.deployment_name},
        )
        logger.info(f"Added process '{name}' to governor", method="add_process")
    
    def start_all(self):
        """Start all managed processes (idempotent)."""
        logger.info(f"Starting all processes for {self.deployment_name}", method="start_all")
        self.running = True
        
        # Smart start: ensure server is up first, then handlers
        started_count = 0
        
        # 1. Start server first (if needed)
        if "server" in self.processes:
            if not self.processes["server"].is_running():
                logger.info("Starting server (required for handlers)", method="start_all")
                if self.processes["server"].start():
                    started_count += 1
                    time.sleep(3)  # Give server time to start
            else:
                logger.info("Server already running", method="start_all")
        
        # 2. Start handlers (if needed)
        for name, pm in self.processes.items():
            if name == "server":
                continue  # Already handled
                
            if not pm.is_running():
                logger.info(f"Starting {name}", method="start_all")
                if pm.start():
                    started_count += 1
                    time.sleep(1)  # Brief pause between handlers
            else:
                logger.info(f"{name} already running", method="start_all")
        
        logger.info(f"Start complete: {started_count} processes started", method="start_all")
    
    def stop_all(self) -> int:
        """Stop all managed processes (idempotent) with proper shutdown sequence.

        Returns how many were running.
        """
        logger.info("Stopping all processes", method="stop_all")
        self.running = False
        
        stopped_count = 0
        
        # Step 1: Stop handlers first, then server (reverse dependency order)
        for name in reversed(list(self.processes.keys())):
            pm = self.processes[name]
            if pm.is_running():
                logger.info(f"Stopping {name}", method="stop_all")
                if pm.stop():
                    stopped_count += 1
            else:
                logger.info(f"{name} already stopped", method="stop_all")
        
        # Step 2: Cleanup any orphaned processes
        stopped_count += self._cleanup_orphaned_processes()
        
        logger.info(f"Stop complete: {stopped_count} processes stopped", method="stop_all")
        return stopped_count
    
    def _cleanup_orphaned_processes(self) -> int:
        """Stop what PID files record for units this deployment no longer defines."""
        logger.info("Checking for orphaned processes", method="_cleanup_orphaned_processes")
        
        if not self.pid_dir.exists():
            return 0
        
        cleaned_count = 0
        for pid_file in self.pid_dir.glob("*.pid"):
            process_name = pid_file.stem
            if pid_file.name == "governor.pid" or process_name in self.processes:
                continue  # The governor's own, or a unit stopped above
                
            try:
                pgid = int(pid_file.read_text().strip())
            except (ValueError, OSError) as e:
                logger.warning(f"Invalid PID file {pid_file}: {e}", 
                             method="_cleanup_orphaned_processes")
                pid_file.unlink(missing_ok=True)
                continue
            
            if _group_alive(pgid):
                logger.warning(f"Found orphaned process {process_name} (PGID {pgid}), terminating", 
                             method="_cleanup_orphaned_processes")
                if _stop_group(process_name, pgid, None, STOP_TIMEOUT_S):
                    cleaned_count += 1
                else:
                    continue  # Keep the PID file of something still running
            
            # Remove stale PID file
            pid_file.unlink(missing_ok=True)
            logger.debug(f"Removed stale PID file: {pid_file}", 
                       method="_cleanup_orphaned_processes")
        
        if cleaned_count > 0:
            logger.info(f"Cleaned up {cleaned_count} orphaned processes", 
                       method="_cleanup_orphaned_processes")
        else:
            logger.debug("No orphaned processes found", method="_cleanup_orphaned_processes")
        return cleaned_count
    
    def stop_supervisor(self, pid: int) -> bool:
        """Ask the supervising governor to stop the deployment, and wait for it to exit."""
        # It stops each unit in turn, giving each up to STOP_TIMEOUT_S + KILL_TIMEOUT_S.
        timeout = (STOP_TIMEOUT_S + KILL_TIMEOUT_S) * max(1, len(self.processes)) + 10
        logger.info("Asking the supervising governor to stop", method="stop_supervisor", pid=pid)
        try:
            os.kill(pid, signal.SIGTERM)
        except ProcessLookupError:
            return True
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            if not _pid_alive(pid):
                logger.info("The supervising governor has exited", method="stop_supervisor", pid=pid)
                return True
            time.sleep(0.2)
        logger.error(f"The supervising governor did not exit within {timeout} s",
                     method="stop_supervisor", pid=pid)
        return False
    
    def monitor(self, check_interval=10):
        """Monitor processes and restart if they crash."""
        logger.info(f"Starting monitoring loop (interval={check_interval}s)", method="monitor")
        
        try:
            while self.running:
                time.sleep(check_interval)
                
                # Use intelligent health check
                self.ensure_running()
                
                # Show periodic status
                running_count = sum(1 for pm in self.processes.values() if pm.is_running())
                total_count = len(self.processes)
                logger.info(f"Health check: {running_count}/{total_count} processes running", 
                           method="monitor")
        
        except Exception as e:
            logger.error(f"Monitor loop error: {e}", method="monitor", exc_info=True)
        
        finally:
            logger.info("Monitor loop ended", method="monitor")
    
    def start_process(self, name: str):
        """Start a specific process (idempotent)."""
        if name not in self.processes:
            logger.error(f"Process '{name}' not found", method="start_process")
            return False
        
        pm = self.processes[name]
        
        # For handlers, ensure server is running first
        if name != "server" and "server" in self.processes:
            server_pm = self.processes["server"]
            if not server_pm.is_running():
                logger.info(f"Starting server first (required for {name})", method="start_process")
                if not server_pm.start():
                    logger.error(f"Failed to start server, cannot start {name}", method="start_process")
                    return False
                time.sleep(2)  # Give server time to initialize
        
        return pm.start()
    
    def stop_process(self, name: str) -> bool:
        """Stop a specific process. True if it was running."""
        if name not in self.processes:
            logger.error(f"Process '{name}' not found", method="stop_process")
            return False
        
        pm = self.processes[name]
        
        # If stopping server, warn about handlers
        if name == "server":
            running_handlers = [n for n, p in self.processes.items() 
                             if n != "server" and p.is_running()]
            if running_handlers:
                logger.warning(f"Stopping server while handlers are running: {running_handlers}",
                             method="stop_process")
        
        return pm.stop()
    
    def restart_process(self, name: str):
        """Restart a specific process."""
        logger.info(f"Restarting {name}", method="restart_process")
        self.stop_process(name)
        time.sleep(1)
        return self.start_process(name)
    
    def ensure_running(self) -> tuple[list[str], list[str]]:
        """Start every unit that is not running (idempotent health check).

        Returns the units started and the units that could not be started.
        """
        logger.info("Ensuring all processes are running", method="ensure_running")
        
        started: list[str] = []
        failed: list[str] = []
        
        # Check server first
        if "server" in self.processes:
            server_pm = self.processes["server"]
            if not server_pm.is_running():
                logger.warning("Server not running, starting it", method="ensure_running")
                if server_pm.start():
                    started.append("server")
                    time.sleep(3)  # Give time to start
                else:
                    logger.error("Failed to start server", method="ensure_running")
                    return started, ["server"]
        
        # Check handlers
        for name, pm in self.processes.items():
            if name == "server":
                continue
                
            if not pm.is_running():
                logger.warning(f"{name} not running, starting it", method="ensure_running")
                if pm.start():
                    started.append(name)
                    time.sleep(1)
                else:
                    logger.error(f"Failed to start {name}", method="ensure_running")
                    failed.append(name)
        
        if started or failed:
            logger.info(f"Started {len(started)} processes that were not running", method="ensure_running",
                        started=started, failed=failed)
        else:
            logger.info("All processes healthy", method="ensure_running")
            
        return started, failed
    
    def status(self) -> int:
        """Print comprehensive status of all processes including PID management. Returns how many run."""
        supervisor = self.running_supervisor()
        print(f"\n{'='*90}")
        print(f"Governor Status - {self.deployment_name}")
        print(f"Time: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
        if supervisor is not None:
            print(f"Governor PID: {supervisor} (supervising) | PID File: {self.main_pid_file}")
        else:
            print(f"Governor: not running; nothing restarts these units | PID File: {self.main_pid_file}")
        print(f"{'='*90}\n")
        
        running_count = 0
        total_count = len(self.processes)
        
        for name, pm in self.processes.items():
            is_running = pm.is_running()
            if is_running:
                running_count += 1
                
            status = "🟢 RUNNING" if is_running else "🔴 STOPPED"
            uptime = int(pm.get_uptime()) if is_running else 0
            
            # Get PID from process or PID file
            pid = "N/A"
            pid_source = ""
            if pm.process and pm.process.poll() is None:
                pid = pm.process.pid
                pid_source = "(live)"
            else:
                file_pid = pm.get_pid_from_file()
                if file_pid:
                    pid = file_pid
                    pid_source = "(file)"
            
            print(f"  {name:20} [{status:12}] PID: {str(pid):8} {pid_source:6} Uptime: {uptime}s")
            print(f"  ├─ Log: {pm.log_file}")
            print(f"  └─ PID File: {pm.pid_file}")
            print()
        
        # Show PID directory summary
        pid_files = list(self.pid_dir.glob("*.pid"))
        print(f"PID Management:")
        print(f"  PID Directory: {self.pid_dir}")
        print(f"  Active PID Files: {len(pid_files)}")
        for pf in pid_files:
            try:
                with open(pf, 'r') as f:
                    file_pid = f.read().strip()
                print(f"    {pf.name}: {file_pid}")
            except:
                print(f"    {pf.name}: <invalid>")
        
        print(f"\nSummary: {running_count}/{total_count} processes running")
        
        if running_count < total_count:
            print(f"\n💡 To fix: uv run schedulezero ensure --deployment {self.deployment_name}")
        
        print()
        return running_count


def main():
    """Run the governor."""
    parser = argparse.ArgumentParser(description="ScheduleZero Governor Process")
    parser.add_argument("action", 
                       choices=["start", "stop", "status", "restart", "ensure", "start-server", "start-handlers",
                                "openapi-export"],
                       help="Action to perform")
    parser.add_argument("process", nargs="?", 
                       help="Specific process name (for start/stop/restart)")
    parser.add_argument("--deployment", default=None,
                       help="Deployment name (default: from env or 'default')")
    parser.add_argument("--output", default="openapi.json",
                       help="Where openapi-export writes the API's OpenAPI document; "
                            "'-' for standard output (default: openapi.json)")
    
    args = parser.parse_args()
    
    # Writing the OpenAPI document needs no deployment, no logging and no governor.
    if args.action == "openapi-export":
        from schedule_zero.web.openapi import export_openapi
        export_openapi(args.output)
        return
    
    # Get deployment name
    deployment_name = args.deployment or os.environ.get('SCHEDULEZERO_DEPLOYMENT', 'default')
    
    # Initialize logging
    init_logging(deployment_name)
    
    # Create governor
    gov = Governor(deployment_name)
    
    # Define processes for this deployment
    log_base = Path("deployments") / deployment_name / "logs"
    
    # Server process
    gov.add_process(
        "server",
        ["uv", "run", "python", "-m", "schedule_zero.server"],
        log_base / "server" / "server.log"
    )
    
    # Handler processes (add based on deployment)
    if deployment_name == "clock":
        # The test bed's ding-dong server, in its deploy mode: it registers
        # as ding-dong-handler on 4245 with the clock server's ZMQ port, 4243.
        # It plays its sounds unless SCHEDULEZERO_DING_DONG_AUDIO is false.
        gov.add_process(
            "handler-dingdong",
            ["uv", "run", "--project", "testbed", "sz-testbed", "serve", "--deploy"],
            log_base / "handlers" / "ding-dong-handler" / "process.log"
        )
    
    if args.process and args.process not in gov.processes:
        print(f"❌ No unit named {args.process!r} in {deployment_name}; "
              f"its units are: {', '.join(gov.processes)}")
        sys.exit(2)
    
    supervisor = gov.running_supervisor()
    
    # Execute action
    if args.action == "start":
        if args.process:
            # Start specific process
            logger.info(f"Starting process {args.process}", method="main")
            print(f"🚀 Starting {args.process}...")
            if gov.start_process(args.process):
                print(f"✅ {args.process} started")
            elif gov.processes[args.process].is_running():
                print(f"✅ {args.process} already running")
            else:
                print(f"❌ Failed to start {args.process}")
                sys.exit(1)
        else:
            # Start all processes
            if not gov.become_supervisor():
                print(f"❌ A governor (PID {supervisor}) already supervises {deployment_name}; "
                      f"stop it with: uv run schedulezero stop --deployment {deployment_name}")
                sys.exit(1)
            logger.info("Governor starting all", method="main", action="start")
            print(f"🚀 Starting {deployment_name} deployment...")
            print(f"📁 Logs: deployments/{deployment_name}/logs/")
            print(f"🌐 Web UI: http://{DEPLOYMENT.http_host}:{DEPLOYMENT.http_port}")
            print(f"🔌 ZMQ Port: {DEPLOYMENT.zmq_port}")
            print()
            
            gov.start_all()
            print("✅ All processes started")
            print("📊 Monitoring processes (Ctrl+C to stop)...\n")
            
            # Monitor until interrupted
            try:
                gov.monitor()
            except KeyboardInterrupt:
                print("\n\n⚠️  Interrupt received, shutting down...")
                gov.stop_all()
                print("✅ Shutdown complete")
    
    elif args.action == "stop":
        if args.process:
            # Stop specific process
            logger.info(f"Stopping process {args.process}", method="main")
            print(f"⏹️  Stopping {args.process}...")
            if gov.stop_process(args.process):
                print(f"✅ {args.process} stopped")
            else:
                print(f"✅ {args.process} was not running")
            if supervisor is not None:
                print(f"⚠️  The governor (PID {supervisor}) supervises {deployment_name} and will start "
                      f"{args.process} again at its next check. To stop the deployment: "
                      f"uv run schedulezero stop --deployment {deployment_name}")
        else:
            # Stop all processes
            logger.info("Governor stopping all", method="main", action="stop")
            print(f"⏹️  Stopping {deployment_name} deployment...")
            if supervisor is not None:
                print(f"   Asking the governor (PID {supervisor}) to stop it...")
                if not gov.stop_supervisor(supervisor):
                    print(f"❌ The governor (PID {supervisor}) did not exit")
                    sys.exit(1)
                print(f"   The governor (PID {supervisor}) has stopped the deployment and exited")
            # Whatever is still recorded: units nobody supervises, or leftovers.
            stopped = gov.stop_all()
            if stopped:
                print(f"   Stopped {stopped} unsupervised processes")
            left = [name for name, pm in gov.processes.items() if pm.is_running()]
            if left:
                print(f"❌ Still running: {', '.join(left)}")
                sys.exit(1)
            print("✅ Stopped")
    
    elif args.action == "restart":
        if args.process:
            # Restart specific process
            logger.info(f"Restarting process {args.process}", method="main")
            print(f"🔄 Restarting {args.process}...")
            if gov.restart_process(args.process):
                print(f"✅ {args.process} restarted")
            else:
                print(f"❌ Failed to restart {args.process}")
                sys.exit(1)
        else:
            # Restart all processes
            logger.info("Governor restarting all", method="main", action="restart")
            print(f"🔄 Restarting {deployment_name} deployment...")
            gov.stop_all()
            time.sleep(2)
            gov.start_all()
            print("✅ Restarted")
    
    elif args.action == "status":
        gov.status()
    
    elif args.action == "ensure":
        # Idempotent health check and fix
        logger.info("Ensuring processes are healthy", method="main")
        print(f"🔍 Checking {deployment_name} deployment health...")
        started, failed = gov.ensure_running()
        if started:
            print(f"🔄 Started {len(started)} that were not running: {', '.join(started)}")
        if failed:
            print(f"❌ Could not start: {', '.join(failed)}")
            sys.exit(1)
        if not started:
            print("✅ All processes healthy")
    
    elif args.action == "start-server":
        # Convenience command: just start server
        logger.info("Starting server only", method="main")
        print("🚀 Starting server...")
        if gov.start_process("server"):
            print("✅ Server started")
        elif gov.processes["server"].is_running():
            print("✅ Server already running")
        else:
            print("❌ Failed to start server")
            sys.exit(1)
    
    elif args.action == "start-handlers":
        # Convenience command: start handlers (will start server if needed)
        logger.info("Starting handlers", method="main") 
        print("🚀 Starting handlers (will start server if needed)...")
        
        handlers_started = 0
        for name in gov.processes.keys():
            if name != "server":
                if gov.start_process(name):
                    handlers_started += 1
        
        print(f"✅ Started {handlers_started} handlers")


if __name__ == "__main__":
    main()
