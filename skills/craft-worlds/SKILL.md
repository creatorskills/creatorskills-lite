---
name: craft-worlds
description: Direct and render original short films in which one recognizable subject changes material as it crosses craft traditions. Use for looping craft transformations, a character turnaround, a world-by-world storyboard, or dual-format motion cuts with the user's own image and video models.
---

# Craft Worlds

One subject runs through several craft worlds of one region and turns into each material on screen. The film loops, comes in 16:9 and 9:16, and carries a score in the instruments of that region. This skill plans it, queues every image and clip, checks each take, and cuts and scores the result. It needs an image model and a video model. It never chooses or pays for one by itself.

Work from the skill folder. Keep every film in a fresh folder outside it. Run each command on its own and read its JSON before the next one.

## Install and check

If this file has a "First run" section above, its setup check covers this part. Do that and go on with Step 0.

1. **Where the folder goes.** Keep the whole `craft-worlds` folder together, with SKILL.md at its top, in the skills folder of the agent: `~/.claude/skills/craft-worlds` for Claude Code (or `.claude/skills/craft-worlds` inside one project), and `~/.agents/skills/craft-worlds` for Codex (or `.agents/skills/craft-worlds` inside one project). For another agent use its own skills folder. Every command below is run from inside that folder.
2. **The shared scripts.** `scripts/video_cards` belongs inside the skill. If it is missing, the copy is incomplete: install the skill again.
3. **What the machine needs.** Python 3.11 or newer, FFmpeg with ffprobe, and four Python packages: `numpy`, `pillow`, `opencv-python-headless` and `jsonschema`. Check them with:

   ```sh
   python3 -B scripts/needs.py
   ```

   It names each missing part and gives the install command for this Python. Run that command with the user's agreement, then check again. If you made a private environment, use its python for every command below.

## Step 0: set up the models first

Run this before anything else, every time:

```sh
python3 -B scripts/provider.py setup status --skill craft-worlds
```

If `ready` is true, go to Step 1. If not, stop planning and take the user through setup now. Do not wait for them to raise it.

1. Explain the three routes in plain words, from `offers.routes`, and ask which one they want for images and for video. They can differ.
   - **Your own generator** (`host`): you, the agent, already have an image or video tool. The skill writes the exact request for each shot, you make it with your tool, and the skill imports and checks the file.
   - **An API key** (`key`): the user has or opens an account with a listed provider. Read them the list from `offers.video.key` and `offers.image.key`, with what each bills by.
   - **Their own GPU** (`local`): an NVIDIA GPU with the model weights on disk. Offered only when the script finds both.
2. Record the answer. A paid provider needs `--user-chose`, and you add it only after the user has named that provider themselves.

   ```sh
   python3 -B scripts/provider.py setup choose video host
   python3 -B scripts/provider.py setup choose video key --provider card:NAME --rate PRICE --user-chose
   python3 -B scripts/provider.py setup choose image key --provider gpt --model MODEL_ID --rate PRICE_PER_IMAGE --user-chose
   ```

   `--rate` is the user's current price from their own account page, in the unit the list shows. Ask for it. Never guess it.
3. Run `setup status` again and follow `next` for each kind:
   - `set_key`: give the user the page in `page` and the variable names in `set`, and read them `say`. They set the key in their own terminal and restart you from it. Never ask for a key in chat. Never write a key to a file.
   - `check_key`: run `python3 -B scripts/provider.py setup check video` (or `image`). It confirms the variable is set and, where the provider allows it, that the key is accepted. This check is free. If the provider refuses the key, say so and return to `set_key`.
   - `trial`: run `python3 -B scripts/provider.py setup trial /path/to/setup-folder`. It prints one cheapest clip with its price and what is sent where. Read that to the user and wait for a clear yes. Then run the same command with `--approve APPROVAL`. Play the clip.
   - `ready`: go on.

To switch later, run `setup choose` again. If `plan` ever answers "No image route is set up" or "No video route is set up", you skipped this step: come back here. A key that happens to be in the environment is not a choice. [More on providers and custom cards](scripts/video_cards/README.md).

## Step 1: direct the loop

Ask for a subject, one recognizable marking, and the moving object it follows. Give the mark a precise place on the right side of the body, which faces the camera as the subject runs to the right. Use an original design and a new sequence of actions. Keep licensed input separate from inspiration. Never include frames, watermarks or mascots from a reference film.

