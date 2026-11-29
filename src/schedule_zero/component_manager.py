"""Component Manager for conditional startup/shutdown of ScheduleZero components.

Allows toggling components based on configuration:
- Web server (the HTTP API)
- APScheduler
- ZMQ Event Broker
- Handler Registry (local/remote)
- ZMQ Registration Server
- ZMQ Client (for connecting to central server)
"""
from __future__ import annotations

import asyncio
import yaml
from contextlib import AsyncExitStack
from pathlib import Path
from typing import Any

from apscheduler import AsyncScheduler
from apscheduler.datastores.sqlalchemy import SQLAlchemyDataStore
from apscheduler.datastores.memory import MemoryDataStore
from apscheduler.executors.subprocess import ProcessPoolJobExecutor
from apscheduler.executors.thread import ThreadPoolJobExecutor

from .zmq_event_broker import ZMQEventBroker
from .local_handler_registry import LocalHandlerRegistry
from .handler_registry import RegistryManager
from .local_job_executor import LoopSafeJobExecutor
from .logging_config import get_logger

logger = get_logger(__name__, component="ComponentManager")

# The keys the 'components' section of a configuration may hold.
KNOWN_COMPONENTS = frozenset(
    {'web_server', 'scheduler', 'event_broker', 'handlers', 'zmq_client'}
)


