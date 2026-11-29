"""The clock's sound files and their provenance.

The recordings live in ``sounds/`` beside this module.  ``sounds/ATTRIBUTION.md``
records, for every file, where it came from, who made it, its licence and what
was edited; ``read_attribution`` parses that table so the tests can hold the
files to it.
"""
from __future__ import annotations

import hashlib
import struct
from dataclasses import dataclass
from pathlib import Path

SOUND_DIR = Path(__file__).with_name("sounds")
ATTRIBUTION_FILE = SOUND_DIR / "ATTRIBUTION.md"

# Only these licences may ship with the test bed.
ALLOWED_LICENCES = ("CC0 1.0", "CC BY 3.0", "CC BY 4.0")

HOUR_BONG = SOUND_DIR / "hour_bong.ogg"
QUARTER_CHIMES = {
    1: SOUND_DIR / "quarter_1.ogg",
    2: SOUND_DIR / "quarter_2.ogg",
    3: SOUND_DIR / "quarter_3.ogg",
}

# Seconds between hour strikes, measured on the source recording of this clock
# striking six: the last four gaps between strikes are 1.87 s to 1.91 s.
STRIKE_INTERVAL_S = 1.9


@dataclass(frozen=True)
class OggInfo:
    sample_rate: int
    channels: int
    duration_s: float


@dataclass(frozen=True)
class AttributionRow:
    file: str
    used_for: str
    source_url: str
    author: str
    licence: str
    edit: str
    sha256: str


def sound_files() -> list[Path]:
    """Every sound file shipped with the test bed."""
    return sorted(SOUND_DIR.glob("*.ogg"))


def sha256_of(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def ogg_info(path: Path) -> OggInfo:
    """Read sample rate, channel count and duration from an Ogg Vorbis file.

    Reads the Vorbis identification header on the first Ogg page and the
    granule position (the sample count) of the last page; nothing is decoded.
    """
    data = path.read_bytes()
    if data[:4] != b"OggS":
        raise ValueError(f"{path.name} is not an Ogg file")
    segment_count = data[26]
    packet = data[27 + segment_count :]
    if packet[:7] != b"\x01vorbis":
        raise ValueError(f"{path.name} does not start with a Vorbis identification header")
    channels = packet[11]
    (sample_rate,) = struct.unpack_from("<I", packet, 12)
    last_page = data.rfind(b"OggS")
    (granule_position,) = struct.unpack_from("<q", data, last_page + 6)
    return OggInfo(sample_rate=sample_rate, channels=channels, duration_s=granule_position / sample_rate)


def read_attribution(path: Path = ATTRIBUTION_FILE) -> list[AttributionRow]:
    """Parse the sound table in the ATTRIBUTION file, one row per sound file."""
    rows: list[AttributionRow] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        cells = [cell.strip() for cell in line.strip().strip("|").split("|")]
        if len(cells) != 7 or not cells[0].endswith(".ogg`"):
            continue
        cells = [cell.strip("`") for cell in cells]
        rows.append(AttributionRow(*cells))
    return rows
