# The measured edit and the score

`export` makes every decision from measurements and writes them to edit.json. Nothing here needs hand tuning. This page says what is measured, what is done with it and how to read the report.

## One measure

The change between two frames is the mean absolute difference in brightness at 320 px width, on a 0–255 scale. It is the same number the take review records as `motion`. Typical moving footage sits between 8 and 30. Two frames under 0.5 apart are the same picture.

## What the edit does

| Step | Measured | Action |
| --- | --- | --- |
| Held frames | A run of three or more identical frames at the start or end of a take | Trimmed. `notes` lists the frames kept. |
| Repeated frame | The incoming take opens on the picture the outgoing take ended on | One of the two is dropped. |
| Seam check | The change across each join, against the median change of the eight frames either side. The limit is 1.5 times that median, and at least 4 more than it. | Under the limit: left alone. |
| Trim | A seam over the limit | Up to 12 frames either side are dropped to find the closest pair, when that brings a clear gain. |
| Bridge | Still over the limit after trimming, or more than half the original jump is left, and the change is under 45 | Four in-between frames are made from the motion between the two pictures. |
| Flag | Over 45: two different pictures | Nothing is invented. The seam is listed under `needs_attention`. Retake the incoming take from the real last frame of the outgoing one. |
| Speed ramp | At least 18 frames across a seam, on both sides, moving under 0.6 of the film's median | That stretch plays at twice the speed, easing in and out over four frames. Missing positions are made between frames, never by dropping every second frame. |
| Slow opening | In a world take, how far the background slides between frames. The opening counts as slow when it runs for at least 36 frames at under 0.6 of the pace the take settles into. | The opening is resampled so the background slides at the settled pace from the first frame, at no more than twice the speed. `notes` says how many frames play in how many. |
| Loop point | The change between the first frame of the film and each of the last 24 | The film ends on the closest one. If that is still over the limit, a four-frame bridge closes the loop. |

Without guided bridges, each world starts from its own keyframe and the joins between worlds are planned cuts. They are reported as `cut` and left alone. Only the loop is closed.

Each seam is measured again in the finished wide cut. `after` is the largest change found there and `ok` says whether it is within the limit.

## Portrait cut

With `anchor_color` and `driver_color` in the brief, the export finds the mark as a small compact region of that colour and follows it from frame to frame. The prop is the larger region level with the mark that keeps a steady lead on it. The window is a square of the frame height at its narrowest. It widens smoothly when the prop runs ahead. It pans at no more than 0.8% of the frame width per frame, and widens instead when the subject outruns that. It fills the width of the 9:16 frame and a soft dimmed copy fills the rest.

`portrait.follow.confidence` is the share of frames in which the mark was found. Under 0.6 the export does not trust the track and fits the whole frame instead. Between sightings the position is carried across, and a sighting far from where the mark was last seen is ignored. Scenery of the same colour as the mark lowers the confidence. So does a mark that is not one flat colour.

## Music

`music` in the brief, or `--music` on export, takes one of:

- `auto` (default): the regional score with the world's cue sound under each accent.
- `cues`: a plain pulse with the cue sounds only.
- `off`: a silent track.
- a file path: the user's own music.

| Region | Instruments | Mode |
| --- | --- | --- |
| Japan | Koto and shakuhachi, taiko and shime-daiko, suzu bells | D miyako-bushi: D, E♭, G, A, B♭ |
| Korea | Gayageum and daegeum over a janggu cycle in triple time, jing gong | E♭ pyeongjo: E♭, F, A♭, B♭, C |
| Southeast Asia | Bronze bar instruments, kettle gongs and a great gong, bamboo flute, hand drum | Five tones near slendro, with stretched octaves |

Every sound is computed in scripts/music.py: plucked strings as a noise burst in a damped delay loop, flutes as a few harmonics with a breath band, drums and gongs as decaying partials. There are no samples or recordings. The melodies are written by the script from the project seed inside the mode, so they quote no existing tune and a different seed gives a different piece. The same seed always gives the same piece.

Phrases run from the loop start to each accent. Each accent sits where a new material is complete: at `--change-at` when the reviewer gave it, otherwise at the frame from which the picture stays closer in colour to the end of the bridge than to its start. `accents` in edit.json lists the frame and how it was found. Every note that rings past the end of the film is folded back onto the start, room sound included, so the loop has no seam in the sound.

The mix is set to −15 LUFS and the true peak is kept under −1 dBFS. edit.json holds the script's own figures, ffmpeg's reading of score.wav under `measured`, and its reading of the finished wide.mp4 under `delivered`.

For the user's own file the export stops when the file is shorter than the film and names both lengths. Otherwise it trims the file to the film, adds a short fade at each end and applies one gain to reach the target without pushing the peak past the ceiling. If the file cannot reach the target that way it is left quieter and `note` says so. Use only music the user has the right to publish.

## beats timing

`--timing beats` keeps the fixed grid: every world is retimed to `seconds`, every bridge to one second, at 120 bpm. Use it when the film must have an exact planned length. The seam and loop measurements do not run in this mode.
