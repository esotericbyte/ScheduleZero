"""Export of the API's OpenAPI document to a file.

``schedulezero openapi-export`` writes ``openapi.json``, which is committed.
Frontend types are generated from that file, so the frontend build needs no
Python, and a change to a schema that was not exported again shows as a
failing test.
"""
import json
import sys
from pathlib import Path

from .app import openapi_schema

DEFAULT_OUTPUT = "openapi.json"


def render_openapi() -> str:
    """The document as the text that is committed: sorted keys, two-space indent."""
    return json.dumps(openapi_schema(), indent=2, sort_keys=True, ensure_ascii=False) + "\n"


def export_openapi(output: str = DEFAULT_OUTPUT) -> None:
    """Write the document to ``output``, or to standard output for ``-``."""
    text = render_openapi()
    if output == "-":
        sys.stdout.write(text)
        return
    Path(output).write_text(text, encoding="utf-8")
    print(f"Wrote {output}")
