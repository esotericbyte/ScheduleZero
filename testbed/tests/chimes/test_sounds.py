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

# The recordings the example soundscape plays; the default clock uses none of them.
SOUNDSCAPE_SOUNDS = {
    "bell_church.ogg",
    "bells_sleigh.ogg",
    "bird_blackbird.ogg",
    "bird_cuckoo.ogg",
    "bird_nightingale.ogg",
    "whale_song_1.ogg",
    "whale_song_2.ogg",
}

# The hand bells: one chromatic octave by sounding pitch, C6 to C7, and four more.
HANDBELL_NOTES = ("C6", "Cs6", "D6", "Ds6", "E6", "F6", "Fs6", "G6", "Gs6", "A6", "As6", "B6", "C7")
HANDBELL_SOUNDS = {f"handbell_{note}.ogg" for note in HANDBELL_NOTES} | {
    "handbell_chromatic_run.ogg",
    "handbell_cluster.ogg",
    "handbell_cluster_reverse.ogg",
    "handbell_multi_tongue.ogg",
}


def test_sound_directory_holds_only_the_sounds_and_their_attribution() -> None:
    names = {path.name for path in SOUND_DIR.iterdir()}
    clock_sounds = {"hour_bong.ogg", "quarter_1.ogg", "quarter_2.ogg", "quarter_3.ogg"}
    assert names == {"ATTRIBUTION.md"} | clock_sounds | SOUNDSCAPE_SOUNDS | HANDBELL_SOUNDS
    assert {path.name for path in sound_files()} == clock_sounds | SOUNDSCAPE_SOUNDS | HANDBELL_SOUNDS
    assert {HOUR_BONG.name, *(path.name for path in QUARTER_CHIMES.values())} == clock_sounds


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


def test_soundscape_sounds_are_short() -> None:
    for name in sorted(SOUNDSCAPE_SOUNDS):
        assert 5 <= ogg_info(SOUND_DIR / name).duration_s <= 15, name


def test_handbells_are_short_and_say_they_are_freesound_previews() -> None:
    rows = {row.file: row for row in read_attribution()}
    for name in sorted(HANDBELL_SOUNDS):
        assert 3 <= ogg_info(SOUND_DIR / name).duration_s <= 16, name
        assert rows[name].source_url.startswith("https://freesound.org/people/"), name
        assert "Freesound's Ogg preview" in rows[name].edit, name


def test_only_cc0_and_cc_by_are_allowed() -> None:
    assert all(licence == "CC0 1.0" or licence.startswith("CC BY ") for licence in ALLOWED_LICENCES)
