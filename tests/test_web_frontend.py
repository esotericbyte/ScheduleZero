"""
The built interface, served beside the API, and the about document it reads.

In process, as ``test_web_api.py`` is: every request goes through
``httpx.ASGITransport`` and no port is bound. The interface here is a small
stand-in written to a temporary directory in the shape ``npm run build``
leaves, so these tests need no Node. ``test_the_real_build_is_served`` asks
the same of the real build when there is one.
"""
import re
from contextlib import asynccontextmanager
from importlib.metadata import version
from pathlib import Path

import httpx
import pytest
from apscheduler import AsyncScheduler

from schedule_zero import deployment_config
from schedule_zero.handler_registry import RegistryManager
from schedule_zero.job_execution_log import JobExecutionLog
from schedule_zero.job_executor import JobExecutor
from schedule_zero.web import about as about_module
from schedule_zero.web.app import create_app
from schedule_zero.web.dependencies import JOB_EXECUTOR_TASK_ID

REPO_ROOT = Path(__file__).resolve().parent.parent
REAL_BUILD = REPO_ROOT / "frontend" / "build"

SHELL = "<!doctype html><html><head><title>ScheduleZero</title></head><body>shell</body></html>"
SCRIPT = "export const started = true;\n"
ASSET = "/_app/immutable/entry/start.abc123.js"

# What a browser sends when it follows a link, and what a script or a
# stylesheet request sends.
NAVIGATION = {"accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8"}
SUBRESOURCE = {"accept": "*/*"}


def write_build(directory: Path) -> Path:
    """A directory in the shape the interface's build leaves."""
    asset = directory / ASSET.lstrip("/")
    asset.parent.mkdir(parents=True)
    asset.write_text(SCRIPT, encoding="utf-8")
    (directory / "index.html").write_text(SHELL, encoding="utf-8")
    return directory


@asynccontextmanager
async def serving(tmp_path, frontend_dir):
    """A client of the application over a real scheduler, built with ``frontend_dir``."""
    registry = RegistryManager(registry_path=str(tmp_path / "handler_registry.yaml"))
    execution_log = JobExecutionLog(max_size=5)
    job_executor = JobExecutor(registry, execution_log=execution_log)

    async with AsyncScheduler() as scheduler:
        await scheduler.configure_task(JOB_EXECUTOR_TASK_ID, func=job_executor)
        await scheduler.start_in_background()
        app = create_app(
            scheduler=scheduler,
            registry=registry,
            job_executor=job_executor,
            execution_log=execution_log,
            frontend_dir=frontend_dir,
        )
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(
            transport=transport, base_url="http://schedulezero.test"
        ) as client:
            yield client


# --- The interface --------------------------------------------------------------

async def test_root_answers_the_shell(tmp_path):
    async with serving(tmp_path, write_build(tmp_path / "build")) as client:
        response = await client.get("/", headers=NAVIGATION)

    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/html")
    assert response.text == SHELL


async def test_a_built_asset_answers_200(tmp_path):
    async with serving(tmp_path, write_build(tmp_path / "build")) as client:
        response = await client.get(ASSET, headers=SUBRESOURCE)

    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/javascript")
    assert response.text == SCRIPT


async def test_a_missing_asset_is_404_and_not_a_page(tmp_path):
    async with serving(tmp_path, write_build(tmp_path / "build")) as client:
        response = await client.get("/_app/immutable/entry/gone.js", headers=SUBRESOURCE)

    assert response.status_code == 404
    assert not response.headers["content-type"].startswith("text/html")


@pytest.mark.parametrize("path", ["/schedules", "/schedules/datamart-pull", "/runs?outcome=error"])
async def test_a_deep_link_asking_for_html_answers_the_shell(tmp_path, path):
    async with serving(tmp_path, write_build(tmp_path / "build")) as client:
        response = await client.get(path, headers=NAVIGATION)

    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/html")
    assert response.text == SHELL


async def test_a_deep_link_not_asking_for_html_is_404(tmp_path):
    async with serving(tmp_path, write_build(tmp_path / "build")) as client:
        response = await client.get("/schedules", headers=SUBRESOURCE)

    assert response.status_code == 404


async def test_the_interface_takes_no_writes(tmp_path):
    async with serving(tmp_path, write_build(tmp_path / "build")) as client:
        to_the_shell = await client.post("/")
        to_a_page = await client.post("/schedules")

    assert to_the_shell.status_code == 405
    assert to_a_page.status_code == 404


async def test_a_path_outside_the_build_is_not_served(tmp_path):
    (tmp_path / "secret.txt").write_text("not for serving", encoding="utf-8")
    async with serving(tmp_path, write_build(tmp_path / "build")) as client:
        response = await client.get("/%2e%2e/secret.txt", headers=SUBRESOURCE)

    assert response.status_code == 404


# --- The API beside it ------------------------------------------------------------

async def api_answers(client) -> dict[str, tuple[int, str]]:
    """What the API's own paths answer, as (status, content type) by request."""
    asked = {
        "health": await client.get("/api/health", headers=NAVIGATION),
        "schedules": await client.get("/api/schedules", headers=NAVIGATION),
        "handlers": await client.get("/api/handlers"),
        "about": await client.get("/about.json", headers=NAVIGATION),
        "openapi": await client.get("/openapi.json"),
        "docs": await client.get("/docs", headers=NAVIGATION),
        "trailing slash": await client.get("/api/schedules/", headers=NAVIGATION),
        "wrong method": await client.get("/api/schedule", headers=NAVIGATION),
        "unknown, from a script": await client.get("/api/nothing", headers=SUBRESOURCE),
        "bad body": await client.post("/api/schedule", json={}),
    }
    return {
        name: (response.status_code, response.headers.get("content-type", ""))
        for name, response in asked.items()
    }


