"""What this server says about the code it is running, at ``/about.json``.

The interface's top bar shows the version, and its version dialog the commit
and the libraries. Both are read from this document. Its shape, ``AboutOut``,
is the one the shared app shell reads (``frontend/vendor/``). It is declared
here and not imported, because the shell is a browser package and no Python
package publishes the model.

The commit is HEAD of the repository the code runs from, and only when the
package sits in a source checkout: an installed wheel never reads a
repository that happens to surround it. Anything else is null, never an
error. Everything is read once per process, since the running code cannot
change under it.
"""
import re
import subprocess
from functools import lru_cache
from importlib.metadata import PackageNotFoundError, requires, version
from pathlib import Path

from pydantic import BaseModel, Field

APP_ID = "schedulezero"
APP_NAME = "ScheduleZero"
DISTRIBUTION = "schedule-zero"

# src/schedule_zero/web/about.py: in a checkout the repository is three
# directories up, and the package's parent is ``src``.
_PACKAGE_PARENT = Path(__file__).resolve().parents[2]
REPOSITORY = _PACKAGE_PARENT.parent

_COMMIT = re.compile(r"[0-9a-f]{40}|[0-9a-f]{64}")
_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]*")


class AboutLibrary(BaseModel):
    """A library the distribution requires, at its installed version."""

    name: str
    version: str
    libraries: list[AboutLibrary] = Field(
        default_factory=list,
        description="What this library requires in turn; empty at one level.",
    )


class AboutDocument(BaseModel):
    """The application document an instance is configured with. ScheduleZero has none."""

    ref: str
    name: str
    version: str | None = None


class AboutOut(BaseModel):
    """What the server reports about the code it is running."""

    id: str = Field(description="The app's id; machine-readable.")
    name: str = Field(description="The app's name, display text.")
    version: str = Field(description="The installed distribution's version.")
    commit: str | None = Field(
        description="The commit the code runs from, in a source checkout; otherwise null."
    )
    document: AboutDocument | None = None
    libraries: list[AboutLibrary] = Field(
        default_factory=list,
        description="The distribution's direct requirements, as installed.",
    )


def read_commit(repository: Path = REPOSITORY) -> str | None:
    """HEAD of ``repository`` when the package runs from its ``src``; else None."""
    if _PACKAGE_PARENT.name != "src" or not (repository / ".git").exists():
        return None
    try:
        commit = subprocess.run(
            ["git", "rev-parse", "HEAD"],
            cwd=repository,
            check=True,
            capture_output=True,
            text=True,
            timeout=5,
        ).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return None
    return commit if _COMMIT.fullmatch(commit) else None


def direct_libraries(distribution: str = DISTRIBUTION) -> list[AboutLibrary]:
    """The distribution's requirements installed here, one level, without extras."""
    found: dict[str, AboutLibrary] = {}
    for requirement in requires(distribution) or []:
        if "extra ==" in requirement.replace('"', "").replace("'", ""):
            continue
        match = _NAME.match(requirement)
        if match is None:
            continue
        name = match.group(0)
        try:
            found.setdefault(name.lower(), AboutLibrary(name=name, version=version(name)))
        except PackageNotFoundError:
            continue  # a requirement whose marker excludes this interpreter
    return sorted(found.values(), key=lambda library: library.name.lower())


@lru_cache(maxsize=1)
def about() -> AboutOut:
    """The about document of this process."""
    return AboutOut(
        id=APP_ID,
        name=APP_NAME,
        version=version(DISTRIBUTION),
        commit=read_commit(),
        libraries=direct_libraries(),
    )