1. Start from [the Japanese lamb brief](examples/japan.json). It is the film shown on the website: a lamb chasing a temari ball through three crafts. The website film used `"seconds": 6`; set it when the chosen model can make clips that long. The brief says 4 so every model can start. The brief describes the character. The place, the staging, the material of the body and the light of each craft come from the skill. Read [regional sources and motifs](references/traditions.md). Choose Japan, Korea or Southeast Asia, or give an ordered list of crafts. Insist on a material change in the subject itself. In a glazed bowl the lamb becomes glazed porcelain with cobalt brush lines, and it runs up the curved wall of the bowl.
   - **Your own character.** Describe in `subject` its kind, colour, coat and the shapes that identify it, such as horns, ears or tail. The skill adds the proportions of a round young cub. Set `look` only when the user wants other proportions, or when the subject is not an animal.
   - **Your own world, or a change to one.** Each entry of `worlds` may give `place`, `footing`, `body` and `light`. Write a place to run through, not a backdrop. [How to write a world](references/traditions.md#write-a-world).
2. Give the mark and the prop one vivid colour each and state them as `anchor_color` and `driver_color` (`#RRGGBB`). The skill uses them to check that the mark is still there in every take and to follow the subject in the portrait cut. Leave them out when the mark has no single colour.
3. Write UTF-8 JSON with a serializer. The brief names no engine: the routes from Step 0 are used. See [the engine guide](references/engines.md) for every field.
4. Run `python3 -B scripts/craft.py /path/to/film plan /path/to/brief.json`. Show the user the shot table from storyboard.json, each price, `full_price` for one attempt at everything, `retake_limit` and `worst_case_price` if every job used all its retakes. Show the model IDs and whether frames leave the machine. Local compute can still have a cost.
5. Confirm the circulation of the prop through the cut, a single move per shot, and a return to the first pose. Change the brief and plan in a new folder if the user wants different timing or worlds.

### Direct the movement

For a transition, prefer an engine that accepts both a first and a last frame. Choose five or six seconds per world where the engine offers it. With such an engine each world clip opens on its accepted keyframe, so the subject is already made of that craft: it runs through the world, follows the moving prop and stays in the same material. The change of material happens in the separate bridge after each world, including the return, as the subject goes through the physical way out of that world: the curl of the wave, the round window, the lifted corner of lacquer. With a first-frame-only engine there are no bridges, and the change happens in the last beat of each clip.

Give every shot a visible action cycle. For a lamb show the hind legs compress, push off, reach and land. A phoenix raises, drives and folds its wings. Set motion_cycle for a custom subject. Time the physical handoff to the last beat. Maintain the travel direction through contact. Bring the subject, mark and prop back to their opening placement for the final seam.

## Step 2: make and inspect each stage

Run `python3 -B scripts/craft.py /path/to/film quote` for the next stage. Tell the user its `estimate` and its `worst_case`, and obtain consent for that scope. The approval ID binds those values. The ID alone is not permission. Pass it to `python3 -B scripts/craft.py /path/to/film run APPROVAL_ID` only after consent. The stages are master, trial-keys, trial, batch-keys, batch and bridges.

### What is checked for you

Every new clip is measured the moment it arrives: length, mean motion, held frames, a cut inside the take, and, when the brief gives `anchor_color`, whether the mark is still there. A clip that fails is rejected with the measurement, the direction is corrected, the seed is changed and it is made again inside the same approved stage. This happens at most `retake_limit` times per job (2 unless the brief sets `retakes`), which is why the quote shows a worst case.

When a job has used its retakes, the queue stops with scope `stopped`. `quote` then lists exactly what failed and the options. Read both to the user. Do not work around it. If they accept the extra cost of one more attempt, run `python3 -B scripts/craft.py /path/to/film allow clip1 1` and quote again.

A measurement can be wrong, for example when the mark is hidden for most of a bridge. If you have watched the rejected take and it is sound, run `python3 -B scripts/craft.py /path/to/film reopen clip1 "What you saw"`. The take then waits for your review like any other, and the override is kept in qa.json.

### What you check by eye

A take that passes the measurements waits for your review.

- Inspect the front, side and rear views in the master image. Confirm proportions, marking and handedness. Reject inconsistent views. Compare each keyframe to the accepted master: the head-to-body ratio, face and silhouette must be the same individual.
- Zoom in on the mark in the master, in every keyframe and in every clip. It must be plain: no letters, characters, seal carving, face or pattern inside. The automatic check only looks for its colour, so this one is yours. Reject with `anchor` and revise with the plain shape you want.
- Check that each keyframe is a place. The subject touches the ground of that world, the world goes on behind it and past the frame, and its whole body is made of the craft with no real fur left. A subject in front of a pattern fails `material`.
- The trial creates only the necessary keyframes, then one video. Watch the full clip and every numbered frame page in qa.json, in sequence. Show the trial to the user before requesting batch approval. Review each remaining still before the batch of clips.
- Check species and limb count, anchor position, absence of reference-film residue, integration into the material, unexplained objects, and transition continuity. On stills assess whether the pose enables the exit. Record actual observations.
- For stills, use `python3 -B scripts/craft.py /path/to/film review key1 accept "OBSERVATIONS"`. Use master for the turnaround.
- Play each clip and examine every page. Record the times of the movement phases with `--cycle` and the contact, occlusion and resulting material with `--handoff`. A drifting pose, moving background or lighting change alone fails motion_cycle. A cut or fade between unrelated worlds fails physical_transition. On the last clip, compare the opening and closing frames side by side and record pose, prop and travel direction with `--loop`. A jump on replay fails loop_closure.
- On a bridge, add `--change-at SECONDS` for the moment the new material is complete. The music accent lands there. Leave it out and the moment is measured from the picture.

```sh
python3 -B scripts/craft.py /path/to/film review clip3 accept "Identity and material observations" \
  --cycle "Time points and visible limb positions" \
  --handoff "What made contact and how the next material appeared" \
  --loop "How the closing pose, prop and direction join clip1"
```

- Reject a failed take with `python3 -B scripts/craft.py /path/to/film review clip1 motion_cycle,physical_transition "Describe the defect and time"`. List only the checks that failed. Then give the new direction with `python3 -B scripts/craft.py /path/to/film revise clip1 "Bend the hocks before pushing the page up with a hoof."` and quote again. Your rejections count against the same retake limit. Retakes preserve earlier attempts.
- If a result is uncertain, stop. Check the provider ledger and output folder. Never resend a request with an unknown outcome. See [interrupted requests](references/engines.md#interrupted-requests).

### Your own generator

With the `host` route, `run` calls no service. It writes `handoff/ID/brief.json` with the exact prompt, negative prompt, length and references. `master.png` is for identity only. `first.png` is the opening frame. `last.png`, on bridges, shows the composition to arrive at. Generate one file per job with your own tool. Tell your tool that the last image is where the picture must arrive by moving, not a still to hold at the end. Then import it:

```sh
python3 -B scripts/craft.py /path/to/film attach clip1 /path/to/clip1.mp4
```

Use png for stills. The import runs the same automatic checks and prints `automatic_check`. If it failed, quote and run again to get a corrected handoff. Host jobs cost nothing in the quote and still need the approval ID.

### Guided bridges

With first and last frame support, each world clip is reviewed for a full motion cycle and the bridges stage follows with its own approval. Each bridge costs a full provider clip. The script extracts the real last frame of the outgoing clip and the real first frame of the incoming clip. The last bridge returns to clip1. Review each bridge with `--handoff`, adding `--loop` on the final one. Reject any visible cut. If a source changes, regenerate both affected bridges.

## Step 3: finish

Run `python3 -B scripts/craft.py /path/to/film export` after every take is accepted. It writes wide.mp4 (1920×1080), tall.mp4 (1080×1920), score.wav, beats.json and edit.json. The cut is made from measurements, with nothing for you to tune. [How the edit and the score work](references/edit.md).

- **Timing.** Every take plays at its own speed. Held frames at the start or end of a take are trimmed. A world whose camera starts slowly and then settles has its opening brought up to the settled pace.
- **Seams.** Every join is measured. A seam that jumps is first closed by dropping a few frames either side, then by four in-between frames made from the motion. A slow stretch that crosses a seam is sped up to twice the speed with an eased start and end.
- **Loop.** The film ends on the frame closest to its first frame.
- **Portrait.** The window follows the mark and the prop and widens when the prop runs ahead. Without colours, or when the mark cannot be found in enough frames, the whole frame is fitted over a soft fill.
- **Music.** A score in the region's own instruments and scale, written fresh from the seed, with an accent on every material change and a tail that wraps into the start. It is set to about −15 LUFS with the true peak under −1 dBFS.

Read `edit` in the output and edit.json. If `needs_attention` is not empty, read each line to the user: it names the seam or frames and what to retake. Then review wide.mp4 and tall.mp4 at full speed, around every cut and across the loop by playing each twice, and every page in wide.frames.json and tall.frames.json. Listen for the accent on each material change.

Options: `--music off`, `--music cues` for the plain cue sounds, or `--music /path/to/file` for the user's own track, which must be at least as long as the film and is trimmed and levelled to the same target. `--portrait fit` or `--portrait crop`, with `--portrait-width 0.64` to keep the central 64% of the width. `--no-ramp` and `--no-smooth` leave the seams as they are, and `--no-even` leaves a slow opening as it is. `--timing beats` retimes every world to its planned slot on a fixed grid.

If a crop or seam still fails, hold the cut and reopen the take with review. Do not remove a world to bypass review. Deliver both cuts, storyboard.json, beats.json, edit.json, qa.json and the frame pages. Keep private source images and credentials out of the delivery.

## Frame review

Each page shows up to 16 consecutive frames, left to right and top to bottom. Check every tile in order, including the last partial page. Inspect the original at full resolution when uncertain. A flag points to a possible issue. It never replaces visual inspection. Check for slipping markings, sudden prop or background changes and static poses lasting more than two seconds without camera movement. Each clip also records `motion`: the mean luma change between consecutive frames at 320 px width, on a 0–255 scale. Below 3 adds `low_motion`. Six or more held frames add `freeze`, and a single-frame change far above the clip's median adds `jump`. Many generators pad a target end image as a still tail after a jump. Camera movement alone can raise the motion value, so never accept on the number. Record the affected frame numbers in the review note. Accept only after viewing all pages. Page generation leaves the reviews of the final cuts pending.
