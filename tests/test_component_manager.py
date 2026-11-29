"""Test ComponentManager."""
import asyncio
import ipaddress
import socket

import httpx
import pytest
from apscheduler import RunState

from schedule_zero.component_manager import ComponentManager, load_component_config
from schedule_zero.server import StartupError
from schedule_zero.web.dependencies import JOB_EXECUTOR_TASK_ID


@pytest.mark.asyncio
async def test_load_default_config():
    """Test loading default configuration."""
    config = load_component_config("default")
    
    assert config['deployment']['name'] == 'default'
    assert config['deployment']['mode'] == 'full'
    assert config['components']['web_server']['enabled'] is True
    assert config['components']['scheduler']['enabled'] is True


@pytest.mark.asyncio
async def test_start_scheduler_only():
    """Test starting just the scheduler component."""
    config = {
        'components': {
            'scheduler': {
                'enabled': True,
                'datastore': {
                    'type': 'memory'
                }
            },
            'event_broker': {
                'enabled': False
            },
            'web_server': {
                'enabled': False
            },
            'handlers': {
                'local': {'enabled': False},
                'remote': {'enabled': False}
            },
            'zmq_client': {
                'enabled': False
            }
        }
    }
    
    manager = ComponentManager(config)
    
    async with manager:
        assert manager.components['scheduler'] is not None
        assert manager.components['web_server'] is None
        assert manager.components['local_handlers'] is None


@pytest.mark.asyncio
async def test_start_scheduler_with_event_broker():
    """Test starting scheduler with ZMQ event broker."""
    config = {
        'components': {
            'scheduler': {
                'enabled': True,
                'datastore': {
                    'type': 'memory'
                }
            },
            'event_broker': {
                'enabled': True,
                'type': 'zmq',
                'publish_address': 'tcp://127.0.0.1:15570',
                'subscribe_addresses': [],
                'instance_id': 'test-instance'
            },
            'web_server': {
                'enabled': False
            },
            'handlers': {
                'local': {'enabled': False},
                'remote': {'enabled': False}
            },
            'zmq_client': {
                'enabled': False
            }
        }
    }
    
    manager = ComponentManager(config)
    
    async with manager:
        scheduler = manager.components['scheduler']
        assert scheduler is not None
        assert scheduler.event_broker is not None
        assert scheduler.event_broker.instance_id == 'test-instance'


@pytest.mark.asyncio
async def test_start_local_handlers():
    """Test starting local handler registry."""
    config = {
        'components': {
            'scheduler': {
                'enabled': False
            },
            'web_server': {
                'enabled': False
            },
            'handlers': {
                'local': {
                    'enabled': True,
                    'modules': []  # No modules to import for testing
                },
                'remote': {
                    'enabled': False
                }
            },
            'zmq_client': {
                'enabled': False
            }
        }
    }
    
    manager = ComponentManager(config)
    
    async with manager:
        assert manager.components['local_handlers'] is not None
        
        # Register a test handler
        def test_func():
            return "test"
        
        manager.components['local_handlers'].register("test", test_func)
        result = await manager.components['local_handlers'].execute("test", "test_func")
        assert result == "test"


@pytest.mark.asyncio
async def test_minimal_mode():
    """Test minimal mode (scheduler + local handlers only)."""
    config = {
        'deployment': {
            'mode': 'minimal'
        },
        'components': {
            'web_server': {
                'enabled': False
            },
            'scheduler': {
                'enabled': True,
                'datastore': {
                    'type': 'memory'
                }
            },
            'event_broker': {
                'enabled': False
            },
            'handlers': {
                'local': {
                    'enabled': True,
                    'modules': []
                },
                'remote': {
                    'enabled': False
                }
            },
            'zmq_client': {
                'enabled': False
            }
        }
    }
    
    manager = ComponentManager(config)
    
    async with manager:
        # Scheduler and local handlers should be running
        assert manager.components['scheduler'] is not None
        assert manager.components['local_handlers'] is not None
        
        # Remote components should be disabled
        assert manager.components['web_server'] is None
        assert manager.components['remote_handlers'] is None
        assert manager.components['zmq_client'] is None


@pytest.mark.asyncio
async def test_autonomous_mode_config():
    """Test autonomous mode configuration."""
    config = {
        'deployment': {
            'mode': 'autonomous'
        },
        'components': {
            'web_server': {
                'enabled': False  # No web UI
            },
            'scheduler': {
                'enabled': True,
                'datastore': {
                    'type': 'sqlite',
                    'path': 'test_autonomous.db'
                }
            },
            'event_broker': {
                'enabled': False  # Single instance
            },
            'handlers': {
                'local': {
                    'enabled': True,
                    'modules': []
                },
                'remote': {
                    'enabled': False
                }
            },
            'zmq_client': {
                'enabled': False  # Can be true to connect to central
            }
        }
    }
    
    manager = ComponentManager(config)
    
    async with manager:
        # Autonomous: scheduler + local handlers
        assert manager.components['scheduler'] is not None
        assert manager.components['local_handlers'] is not None
        
        # No web UI or remote components
        assert manager.components['web_server'] is None
        assert manager.components['remote_handlers'] is None


@pytest.mark.asyncio
async def test_component_count():
    """Test that component count is reported correctly."""
    config = {
        'components': {
            'web_server': {'enabled': False},
            'scheduler': {
                'enabled': True,
                'datastore': {'type': 'memory'}
            },
            'event_broker': {'enabled': False},
            'handlers': {
                'local': {'enabled': True, 'modules': []},
                'remote': {'enabled': False}
            },
            'zmq_client': {'enabled': False}
        }
    }
    
    manager = ComponentManager(config)
    
    async with manager:
        enabled = [c for c in manager.components.values() if c is not None]
        # Should have scheduler + local_handlers = 2
        assert len(enabled) == 2


