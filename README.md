# CreatorSkills Lite

Free video editing skills for Claude Code, Codex and other coding agents. They run on your own machine, and your footage stays there.

## Quick Cut

Give your agent a recording of someone talking. It shortens the long pauses, writes the captions and hands back a finished MP4.

![A 60 second recording before and after Quick Cut. Fourteen cuts bring it down to 40 seconds.](examples/quick-cut.png)

That is the real result for the clip in this repo: [before](examples/before.mp4), [after](examples/after.mp4), [the plan](examples/plan.json) and [the captions](examples/captions.srt). The presenter is AI-generated.

### Install

```sh
npx skills add creatorskills/creatorskills-lite
```

Or as a Claude Code plugin:

```sh
claude plugin marketplace add creatorskills/creatorskills-lite
claude plugin install creatorskills-lite@creatorskills-lite
```

You also need [FFmpeg](https://ffmpeg.org/download.html) and Python 3.10+ with `pip install faster-whisper`. The first run downloads a speech model of about 150 MB. After that it works offline.

### Use

Ask your agent:

> Cut the pauses out of talk.mp4 and add captions. Show me the plan before you render.

You get an editable plan first: every word with its time, and every pause it wants to shorten. Fix a misheard name, keep the pause before your punchline, then render.

To run the script yourself:

```sh
cd skills/quick-cut
python3 scripts/quick_cut.py talk.mp4 --out plan --plan
python3 scripts/quick_cut.py talk.mp4 --from-plan plan/plan.json --out final
```

### What it does not do

It cuts pauses, not words. An "um" stays in, and so does a sentence you said twice. The framing stays as you shot it, and music under the voice hides the pauses, so add music afterwards.

Found a clip it handles badly? [Open an issue](https://github.com/creatorskills/creatorskills-lite/issues) with the printed result line and your `plan.json`.

## The full set

[CreatorSkills](https://creatorskills.dev/skills/?utm_source=github&utm_medium=readme&utm_campaign=lite) is our paid collection. Its Talking-Head Cut also takes out filler words, adds title cards and charts, and makes a vertical version from the same take.

## License

MIT. Use it, change it, ship it in client work.
