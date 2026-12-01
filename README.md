<div align="center">

# ⏰ ScheduleZero

### Lightweight Distributed Task Scheduling for Python

[![Python 3.12+](https://img.shields.io/badge/python-3.12+-blue.svg)](https://www.python.org/downloads/)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](https://opensource.org/licenses/MIT)
[![Code style: black](https://img.shields.io/badge/code%20style-black-000000.svg)](https://github.com/psf/black)

[Features](#-features) •
[Quick Start](#-quick-start) •
[Architecture](#-architecture) •
[Documentation](#-documentation) •
[API](#-api-reference)

</div>

---

## 🎯 Overview
**ScheduleZero** is a resource-conscious, distributed task scheduling system built entirely in Python. Perfect for scenarios where heavyweight solutions like Celery are overkill—especially on memory-constrained systems like small VMs or edge devices.

<!-- 
================================================================================
  PROJECT STATUS: EARLY DEVELOPMENT
  - Built on APScheduler 4.x (pre-release)
  - Active development by single developer
  - Features subject to change
  - Testing coverage in progress
================================================================================
-->

## ⚠️ Project Status

**⛔ NOT PRODUCTION READY - EXPERIMENTAL SOFTWARE ⛔**

**ScheduleZero is in early development (Alpha stage) - ALL CODE SUBJECT TO CHANGE**

- **Project Status**: ⚠️ **EXPERIMENTAL - DO NOT USE IN PRODUCTION**
- **API Stability**: ❌ NO API STABILITY GUARANTEES - Breaking changes expected
- **Code Status**: All code is subject to change without notice or deprecation warnings
- **Core Dependency**: Built on [APScheduler 4.0.0a6](https://github.com/agronholm/apscheduler) ⚠️ **ALPHA SOFTWARE**
- **APScheduler Status**: Currently in alpha, API may change, not recommended for production deployments
- **Security**: ⚠️ **No authentication/authorization** - See [SECURITY_AND_NETWORKING.md](docs/SECURITY_AND_NETWORKING.md)
- **Production**: ❌ **ABSOLUTELY NOT RECOMMENDED** - requires APScheduler 4.0 stable release + authentication implementation
- **Intended Use**: Development, testing, proof-of-concept, learning purposes ONLY

> ⛔ **CRITICAL WARNING**: This is experimental software in active development. The entire codebase may be refactored, renamed, or restructured at any time. Features may be added, changed, or removed without notice. DO NOT depend on this code for anything critical.

> ⚠️ **Critical Dependencies**: This project depends on APScheduler 4.0 which is currently in alpha (4.0.0a6). The APScheduler team has not declared it production-ready. Use in production environments at your own risk.

> 🔒 **Security Note**: Current implementation has no access control. Authentication & authorization are **top priority** before any public deployment.

<!-- 
================================================================================
  WHY SCHEDULEZERO?
  Key differentiators from traditional task queue systems
================================================================================
-->

**Why ScheduleZero?**
- 🪶 **Lightweight**: No message broker (no RabbitMQ/Redis) - just ZeroMQ
- 🚀 **Fast**: Modern async Python (asyncio, FastAPI, APScheduler 4.x)
- 🔄 **Distributed**: Separate process handlers with observability
- 💾 **Flexible Storage**: SQLite (default) or PostgreSQL/MySQL
- 🛡️ **Resilient**: A job is acknowledged, then completed; only its delivery is retried, with exponential backoff
---

<!-- 
================================================================================
  FEATURES SECTION
  Organized by: Core, Advanced, UI, and Planned Integrations
================================================================================
-->

## ✨ Key Features

- **🕐 Flexible Scheduling**: Date, interval, and cron triggers
- **📡 ZMQ Communication**: Lightweight handler communication (see [networking options](docs/SECURITY_AND_NETWORKING.md#zmq-network-architecture--nat-traversal))
- **🔄 Auto-Discovery**: Handlers self-register with central server
- ** REST API**: Full HTTP API for programmatic control
- **📈 Execution Logging**: Complete job history with metrics
- **🔧 Multi-Deployment**: Separate configs for dev/test/production

> � **Detailed documentation**: See [/docs](docs/) directory; a running server documents its API at `/docs`
---

<!-- 
================================================================================
  QUICK START GUIDE
  TODO: Add common deployment patterns and local governor examples
================================================================================
-->

## 🚀 Quick Start

### Prerequisites
- Python 3.12 or higher
- Poetry (recommended) or pip

### Installation

```bash
# Clone the repository
git clone https://github.com/esotericbyte/ScheduleZero.git
cd ScheduleZero

# Using Poetry (recommended)
uv sync

# Or using pip
pip install -r requirements.txt
```

### Configuration

Create `config.yaml` in your project root:

```yaml
instance_name: "My ScheduleZero Instance"
description: "Production task scheduler"
admin_contact: "admin@example.com"
version: "1.0.0"
```

<!-- TODO: Document common deployment patterns with local governor -->

### Running the System

**Option 1: Quick Start (All-in-One)**
```bash
uv run python -m schedule_zero.server
# Server starts on http://127.0.0.1:8888
# API documentation at http://127.0.0.1:8888/docs
```

**Option 2: Distributed Setup, with the ding-dong server**

The handler is the ding-dong clock server from the test bed in `testbed/`. It serves its methods over ZeroMQ, acknowledges each run at once and reports it when its last sound has ended.

**Terminal 1 - Start the Server:**
```bash
uv run python -m schedule_zero.server
# Server starts on http://127.0.0.1:8888
# ZMQ registration server on tcp://127.0.0.1:4242
```

**Terminal 2 - Start the ding-dong server:**
```bash
cd testbed
uv run sz-testbed serve            # --silent to log the sounds without playing them
# Registers as ding-dong-test, listening on tcp://127.0.0.1:4246
```

Schedule its methods (`play_hour_bongs`, `play_quarter_chime`, `get_chime_log`, `clear_log`) from the Schedules page, or through `POST /api/schedule`.

**Option 3: The ding-dong clock, under the governor**

```bash
uv run scripts/ding_dong_clock.py run      # --silent to log the sounds without playing them
```

This starts the `clock` deployment with the governor (`schedulezero start --deployment clock`): the server on http://127.0.0.1:8889 with ZMQ on 4243, and the ding-dong server as `ding-dong-handler` on 4245. It then schedules the hour bongs on the hour and the quarter chimes at 15, 30 and 45 minutes past, in UTC, and keeps running until Ctrl+C. Running the clock is the test of the whole path; see [Testing](#-testing).

### Access the Web Interface and the API

The web interface is built once, from `frontend/` (Node.js 22 and npm):

```bash
cd frontend
npm ci
npm run build
```

The server serves the build from `frontend/build` (set `SCHEDULEZERO_FRONTEND_DIR` to serve another directory). Without a build it serves the API alone. Open your browser to:
- **Web Interface**: http://localhost:8888/ (the Schedules page; Jobs, Runs, Handlers and Health beside it)
- **API Documentation**: http://localhost:8888/docs
- **API Health**: http://localhost:8888/api/health

See [frontend/README.md](frontend/README.md) for the interface's own commands.

---

## 🏗️ Architecture

**High-Level Overview:**

```
┌──────────────────────────────────────┐
│  ScheduleZero Server (:8888)         │
│  • FastAPI on uvicorn (API)          │
│  • APScheduler 4.x (Jobs)            │
│  • ZMQ Server (:4242)                │
│  • SQLite/PostgreSQL (Storage)       │
└──────────────────────────────────────┘
              │
              │ ZeroMQ (tcp)
              │
    ┌─────────┴────────┐
    ▼                  ▼
┌─────────┐      ┌─────────┐
│Handler 1│      │Handler 2│
│ :5001   │      │ :5002   │
└─────────┘      └─────────┘
```

**Tech Stack:**
- **Backend**: FastAPI on uvicorn (HTTP API), APScheduler 4.x (scheduling), ZeroMQ (RPC)
- **Frontend**: SvelteKit single-page app in `frontend/` (TypeScript, Svelte 5, Skeleton 5, TanStack Table), served by the same process
- **Storage**: SQLite (default) or PostgreSQL/MySQL
- **Docs**: MkDocs Material (`docs_site/`)

> 📚 **Detailed Architecture**:
> - [Security & Networking](docs/SECURITY_AND_NETWORKING.md) - Auth, NAT traversal, ZMQ patterns

---

## 📖 Documentation

### Quick Links
- **[API Reference](#-api-reference)** - REST API endpoints (below)
- **[Security & Networking](docs/SECURITY_AND_NETWORKING.md)** - Authentication roadmap, NAT traversal, ZMQ patterns
- **[Deployment Guide](DEPLOYMENT_GUIDE.md)** - Multi-deployment configurations
- **[Testing Status](TESTING_STATUS.md)** - Current test coverage and known issues
- **API Docs**: Start server and visit http://localhost:8888/docs

### Key Files
- `src/schedule_zero/server.py` - Main server
- `src/schedule_zero/web/` - HTTP API
- `src/schedule_zero/zmq_registration_server.py` - Handler registration
- `docs_site/` - MkDocs documentation source

---

## 🔌 API Reference

### Handler Management

#### List Handlers
```http
GET /api/handlers
```

**Response:**
```json
{
  "handlers": [
    {
      "id": "handler_12345",
      "address": "tcp://127.0.0.1:4243",
      "methods": ["do_work", "backup", "process"],
      "status": "Connected"
    }
  ]
}
```

### Job Scheduling

#### Schedule a Job
```http
POST /api/schedule
Content-Type: application/json

{
  "handler_id": "handler_12345",
  "method_name": "do_work",
  "job_params": {
    "input_file": "/data/file.txt",
    "output_dir": "/results/"
  },
  "trigger_config": {
    "type": "interval",
    "hours": 1
  }
}
```

**Response:**
```json
{
  "status": "success",
  "schedule_id": "job_67890"
}
```

#### Run Job Immediately
```http
POST /api/run_now
Content-Type: application/json

{
  "handler_id": "handler_12345",
  "method_name": "do_work",
  "job_params": {
    "message": "Hello World"
  }
}
```

#### List Schedules
```http
GET /api/schedules
```

**Response:**
```json
{
  "schedules": [
    {
      "id": "job_67890",
      "next_fire_time": "2025-10-27T15:30:00Z",
      "trigger": "interval[1:00:00]",
      "args": ["handler_12345", "do_work", {...}]
    }
  ],
  "count": 1
}
```

### Configuration

#### Get Server Config
```http
GET /api/config
```

#### Health Check
```http
GET /api/health
```

---

## 🔧 Configuration

### Environment Variables

| Variable | Default | Description |
|----------|---------|-------------|
| `SCHEDULEZERO_HOST` | `127.0.0.1` | HTTP bind address |
| `SCHEDULEZERO_PORT` | `8888` | HTTP port |
| `SCHEDULEZERO_ZMQ_HOST` | `127.0.0.1` | ZMQ registration server host |
| `SCHEDULEZERO_ZMQ_PORT` | `4242` | ZMQ registration server port |
| `SCHEDULEZERO_DATABASE_URL` | `sqlite:///schedulezero_jobs.db` | Database connection |
| `SCHEDULEZERO_CONFIG_PATH` | `config.yaml` | Config file path |
| `SCHEDULEZERO_REGISTRY_PATH` | `handler_registry.yaml` | Registry file path |
| `SCHEDULEZERO_MAX_RUNNING_JOBS` | `8` | Jobs the scheduler runs at once |
| `SCHEDULEZERO_DELIVERY_TIMEOUT` | `10` | Seconds a handler has to acknowledge a job |
| `SCHEDULEZERO_DELIVERY_ATTEMPTS` | `3` | Times an undelivered job is sent |
| `SCHEDULEZERO_MAX_JOB_DURATION` | `3600` | Seconds a job may run before it is recorded as abandoned |

The same four can be set in the `dispatch` section of `config.yaml`, where a job's duration can also be set for one handler or one method. See [Job dispatch](docs/api/job-dispatch.md) for the protocol between server and handler, the timeouts and the concurrency settings.

### Trigger Types

#### Date Trigger (Run Once)
```json
{
  "type": "date",
  "run_date": "2025-10-27T15:30:00"
}
```

#### Interval Trigger (Repeating)
```json
{
  "type": "interval",
  "hours": 1,
  "minutes": 30
}
```

#### Cron Trigger (Schedule)
```json
{
  "type": "cron",
  "hour": "*/2",
  "minute": "0"
}
```

---

## 🧪 Testing

The real path, from the scheduler over ZeroMQ to a remote handler, is tested by running it: start the ding-dong clock (Option 3 above) and leave it running. Each run writes a trace line to the server's log, `deployments/clock/logs/server.log`, when it is sent, acknowledged, and finished or failed, with its times and the time it was due. Read the runs so far, or follow them as they happen:

```bash
uv run scripts/ding_dong_clock.py trace
uv run scripts/ding_dong_clock.py trace --follow
```

The interface's Runs page shows the same times for the runs the server holds in memory.

The pytest suites cover the parts: `uv run pytest` at the root, and the test bed's own suite in `testbed/` (see [testbed/README.md](testbed/README.md)).

---

## 🛣️ Roadmap

### 🔥 **Top Priority: Security for Demo Deployment**
- [ ] **Authentication & Authorization** (See [SECURITY_AND_NETWORKING.md](docs/SECURITY_AND_NETWORKING.md))
  - JWT authentication for API
  - Handler API key system
  - Role-based access control (admin/operator/viewer)
  - Rate limiting
- [ ] **Network Security**
  - HTTPS/TLS support
  - ZMQ CurveZMQ encryption option
  - ROUTER/DEALER pattern for better handler management

### ✅ Completed
- APScheduler 4.x async integration
- ZeroMQ handler communication
- Dynamic handler registration
- REST API for job scheduling
- Execution logging with metrics
- MkDocs integration with branding

### 🚧 In Progress
- Dashboard with real APScheduler data

### 📋 Planned
- **Web Interface**: Schedule/handler management, real-time updates
- **DevOps**: Docker, CI/CD, PyPI package
- **Monitoring**: Prometheus metrics, health checks
- **Integrations**: Slack, Telegram, webhooks

> � **Full roadmap** with detailed tasks: See [GitHub Projects](https://github.com/esotericbyte/ScheduleZero/projects) and [Discussions](https://github.com/esotericbyte/ScheduleZero/discussions)

---

## 🤝 Contributing

Contributions are welcome! Please feel free to submit a Pull Request.

---

## 📄 License

This project is licensed under the MIT License - see the [LICENSE](LICENSE) file for details.

---

<!-- 
================================================================================
  ACKNOWLEDGMENTS
  Built with excellent open-source libraries
================================================================================
-->

## 🙏 Acknowledgments

Built with these excellent libraries:
- [FastAPI](https://fastapi.tiangolo.com/) and [uvicorn](https://www.uvicorn.org/) - HTTP API and its server
- [APScheduler](https://apscheduler.readthedocs.io/) - Advanced job scheduling (4.x pre-release)
- [ZeroMQ](https://zeromq.org/) - High-performance messaging library
- [pyzmq](https://pyzmq.readthedocs.io/) - Python bindings for ZeroMQ
- [SQLAlchemy](https://www.sqlalchemy.org/) - Database toolkit
- [MkDocs Material](https://squidfunk.github.io/mkdocs-material/) - Documentation theme

Special thanks to:
- **Alex Grönholm** for the excellent APScheduler 4.x async rewrite
- The **ZeroMQ community** for battle-tested messaging patterns
- The **HTMX team** for bringing simplicity back to web development

---

<!-- 
================================================================================
  NOTE: Markdown supports HTML comments!
  
  You can use them for:
  - Section dividers (like this file does)
  - TODO notes that shouldn't appear in rendered output
  - Developer notes and explanations
  - Temporarily hiding content without deleting it
  
  Syntax: <!-- Your comment here -- >
  (Remove space before the closing >)
================================================================================
-->

---

<div align="center">

**Made with ❤️ and Python**

[⬆ Back to Top](#-schedulezero)

</div>
