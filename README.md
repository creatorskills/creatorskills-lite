# CreatorSkills Lite

Free video skills for any agent that reads skills, including Claude Code and Codex.

- **[Quick Cut](#quick-cut)** shortens the pauses in a talking video and adds captions. It runs on your own machine, and your footage stays there.
- **[Craft Worlds](#craft-worlds)** directs a short looping film with your own image and video models.

## Quick Cut

Give your agent a recording of someone talking. It shortens the long pauses, writes the captions and hands back a finished MP4.

![A 60 second recording before and after Quick Cut. Fourteen cuts bring it down to 40 seconds.](examples/quick-cut.png)

That is the real result for the clip in this repo: [before](examples/before.mp4), [after](examples/after.mp4), [the plan](examples/plan.json) and [the captions](examples/captions.srt). The presenter is AI-generated.

### Install

```sh
npx skills add creatorskills/creatorskills-lite --skill quick-cut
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

## Craft Worlds

One character runs through three crafts of one region and turns into each material on the way: a woodblock print, a paper lantern, lacquer. The last shot leads back into the first.

![Four frames from the Japan sample. The same lamb as a woodblock print, a lit paper lantern, gold on black lacquer, and a woodblock print again.](examples/craft-worlds.jpg)

[Watch the sample with sound](https://creatorskills.dev/free/#craft-worlds). It was made with nothing but this skill and an agent's own image and video generator. Every shot is a first take, and the skill wrote the music.

### What you need

**An image model and a video model.** The skill writes the storyboard and the prompt for every shot, asks before each paid step and checks every frame. The pictures come from one of these:

- **Your agent's own generator.** The skill hands over one brief per shot and checks the result.
- **Your API keys.** OpenAI, Google, Runway, Kling, MiniMax, fal.ai and others. You pay the provider. Keys stay in environment variables.
- **Your own GPU.** FLUX and Wan 2.2, with no API cost.

The first run asks which of these you want and helps you set it up. Without any of them you get the storyboard and the prompts, but no film.

You also need FFmpeg, Python 3.11+ and `pip install pillow numpy opencv-python-headless jsonschema`.

### Install

```sh
npx skills add creatorskills/creatorskills-lite --skill craft-worlds
```

### Use

Ask your agent:

> Use Craft Worlds to plan a film in which a fox travels through three Japanese crafts. Make the pictures and clips with your own generator. Show me the storyboard first.

It covers crafts from Japan, Korea and Southeast Asia, and you can write your own. You approve the character sheet and one trial shot before the rest is made.

## The full set

[CreatorSkills](https://creatorskills.dev/skills/?utm_source=github&utm_medium=readme&utm_campaign=lite) is our paid collection. Its Talking-Head Cut also takes out filler words, adds title cards and charts, and makes a vertical version from the same take.

## License

MIT. Use it, change it, ship it in client work.
