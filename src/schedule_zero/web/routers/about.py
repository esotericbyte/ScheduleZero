"""The about document the interface's top bar reads."""
from fastapi import APIRouter, Response

from ..about import AboutOut, about

router = APIRouter(tags=["server"])


@router.get("/about.json", response_model=AboutOut)
def about_document(response: Response) -> AboutOut:
    """The server's name, version and commit, and its libraries as installed."""
    # Not `async`: the first call asks git for the commit, which must not
    # hold the event loop.
    # A page left open across an upgrade asks again and shows the new version.
    response.headers["Cache-Control"] = "no-cache"
    return about()