def web_server_config(**web_server):
    """Scheduler, remote handlers and the web server, on an in-memory store."""
    return {
        'components': {
            'web_server': {'enabled': True, 'port': 0, **web_server},
            'scheduler': {'enabled': True, 'datastore': {'type': 'memory'}},
            'event_broker': {'enabled': False},
            'handlers': {
                'local': {'enabled': False},
                'remote': {'enabled': True}
            },
            'zmq_client': {'enabled': False}
        }
    }


def keep_schedulers(manager):
    """Record every scheduler the manager starts, so a test can ask one its state."""
    started = []
    start_scheduler = manager.start_scheduler

    async def recording():
        scheduler = await start_scheduler()
        started.append(scheduler)
        return scheduler

    manager.start_scheduler = recording
    return started


def listening(host, port):
    try:
        socket.create_connection((host, port), timeout=1).close()
    except OSError:
        return False
    return True


@pytest.fixture
def scratch_registry(tmp_path, monkeypatch):
    """Keep the remote handler registry out of the working directory."""
    monkeypatch.setenv("SCHEDULEZERO_REGISTRY_PATH", str(tmp_path / "handler_registry.yaml"))


def test_default_config_puts_the_web_server_on_loopback():
    web_server = load_component_config("default")['components']['web_server']

    assert ipaddress.ip_address(web_server['host']).is_loopback


@pytest.mark.asyncio
async def test_start_web_server(scratch_registry):
    """The web server component is the real API, on loopback, over the manager's scheduler."""
    manager = ComponentManager(web_server_config())

    async with manager:
        server = manager.components['web_server']
        scheduler = manager.components['scheduler']
        assert ipaddress.ip_address(server.host).is_loopback
        assert server.port != 0

        async with httpx.AsyncClient(base_url=f"http://{server.host}:{server.port}") as client:
            health = await client.get("/api/health")
            schedules = await client.get("/api/schedules")
            index = await client.get("/")

        assert health.status_code == 200
        assert health.headers["server"] == "uvicorn"
        assert health.json()["scheduler"] == "started"
        assert schedules.status_code == 200
        assert index.status_code == 404
        # The task every schedule added through the API runs.
        assert JOB_EXECUTOR_TASK_ID in {task.id for task in await scheduler.get_tasks()}

    assert not listening(server.host, server.port)
    assert scheduler.state is RunState.stopped


@pytest.mark.asyncio
async def test_web_server_listens_where_it_is_told(scratch_registry):
    with socket.create_server(("127.0.0.1", 0)) as probe:
        port = probe.getsockname()[1]

    async with ComponentManager(web_server_config(host="127.0.0.1", port=port)) as manager:
        assert manager.components['web_server'].port == port
        assert listening("127.0.0.1", port)


@pytest.mark.asyncio
@pytest.mark.parametrize("missing", ["scheduler", "remote_handlers"])
async def test_web_server_needs_the_scheduler_and_the_remote_handlers(scratch_registry, missing):
    config = web_server_config()
    if missing == "scheduler":
        config['components']['scheduler'] = {'enabled': False}
    else:
        config['components']['handlers']['remote'] = {'enabled': False}
    manager = ComponentManager(config)
    schedulers = keep_schedulers(manager)

    with pytest.raises(ValueError, match="web server needs the scheduler and the remote handlers"):
        await manager.start_all()

    # Nothing that had started is left running.
    assert manager.components == {}
    assert all(s is None or s.state is RunState.stopped for s in schedulers)


@pytest.mark.asyncio
async def test_web_server_port_taken_stops_what_had_started(scratch_registry):
    with socket.create_server(("127.0.0.1", 0)) as taken:
        manager = ComponentManager(web_server_config(port=taken.getsockname()[1]))
        schedulers = keep_schedulers(manager)

        with pytest.raises(StartupError, match="cannot listen for HTTP"):
            await manager.start_all()

    assert manager.components == {}
    assert [s.state for s in schedulers] == [RunState.stopped]


@pytest.mark.asyncio
async def test_unknown_component_is_refused():
    """A misspelt or retired component name is an error, not a default."""
    config = web_server_config()
    config['components']['webserver'] = config['components'].pop('web_server')
    manager = ComponentManager(config)
    schedulers = keep_schedulers(manager)

    with pytest.raises(ValueError, match=r"Unknown components in the configuration: \['webserver'\]"):
        await manager.start_all()

    assert schedulers == []


if __name__ == "__main__":
    # Run tests manually
    asyncio.run(test_load_default_config())
    print("✓ Load default config test passed")
    
    asyncio.run(test_start_scheduler_only())
    print("✓ Start scheduler only test passed")
    
    asyncio.run(test_start_scheduler_with_event_broker())
    print("✓ Start scheduler with event broker test passed")
    
    asyncio.run(test_start_local_handlers())
    print("✓ Start local handlers test passed")
    
    asyncio.run(test_minimal_mode())
    print("✓ Minimal mode test passed")
    
    asyncio.run(test_autonomous_mode_config())
    print("✓ Autonomous mode config test passed")
    
    asyncio.run(test_component_count())
    print("✓ Component count test passed")
    
    print("\n✅ All ComponentManager tests passed!")
