"""Every shipped sound is accounted for in the ATTRIBUTION file.

Tier: testbed.  These checks hold the sound files to their provenance record:
a file that is swapped or added without its source, author, licence and edit
being written down fails here.
"""
from __future__ import annotations

from schedule_zero_testbed.sounds import (
    ALLOWED_LICENCES,
    ATTRIBUTION_FILE,
    HOUR_BONG,
    QUARTER_CHIMES,
    SOUND_DIR,
    ogg_info,
    read_attribution,
    sha256_of,
    sound_files,
)

MAX_BYTES = 400 * 1024


def test_sound_directory_holds_only_the_sounds_and_their_attribution() -> None:
    names = sorted(path.name for path in SOUND_DIR.iterdir())
    assert names == ["ATTRIBUTION.md", "hour_bong.ogg", "quarter_1.ogg", "quarter_2.ogg", "quarter_3.ogg"]
    assert set(sound_files()) == {HOUR_BONG, *QUARTER_CHIMES.values()}


def test_every_sound_has_exactly_one_attribution_row() -> None:
    rows = read_attribution()
    assert sorted(row.file for row in rows) == sorted(path.name for path in sound_files())


def test_every_row_is_complete_and_under_an_allowed_licence() -> None:
    for row in read_attribution():
        assert row.licence in ALLOWED_LICENCES, f"{row.file}: {row.licence}"
        assert row.source_url.startswith("https://"), row.file
        assert row.author, row.file
        assert row.edit, row.file
        assert row.used_for, row.file


def test_no_excluded_licence_terms_appear_in_the_attribution() -> None:
    text = ATTRIBUTION_FILE.read_text(encoding="utf-8")
    for term in ("BY-NC", "BY-ND", "BY-SA", "NonCommercial", "NoDerivatives", "ShareAlike"):
        assert term not in text


def test_files_match_the_checksums_recorded_for_them() -> None:
    for row in read_attribution():
        assert sha256_of(SOUND_DIR / row.file) == row.sha256, f"{row.file} differs from its attribution row"


def test_files_are_small_44_1_khz_ogg_vorbis() -> None:
    for path in sound_files():
        info = ogg_info(path)
        assert path.stat().st_size <= MAX_BYTES, path.name
        assert (info.sample_rate, info.channels) == (44100, 1), path.name


def test_durations_fit_their_use() -> None:
    assert 6 <= ogg_info(HOUR_BONG).duration_s <= 10
    quarters = [ogg_info(QUARTER_CHIMES[quarter]).duration_s for quarter in (1, 2, 3)]
    assert all(10 <= duration <= 25 for duration in quarters)
    assert quarters[2] > quarters[0], "the three-quarter chime is the longest"