class ComponentManager:
    """Manages conditional startup/shutdown of ScheduleZero components."""
    
    def __init__(self, config: dict):
        """Initialize component manager with configuration.
        
        Args:
            config: Configuration dict with 'components' section
        """
        self.config = config
        self.components: dict[str, Any] = {}
        self._exit_stack = AsyncExitStack()
        # The callable every schedule runs, once the web server has made it.
        self._job_executor = None
    
    async def start_scheduler(self) -> AsyncScheduler | None:
        """Start APScheduler if enabled.
        
        Returns:
            AsyncScheduler instance or None if disabled
        """
        sched_config = self.config.get('components', {}).get('scheduler', {})
        if not sched_config.get('enabled', True):
            logger.info("Scheduler disabled in config")
            return None
        
        # Configure datastore
        ds_config = sched_config.get('datastore', {})
        ds_type = ds_config.get('type', 'sqlite')
        
        if ds_type == 'memory':
            datastore = MemoryDataStore()
            logger.info("Using memory datastore")
        elif ds_type == 'sqlite':
            db_path = ds_config.get('path', 'schedulezero_jobs.db')
            datastore = SQLAlchemyDataStore(f"sqlite+aiosqlite:///{db_path}")
            logger.info("Using SQLite datastore", path=db_path)
        elif ds_type == 'postgresql':
            db_url = ds_config.get('url')
            if not db_url:
                raise ValueError("PostgreSQL datastore requires 'url' in config")
            datastore = SQLAlchemyDataStore(db_url)
            logger.info("Using PostgreSQL datastore")
        else:
            raise ValueError(f"Unknown datastore type: {ds_type}")
        
        # Configure event broker
        event_broker = await self.start_event_broker()
        
        # APScheduler's three executors under their own names, so a task that
        # names one still finds it. The first is the default, and upstream's
        # runs a synchronous function on the event loop; this one runs it in
        # a worker thread.
        job_executors = {
            "async": LoopSafeJobExecutor(),
            "threadpool": ThreadPoolJobExecutor(),
            "processpool": ProcessPoolJobExecutor(),
        }

        # Create scheduler
        if event_broker:
            scheduler = AsyncScheduler(
                data_store=datastore,
                event_broker=event_broker,
                job_executors=job_executors
            )
        else:
            # Use default LocalEventBroker
            scheduler = AsyncScheduler(data_store=datastore, job_executors=job_executors)
        
        await self._exit_stack.enter_async_context(scheduler)
        
        # Start background processing for automatic schedule execution
        await scheduler.start_in_background()
        logger.info("Scheduler started with background execution enabled")
        
        return scheduler
    
    async def start_event_broker(self) -> ZMQEventBroker | None:
        """Start event broker if enabled.
        
        Returns:
            Event broker instance or None if disabled
        """
        broker_config = self.config.get('components', {}).get('event_broker', {})
        if not broker_config.get('enabled', False):
            logger.info("Event broker disabled (using local broker)")
            return None
        
        broker_type = broker_config.get('type', 'zmq')
        
        if broker_type == 'zmq':
            publish_addr = broker_config.get('publish_address', 'tcp://0.0.0.0:5555')
            subscribe_addrs = broker_config.get('subscribe_addresses', [])
            instance_id = broker_config.get('instance_id')
            heartbeat = broker_config.get('heartbeat_interval', 5)
            
            broker = ZMQEventBroker(
                publish_address=publish_addr,
                subscribe_addresses=subscribe_addrs,
                instance_id=instance_id,
                heartbeat_interval=heartbeat
            )
            
            logger.info(
                "ZMQ Event Broker configured",
                publish=publish_addr,
                subscribe_count=len(subscribe_addrs)
            )
            return broker
        
        elif broker_type == 'redis':
            # TODO: Implement Redis broker
            logger.warning("Redis event broker not yet implemented, using local")
            return None
        
        elif broker_type == 'mqtt':
            # TODO: Implement MQTT broker
            logger.warning("MQTT event broker not yet implemented, using local")
            return None
        
        else:
            raise ValueError(f"Unknown event broker type: {broker_type}")
    
    async def start_web_server(self):
        """Start the HTTP API if enabled.

        The API is the one ``python -m schedule_zero.server`` serves: the
        FastAPI application of ``schedule_zero.web`` on uvicorn. It works on
        the scheduler and the remote handler registry, so both must be
        enabled with it. It listens on loopback unless the configuration
        names another host.

        Returns:
            The running server, or None if disabled
        """
        web_config = self.config.get('components', {}).get('web_server', {})
        if not web_config.get('enabled', True):
            logger.info("Web server disabled")
            return None

        scheduler = self.components.get('scheduler')
        registry = self.components.get('remote_handlers')
        if scheduler is None or registry is None:
            raise ValueError(
                "The web server needs the scheduler and the remote handlers; "
                "enable both, or disable 'web_server'"
            )

        # Imported here so that a configuration without the web server does
        # not load the HTTP stack.
        from .dispatch_settings import DispatchSettings
        from .job_execution_log import JobExecutionLog
        from .job_executor import JobExecutor
        from .server import BackgroundHttpServer
        from .web.app import create_app
        from .web.dependencies import JOB_EXECUTOR_TASK_ID

        host = web_config.get('host', '127.0.0.1')
        port = web_config.get('port', 8888)

        # Every schedule the API adds runs this task, up to max_running_jobs
        # of them at once.
        dispatch = DispatchSettings.from_config(self.config)
        execution_log = JobExecutionLog(max_size=1000)
        # No registration socket is served here (see start_remote_handlers),
        # so a handler has nowhere to report a completion to. Jobs are sent
        # without a run identity and every handler answers with the result.
        job_executor = JobExecutor(
            registry,
            execution_log=execution_log,
            settings=dispatch,
            receives_completions=False,
        )
        self._job_executor = job_executor
        await scheduler.configure_task(
            JOB_EXECUTOR_TASK_ID,
            func=job_executor,
            max_running_jobs=dispatch.max_running_jobs,
        )

        server = BackgroundHttpServer(
            create_app(
                scheduler=scheduler,
                registry=registry,
                job_executor=job_executor,
                execution_log=execution_log,
            ),
            host,
            port,
        )
        await server.start()
        logger.info("Web server started", host=server.host, port=server.port)

        return server
    
    async def start_local_handlers(self) -> LocalHandlerRegistry | None:
        """Start local handler registry if enabled.
        
        Returns:
            LocalHandlerRegistry instance or None if disabled
        """
        handlers_config = self.config.get('components', {}).get('handlers', {})
        local_config = handlers_config.get('local', {})
        
        if not local_config.get('enabled', True):
            logger.info("Local handlers disabled")
            return None
        
        registry = LocalHandlerRegistry()
        
        # Import modules with @register_local decorators
        modules = local_config.get('modules', [])
        for module_name in modules:
            try:
                __import__(module_name)
                logger.info("Imported handler module", module=module_name)
            except ImportError as e:
                logger.error(f"Failed to import handler module: {e}", module=module_name)
        
        return registry
    
    async def start_remote_handlers(self) -> RegistryManager | None:
        """Start remote handler registry if enabled.
        
        Returns:
            RegistryManager instance or None if disabled
        """
        handlers_config = self.config.get('components', {}).get('handlers', {})
        remote_config = handlers_config.get('remote', {})
        
        if not remote_config.get('enabled', True):
            logger.info("Remote handlers disabled")
            return None
        
        registry = RegistryManager()
        registry.load()
        
        # Start registration server if enabled
        reg_server_config = remote_config.get('registration_server', {})
        if reg_server_config.get('enabled', False):
            # TODO: Start ZMQ registration server
            logger.info("ZMQ registration server configured")
        
        return registry
    
    async def start_zmq_client(self):
        """Start ZMQ client for connecting to central server if enabled.
        
        Returns:
            ZMQClient instance or None if disabled
        """
        client_config = self.config.get('components', {}).get('zmq_client', {})
        if not client_config.get('enabled', False):
            logger.info("ZMQ client disabled")
            return None
        
        from .zmq_client import ZMQClient
        
        server_addr = client_config.get('server_address')
        if not server_addr:
            raise ValueError("ZMQ client requires 'server_address' in config")
        
        handler_id = client_config.get('handler_id', 'autonomous-handler')
        
        client = ZMQClient(server_addr)
        client.connect()
        
        logger.info(
            "ZMQ client connected",
            server=server_addr,
            handler_id=handler_id
        )
        
        return client
    
    async def start_all(self):
        """Start all enabled components in correct order.
        
        Returns:
            dict of component name -> instance
        """
        unknown = set(self.config.get('components', {})) - KNOWN_COMPONENTS
        if unknown:
            raise ValueError(
                f"Unknown components in the configuration: {sorted(unknown)}. "
                f"Known: {sorted(KNOWN_COMPONENTS)}"
            )

        logger.info("Starting components", mode=self.config.get('deployment', {}).get('mode', 'full'))
        
        # Start in dependency order. A component that cannot start takes the
        # ones already started down with it, so nothing is left running.
        try:
            self.components['scheduler'] = await self.start_scheduler()
            self.components['local_handlers'] = await self.start_local_handlers()
            self.components['remote_handlers'] = await self.start_remote_handlers()
            self.components['zmq_client'] = await self.start_zmq_client()
            self.components['web_server'] = await self.start_web_server()
        except BaseException:
            await self.stop_all()
            raise
        
        # Count enabled components
        enabled_count = sum(1 for comp in self.components.values() if comp is not None)
        logger.info(f"Started {enabled_count} components")
        
        return self.components
    
    async def stop_all(self):
        """Stop all running components in reverse order."""
        logger.info("Stopping all components")
        
        # Stop the web server first
        if self.components.get('web_server'):
            try:
                await self.components['web_server'].stop()
                logger.info("Web server stopped")
            except Exception as e:
                logger.error(f"Error stopping the web server: {e}")
        
        # Stop ZMQ client
        if self.components.get('zmq_client'):
            try:
                self.components['zmq_client'].close()
                logger.info("ZMQ client closed")
            except Exception as e:
                logger.error(f"Error closing ZMQ client: {e}")
        
        # Close the sockets of jobs still waiting on a handler
        if self._job_executor is not None:
            self._job_executor.close()
            self._job_executor = None
        
        # Close remote handler connections
        if self.components.get('remote_handlers'):
            try:
                loop = asyncio.get_running_loop()
                await self.components['remote_handlers'].close_all_clients(loop)
                logger.info("Remote handlers closed")
            except Exception as e:
                logger.error(f"Error closing remote handlers: {e}")
        
        # Close exit stack (stops scheduler, event broker, etc.)
        try:
            await self._exit_stack.aclose()
            logger.info("Scheduler and event broker stopped")
        except Exception as e:
            logger.error(f"Error closing exit stack: {e}")
        
        self.components.clear()
        logger.info("All components stopped")
    
    async def __aenter__(self):
        """Async context manager entry."""
        await self.start_all()
        return self
    
    async def __aexit__(self, exc_type, exc_val, exc_tb):
        """Async context manager exit."""
        await self.stop_all()


