# Engine guide

Use Python 3.11+, Pillow, NumPy, OpenCV, jsonschema 4, ffmpeg with libx264 and AAC, and ffprobe. `python3 -B scripts/needs.py` names what is missing and gives the install command. For the offline engines install PyTorch with CUDA and bfloat16 support, Diffusers, Transformers, Accelerate, sentencepiece, protobuf, ftfy, safetensors and imageio-ffmpeg. Supply complete local Diffusers snapshots that you have permission to use. The skill never requests model access or creates an account.

## Brief

Choose Japan (default), Korea or Southeast Asia for region. Each supplies a subject, anchor, driver and ending. Override the first three in plain text. Omit worlds to use the library. To select a subset, set sequence to regional craft names in order. Use either sequence or worlds. Each entry of worlds is a regional craft name, a four-string array (its name, the material and process, a physical way out, and a foley cue), or an object with `name`, `material`, `exit` and `sound` plus any of `body`, `place`, `footing` and `light`. An object that names a regional craft keeps everything it does not change. A world without staging text gets a complete place built from its own material. See [how to write a world](traditions.md#write-a-world). Keep the action consistent with the subject. Use 2–16 worlds of the same whole-second length, 3–7 s each. A four-second world occupies eight beats at 120 bpm. The planned length is the world count times seconds. The default export plays every take at its own speed, so the finished film is as long as the accepted takes after trimming. With `--timing beats` each cut is the full source clip retimed to fit its slot. See [the edit guide](edit.md).

Other brief fields: `look` (the proportions and design of the character, by default those of a round young cub), `motion_cycle` (the action, by default a gallop or a wingbeat that suits the subject), `anchor_color` and `driver_color` (`#RRGGBB`, one vivid colour each for the mark and the prop), `retakes` (0 to 5 automatic retakes per job, default 2) and `music` (`auto`, `cues`, `off` or a file path).

Supply an up-to-date price from the user's own plan. The image rate covers one output with its inputs. The video rate covers one generated second. Convert flat charges to the matching rate. Token-metered prices need a conservative estimate including inputs. The full estimate covers one master, one still and one clip per world, before retakes. `worst_case_price` is the same total if every job used every retake. A local zero refers only to API charges. Never put a key in a brief, a command line, a file or a report.

### Where the engines come from

Planning takes the image and video engines from the first of these that exists:

1. `image` and `video` objects in the brief. Use them to override the saved route for one film.
2. For video only, a JSON video configuration in the CRAFT_WORLDS_VIDEO environment variable. It accepts the same public fields as the brief's video object.
3. The route saved by `python3 -B scripts/provider.py setup` (see SKILL.md, Step 0).
4. The user's own GPU, only when the weights and a CUDA GPU are found on this machine.

With none of these the plan stops and says to run setup. It never falls back to an engine the user did not choose, and a key in the environment is not a choice. A bad configuration also stops the plan. Credentials belong only in the provider's own environment variables.

Each engine object contains provider, model if required and unit_usd. An example for a user who selected fal-seedance and verified their own per-second USD rate:

```sh
export CRAFT_WORLDS_VIDEO="$(python3 -c 'import json,os; print(json.dumps(dict(provider="fal-seedance",unit_usd=os.environ["USER_RATE_USD"])))')"
python3 -B scripts/craft.py /path/to/new-film plan /path/to/brief.json
```

Set USER_RATE_USD to the verified price first. A start frame alone can leave the subject sliding and the last pose unconstrained. Pick a two-frame endpoint when available. A transition must be visible even when both frames are supplied. Changing an engine requires a new plan and quote.

## Stills

| Provider | Environment | Selection |
| --- | --- | --- |
| host | none | Your agent's own image tool. The queue hands off each still and imports the PNG. |
| flux | FLUX_MODEL_DIR | Offline [FLUX.1-schnell](https://huggingface.co/black-forest-labs/FLUX.1-schnell), four steps, 1024 × 576 |
| gpt | OPENAI_API_KEY | User-supplied [GPT Image ID](https://developers.openai.com/api/reference/resources/images/methods/generate) supporting 1536 × 1024 |
| banana | GEMINI_API_KEY | Current [Nano Banana model ID](https://ai.google.dev/gemini-api/docs/nanobanana) accepting image output and 16:9 |
| seedream | ARK_API_KEY | User-supplied [Seedream ID](https://docs.byteplus.com/en/docs/modelark/image-generation-tutorial) on the Beijing Ark endpoint supporting 2K and base64 |

Nano Banana and Seedream receive the approved master when making a keyframe. GPT Image generation and local FLUX use the written identity with human matching to the master. Inspect framing after the 16:9 fit. Only local FLUX here uses an explicit image seed.

## Motion

| Provider | Environment | Generated duration and framing |
| --- | --- | --- |
| host | none | Your agent's own generator. The queue hands off each job and imports the file. First and last frame references. |
| wan | WAN_MODEL_DIR | Local Wan2.2 TI2V 5B Diffusers, 3–7 s, start frame. The raw output includes the terminal frame. |
| fal-kling, fal-seedance | FAL_KEY | 5 s. [Kling 2.6](https://fal.ai/models/fal-ai/kling-video/v2.6/pro/image-to-video/api) and [Seedance Pro](https://fal.ai/models/fal-ai/bytedance/seedance/v1/pro/image-to-video/api) use adjacent endpoints by default. |
| ark | ARK_API_KEY | 5 s. Supply a compatible Seedance model or ep- deployment. Verify [first and last frame support](https://docs.byteplus.com/en/docs/modelark/create-video-generation-task-api) for the selected endpoint. |
| fal-wan, fal-veo, fal-hailuo | FAL_KEY | 81 frames at 24 fps, 4 s, 6 s respectively. Start frame. |
| kling | KLING_ACCESS_KEY, KLING_SECRET_KEY | 5 s. Start frame. |
| runway | RUNWAYML_API_SECRET | 5 s. Start frame. |
| veo | GOOGLE_CLOUD_PROJECT, GOOGLE_ACCESS_TOKEN | 4 s, Vertex AI. Start frame. |
| gemini | GEMINI_API_KEY | 4 s. Requires a supported non-preview Veo model ID and availability check. |

Set video.first_last to false if a listed two-frame endpoint cannot accept a tail. With endpoint support, approve a separate batch of transitions between the actual boundary frames of accepted clips. Each transition is billed at the full preset length. The quote includes this cost.

## Interrupted requests

The write-ahead entry stays submitted after a timeout or interrupted run. Stop and reconcile with the provider, including charges. If the result exists, preserve it and request manual reconciliation. Only after confirming no usable output and no running request, use review with the verdict resolve and a short account of the evidence. Then revise and get fresh permission. A leftover .craft-lock directory can be removed only after verifying the original process exited. Never erase qa.json to unlock a run.

## When a job stops

A job that fails its automatic checks is remade up to the retake limit. After that `quote` returns scope `stopped` with, for each stopped job, the number of attempts, what the last one failed with its measurement, and the options: allow one more retake at the stated price, change the keyframe the clip starts from, switch the video route in setup, or simplify the shot in a new project. Read these to the user and let them choose. `python3 -B scripts/craft.py /path/to/film allow ID 1` grants one more attempt for that job only.