async def test_api_paths_answer_the_same_with_and_without_the_interface(tmp_path):
    async with serving(tmp_path, None) as client:
        alone = await api_answers(client)
    async with serving(tmp_path, write_build(tmp_path / "build")) as client:
        beside = await api_answers(client)

    assert beside == alone
    assert alone["health"] == (200, "application/json")
    assert alone["schedules"] == (200, "application/json")
    assert alone["about"] == (200, "application/json")
    assert alone["docs"][0] == 200
    assert alone["trailing slash"][0] == 307
    assert alone["wrong method"][0] == 405
    assert alone["unknown, from a script"] == (404, "application/json")
    assert alone["bad body"][0] == 422


async def test_an_unknown_api_path_asked_for_as_a_page_gets_the_app(tmp_path):
    # FastAPI's frontend routes answer any path no route matched, and a path
    # under /api/ that names no route is one of them. A browser is given the
    # app, which says there is no such page; a client asking for JSON is
    # given the 404 it was given before (the test above).
    async with serving(tmp_path, write_build(tmp_path / "build")) as client:
        response = await client.get("/api/nothing", headers=NAVIGATION)

    assert response.status_code == 200
    assert response.text == SHELL


@pytest.mark.parametrize("directory", ["absent", "empty", "none"])
async def test_without_a_build_the_api_is_served_alone(tmp_path, directory):
    if directory == "empty":
        (tmp_path / "empty").mkdir()
    frontend_dir = None if directory == "none" else tmp_path / directory

    async with serving(tmp_path, frontend_dir) as client:
        health = await client.get("/api/health")
        schedules = await client.get("/api/schedules")
        root = await client.get("/", headers=NAVIGATION)
        deep = await client.get("/schedules", headers=NAVIGATION)

    assert health.status_code == 200
    assert schedules.json() == {"schedules": [], "count": 0}
    assert root.status_code == 404
    assert deep.status_code == 404


async def test_the_real_build_is_served(tmp_path):
    """The interface as `npm run build` wrote it: its shell and everything the shell loads."""
    if not (REAL_BUILD / "index.html").is_file():
        pytest.skip("frontend/build is not built: run `npm ci && npm run build` in frontend/")

    async with serving(tmp_path, REAL_BUILD) as client:
        shell = await client.get("/", headers=NAVIGATION)
        deep = await client.get("/schedules", headers=NAVIGATION)
        loaded = sorted(set(re.findall(r'"(/_app/[^"]+)"', shell.text)))
        assets = [await client.get(path, headers=SUBRESOURCE) for path in loaded]

    assert shell.status_code == 200
    assert deep.text == shell.text
    assert loaded, "the shell loads nothing from /_app/"
    assert [(path, r.status_code) for path, r in zip(loaded, assets)] == [(path, 200) for path in loaded]


# --- The about document -------------------------------------------------------------

async def test_about_names_the_running_code(tmp_path):
    async with serving(tmp_path, None) as client:
        response = await client.get("/about.json")

    assert response.status_code == 200
    assert response.headers["cache-control"] == "no-cache"
    document = response.json()
    assert set(document) == {"id", "name", "version", "commit", "document", "libraries"}
    assert document["id"] == "schedulezero"
    assert document["name"] == "ScheduleZero"
    assert document["version"] == version("schedule-zero")
    assert document["document"] is None


async def test_about_lists_the_direct_requirements_as_installed(tmp_path):
    async with serving(tmp_path, None) as client:
        libraries = (await client.get("/about.json")).json()["libraries"]

    by_name = {library["name"].lower(): library for library in libraries}
    for name in ("apscheduler", "fastapi", "uvicorn", "pyzmq", "sqlalchemy"):
        assert by_name[name]["version"] == version(name)
        assert by_name[name]["libraries"] == []
    assert [library["name"].lower() for library in libraries] == sorted(by_name)
    # The development group is not what the server runs on.
    assert "pytest" not in by_name


async def test_about_is_the_document_and_not_the_shell(tmp_path):
    async with serving(tmp_path, write_build(tmp_path / "build")) as client:
        response = await client.get("/about.json", headers=NAVIGATION)

    assert response.headers["content-type"] == "application/json"
    assert response.json()["id"] == "schedulezero"


def test_commit_is_head_in_a_source_checkout():
    commit = about_module.read_commit()

    if not (REPO_ROOT / ".git").exists():
        assert commit is None
    else:
        assert commit is not None and re.fullmatch(r"[0-9a-f]{40}", commit)


def test_commit_is_none_outside_a_repository(tmp_path):
    assert about_module.read_commit(tmp_path) is None


def test_commit_is_none_for_an_installed_package(tmp_path, monkeypatch):
    # An installed package's parent is site-packages, not src: it must not
    # read a repository that happens to be around it.
    (tmp_path / ".git").mkdir()
    monkeypatch.setattr(about_module, "_PACKAGE_PARENT", tmp_path / "site-packages")

    assert about_module.read_commit(tmp_path) is None


# --- The configured directory ---------------------------------------------------------

def test_the_interface_directory_is_configured(monkeypatch):
    monkeypatch.delenv("SCHEDULEZERO_FRONTEND_DIR", raising=False)
    default = deployment_config.get_deployment_config("default").frontend_dir
    assert default == "frontend/build"

    monkeypatch.setenv("SCHEDULEZERO_FRONTEND_DIR", "/srv/schedulezero/interface")
    try:
        configured = deployment_config.get_deployment_config("default").frontend_dir
        assert configured == "/srv/schedulezero/interface"
    finally:
        # get_deployment_config changes the shared default in place.
        deployment_config.DEPLOYMENTS["default"].frontend_dir = default
