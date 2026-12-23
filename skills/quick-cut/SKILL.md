---
name: quick-cut
description: Tighten the pauses in a talking video and add captions, on the user's own machine. Use when someone has a recording of a person speaking and asks to cut the dead air, remove silences, speed up a slow take, make a jump cut, or add subtitles or an SRT file.
---

# Quick Cut

One recording in, one tighter captioned video out. Nothing is uploaded.

## Before the first run

Check these and ask the user before installing anything:

- `ffmpeg` and `ffprobe` on the PATH. The captions need an ffmpeg build with libass (`ffmpeg -filters | grep subtitles`).
- Python 3.10 or newer with `faster-whisper` (`pip install faster-whisper`). The first run downloads the `base.en` speech model, about 150 MB. To stay offline, pass a local model folder with `--model`.

## Steps

1. Make the plan. This takes no decisions away from the user:

   ```sh
   python3 scripts/quick_cut.py talk.mp4 --out plan --plan
   ```

2. Read `plan/plan.json`.
   - `words` is the transcript. Fix names and misheard words in `text`. Leave `start` and `end` alone.
   - `pauses` lists every pause that will be shortened. Set `"cut": false` on a pause that is there for effect, such as the beat before a punchline.
   - Tell the user how many seconds will go, and show any word you were unsure about.

3. Render it into a new folder:

   ```sh
   python3 scripts/quick_cut.py talk.mp4 --from-plan plan/plan.json --out final
   ```

4. Check the result before you hand it over. Compare `before`, `after` and `measured` in the printed line, look at a frame with a caption on it, and listen across two or three of the cuts.

The final folder holds `cut.mp4`, `captions.srt` and the `plan.json` that made them.

## Options

| Option | Default | What it does |
| --- | --- | --- |
| `--longest` | 0.6 | Shorten pauses longer than this many seconds |
| `--keep` | 0.3 | Seconds of each pause to leave, so it still breathes |
| `--language` | en | Two-letter code, or `auto`. For other languages use a model without `.en`, such as `base` or `small` |
| `--model` | base.en | A faster-whisper model name or a local folder |
| `--no-burn` | off | Write the SRT but leave the picture clean |
| `--font` | Arial | Any font installed on the machine |

## Limits

- It cuts pauses. It does not find "um", repeated takes or off-topic parts.
- It keeps the original framing.
- Music under the voice hides the pauses. Run it before the music goes in.
- Only work on recordings the user has the right to edit.
