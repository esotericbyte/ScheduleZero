# Sound attribution

Every sound in this directory is cut from one Freesound pack: recordings of a 1920s Gustav Becker wall clock chiming the Westminster quarters, made by Freesound user claudius9uk with a Rode NT2A microphone and published under CC0 1.0.

Pack: `gustav_becker_wall_clock_1920s`, https://freesound.org/people/claudius9uk/packs/6224/

Licence: CC0 1.0 Universal, https://creativecommons.org/publicdomain/zero/1.0/. The licence was read on each sound's own Freesound page on 2026-11-29. CC0 asks for no credit; the credit below is given anyway.

## 1 Files

| File | Used for | Source URL | Author | Licence | Edit | SHA-256 |
|---|---|---|---|---|---|---|
| `quarter_1.ogg` | Quarter chime at :15 | https://freesound.org/people/claudius9uk/sounds/96714/ | claudius9uk | CC0 1.0 | Cut 1.60 s to 15.60 s of the source; 5 ms fade-in; 2.0 s fade-out; peak set to -1 dBFS; re-encoded | 8bca208affadf8836aa57c4d76915cf2f1ed9432c8e7c18339343b4e6b7146ca |
| `quarter_2.ogg` | Quarter chime at :30 | https://freesound.org/people/claudius9uk/sounds/96715/ | claudius9uk | CC0 1.0 | Cut 1.87 s to 16.90 s of the source; 5 ms fade-in; 2.0 s fade-out; peak set to -1 dBFS; re-encoded | 6a07cd84ebf871103ef4541b52de505a71753c4e43f4bff90740e129833f93cf |
| `quarter_3.ogg` | Quarter chime at :45 | https://freesound.org/people/claudius9uk/sounds/96716/ | claudius9uk | CC0 1.0 | Cut 1.78 s to 23.80 s of the source; 5 ms fade-in; 2.0 s fade-out; peak set to -1 dBFS; re-encoded | 5c03f5ef4eaa22575c4b73c729db4566c3ad7b1d9379bc88308005ba9176728b |
| `hour_bong.ogg` | One hour strike | https://freesound.org/people/claudius9uk/sounds/96717/ | claudius9uk | CC0 1.0 | Cut 25.05 s to 33.55 s of the source, the last of its six strikes; 5 ms fade-in; 3.0 s fade-out; peak set to -1 dBFS; re-encoded | 1df1b82a759a9b700f364ee728cda29f8da75877bff5952699703fec08bee3b5 |

## 2 Source titles

1. `quarter_1.ogg` is from "1_gustav_becker_westminster_quarter.wav".
2. `quarter_2.ogg` is from "2_gustav_becker_westminster_half.wav".
3. `quarter_3.ogg` is from "3_gustav_becker_westminster_three_quarter.wav".
4. `hour_bong.ogg` is from "4_gustav_becker_westminster_hour.wav", which chimes the hour and strikes six.

## 3 What was downloaded

The originals are 44.1 kHz, 16-bit, mono WAV files. Freesound serves an original only to a logged-in account, so each file here was cut from Freesound's own high-quality Ogg Vorbis preview of that original (44.1 kHz, mono, about 110 kbit/s), fetched from `https://cdn.freesound.org/previews/96/<sound id>_1623214-hq.ogg`. The files in this directory are therefore a second lossy generation. Anyone with a Freesound account can download the WAV originals from the source URLs above and repeat the cuts.

## 4 The edits

The same four steps were applied to every file, and nothing else: no equalisation, no noise reduction, no pitch or speed change, no mixing.

1. Cut. Each quarter recording opens with the click of the chime train releasing and about a second and a half of near silence; the cut starts just before the first chime note so the chime begins when it is scheduled. Each quarter cut ends where the ring has fallen about 40 dB below the peak; the hour strike is faded out from about 27 dB below its peak. The hour strike is the last of the six strikes in the source, the only one that rings out with no later strike over it; the clunk of the strike train stopping, about 2.2 s after the strike, is part of the recording and was left in.
2. Fade. A 5 ms linear fade-in and a raised-cosine fade-out of the length given in the table.
3. Level. Gain applied so the peak sits at -1 dBFS; the previews peaked at full scale.
4. Encode. Ogg Vorbis, 44.1 kHz, mono, libsndfile 1.2.2 at Vorbis quality 0.7 (about 120 kbit/s), through python-soundfile 0.14.0.

On the source of `hour_bong.ogg` the clock strikes about 1.9 s apart: the last four gaps between its six strikes are 1.87 s to 1.91 s. The handler does not use that interval. It plays the strike recording through to its end, 8.5 s, before it starts the next strike.