def _deep_merge(base: dict, override: dict) -> dict:
    """Deep merge override dict into base dict.
    
    Args:
        base: Base configuration dictionary
        override: Override configuration dictionary
        
    Returns:
        Merged dictionary (modifies base in place and returns it)
    """
    for key, value in override.items():
        if key in base and isinstance(base[key], dict) and isinstance(value, dict):
            _deep_merge(base[key], value)
        else:
            base[key] = value
    return base


def load_config_from_yaml(deployment: str = "default") -> dict | None:
    """Load configuration from YAML file for a deployment.
    
    Args:
        deployment: Deployment name (e.g., "default", "production", "edge")
        
    Returns:
        Configuration dict or None if file doesn't exist
    """
    config_path = Path(f"deployments/{deployment}/config.yaml")
    
    if not config_path.exists():
        logger.debug(f"No config file found at {config_path}")
        return None
    
    try:
        with open(config_path, 'r') as f:
            config = yaml.safe_load(f)
            logger.info(f"Loaded configuration from {config_path}")
            return config
    except Exception as e:
        logger.error(f"Failed to load config from {config_path}: {e}")
        return None


def load_component_config(deployment: str = "default") -> dict:
    """Load component configuration for a deployment.
    
    Args:
        deployment: Deployment name (e.g., "default", "production", "edge")
        
    Returns:
        Configuration dict
    """
    from . import app_configuration as cfg
    
    # Load base config
    config = {
        'deployment': {
            'name': deployment,
            'mode': 'full'
        },
        'components': {
            'web_server': {
                'enabled': True,
                'host': '127.0.0.1',
                'port': 8888
            },
            'scheduler': {
                'enabled': True,
                'datastore': {
                    'type': 'sqlite',
                    'path': f'deployments/{deployment}/schedulezero_jobs.db'
                }
            },
            'event_broker': {
                'enabled': False,
                'type': 'zmq'
            },
            'handlers': {
                'local': {
                    'enabled': True,
                    'modules': []
                },
                'remote': {
                    'enabled': True,
                    'registration_server': {
                        'enabled': False
                    }
                }
            },
            'zmq_client': {
                'enabled': False
            }
        }
    }
    
    # Load and merge deployment-specific config from YAML
    yaml_config = load_config_from_yaml(deployment)
    if yaml_config:
        _deep_merge(config, yaml_config)
        logger.info(f"Merged YAML config for deployment '{deployment}'")
    
    return config
