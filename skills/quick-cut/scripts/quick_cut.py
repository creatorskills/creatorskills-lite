#!/usr/bin/env python3
"""Tighten the pauses in a talking video and caption it. Everything runs on this machine."""
import argparse
import json
import math
import re
import shutil
import subprocess
import sys
import wave
from array import array
from pathlib import Path


def die(message):
    sys.exit(f"quick-cut: {message}")


def run(cmd):
    p = subprocess.run([str(c) for c in cmd], capture_output=True, text=True)
    if p.returncode:
        die(f"{cmd[0]} failed: {p.stderr.strip()[-600:]}")
    return p.stdout


def probe(video):
    info = json.loads(run(["ffprobe", "-v", "error", "-show_streams", "-show_format", "-of", "json", video]))
    v = next((s for s in info["streams"] if s["codec_type"] == "video"), None)
    if v is None or not any(s["codec_type"] == "audio" for s in info["streams"]):
        die("the input needs both a picture and a sound track")
    top, bottom = map(int, v["avg_frame_rate"].split("/"))
    if not top or not bottom:
        die("cannot read the frame rate")
    w, h = v["width"], v["height"]
    turned = any(abs(int(float(d.get("rotation", 0)))) % 180 == 90 for d in v.get("side_data_list", []))
    return dict(fps=top / bottom, rate=v["avg_frame_rate"], seconds=float(info["format"]["duration"]),
                width=h if turned else w, height=w if turned else h)


def samples(wav):
    with wave.open(str(wav)) as f:
        data = array("h", f.readframes(f.getnframes()))
    if sys.byteorder == "big":
        data.byteswap()
    return data


def levels(data, rate=16000, step=0.01):
    """Loudness of each 10 ms slice in dBFS."""
    n = round(rate * step)
    out = []
    for i in range(0, len(data) - n + 1, n):
        rms = math.sqrt(sum(x * x for x in data[i:i + n]) / n) / 32768
        out.append(20 * math.log10(max(rms, 1e-6)))
    return out


def quiet_line(db):
    """A level between the room and the voice, so a noisy room still has pauses."""
    ordered = sorted(db)
    room, voice = ordered[len(ordered) // 10], ordered[len(ordered) * 9 // 10]
    return room + (voice - room) * 0.35


def transcribe(data, model, language):
    try:
        import numpy as np
        from faster_whisper import WhisperModel
    except ImportError:
        die("install the speech model runner first: pip install faster-whisper")
    # Hand over decoded sound, not a path: the model's own file reader breaks with recent PyAV releases.
    sound = np.array(data, dtype=np.float32) / 32768
    parts, _ = WhisperModel(model, device="auto", compute_type="int8").transcribe(
        sound, language=language, word_timestamps=True)
    return [dict(text=w.word.strip(), start=round(w.start, 3), end=round(w.end, 3))
            for part in parts for w in part.words if w.word.strip()]


def quiet_runs(db, line, step=0.01, blip=0.04):
    """Stretches below the line. A click shorter than the blip does not split one."""
    runs, start, loud = [], None, 0
    for i, level in enumerate(db + [0.0] * (round(blip / step) + 1)):
        if level <= line:
            start, loud = (i if start is None else start), 0
        elif start is not None:
            loud += 1
            if loud * step > blip:
                runs.append((start * step, (i + 1 - loud) * step))
                start, loud = None, 0
    return runs


def find_pauses(words, db, seconds, longest, keep):
    """Pauses to shorten. The sound level finds them; a word heard inside one protects itself."""
    pauses = []
    for a, b in quiet_runs(db, quiet_line(db)):
        inside = [w for w in words if a < w["start"] and w["end"] < b]
        marks = [a] + [t for w in inside for t in (w["start"], w["end"])] + [b]
        for a1, b1 in zip(marks[::2], marks[1::2]):
            opening, closing = a1 <= 0.02, b1 >= seconds - 0.05
            left = 0 if opening else (max(keep, 0.4) if closing else keep / 2)
            right = 0.12 if opening else (0 if closing else keep / 2)
            if b1 - a1 > longest and b1 - a1 - left - right >= 0.1:
                pauses.append(dict(start=round(a1 + left, 3), end=round(b1 - right, 3), cut=True))
    return pauses


def kept(pauses, frames, fps):
    """Frame ranges that stay. Whole frames keep the sound and picture together."""
    out, at = [], 0
    for p in sorted((p for p in pauses if p.get("cut", True)), key=lambda p: p["start"]):
        a, b = max(at, math.ceil(p["start"] * fps)), min(frames, math.floor(p["end"] * fps))
        if b <= a:
            continue
        if a > at:
            out.append((at, a))
        at = b
    if at < frames:
        out.append((at, frames))
    if not out:
        die("every frame would be cut")
    return out


def moved(t, ranges, fps):
    """Where a moment of the source lands in the shorter video."""
    done = 0
    for a, b in ranges:
        if t * fps < a:
            return done / fps
        if t * fps <= b:
            return (done + t * fps - a) / fps
        done += b - a
    return done / fps


def captions(words, ranges, fps, limit):
    rows, row = [], []
    for w in words:
        text = " ".join(x["text"] for x in row + [w])
        if row and (len(text) > limit * 2 or w["start"] - row[-1]["end"] > 0.9 or
                    (re.search(r"[.!?]$", row[-1]["text"]) and len(text) > limit * 0.8)):
            rows.append(row)
            row = []
        row.append(w)
    if row:
        rows.append(row)
    out = []
    for r in rows:
        a, b = moved(r[0]["start"], ranges, fps), moved(r[-1]["end"], ranges, fps)
        out.append([a, max(b, a + 0.5), wrap(" ".join(w["text"] for w in r), limit)])
    for now, later in zip(out, out[1:]):
        # Hold through short gaps so the words do not blink; never overlap the next line.
        now[1] = later[0] if later[0] - now[1] < 0.6 else min(now[1] + 0.3, later[0])
    return out


def wrap(text, limit):
    if len(text) <= limit:
        return text
    spaces = [i for i, c in enumerate(text) if c == " "]
    if not spaces:
        return text
    i = min(spaces, key=lambda i: abs(i - len(text) / 2))
    return text[:i] + "\n" + text[i + 1:]


def clock(t):
    ms = round(t * 1000)
    return f"{ms // 3600000:02d}:{ms // 60000 % 60:02d}:{ms // 1000 % 60:02d},{ms % 1000:03d}"


def srt(rows):
    return "".join(f"{i}\n{clock(a)} --> {clock(b)}\n{text}\n\n" for i, (a, b, text) in enumerate(rows, 1))


def render(video, info, ranges, out, burn, font):
    fps, graph, names = info["fps"], [f"[0:v]fps={info['rate']},split={len(ranges)}" +
                                      "".join(f"[s{i}]" for i in range(len(ranges)))], ""
    graph.append(f"[0:a]aresample=48000,asplit={len(ranges)}" + "".join(f"[t{i}]" for i in range(len(ranges))))
    for i, (a, b) in enumerate(ranges):
        length = (b - a) / fps
        graph.append(f"[s{i}]trim=start_frame={a}:end_frame={b},setpts=PTS-STARTPTS[v{i}]")
        graph.append(f"[t{i}]atrim={a / fps:.6f}:{b / fps:.6f},asetpts=PTS-STARTPTS,"
                     f"afade=t=in:d=0.008,afade=t=out:st={max(0, length - 0.008):.6f}:d=0.008[a{i}]")
        names += f"[v{i}][a{i}]"
    look = ""
    if burn:
        tall = info["height"] > info["width"]
        look = (f",subtitles=captions.srt:force_style='FontName={font},FontSize={11 if tall else 17},Bold=1,"
                f"PrimaryColour=&H00FFFFFF,OutlineColour=&H00101010,BorderStyle=1,Outline=1.6,Shadow=0,"
                f"Alignment=2,MarginV={70 if tall else 22}'")
    graph.append(f"{names}concat=n={len(ranges)}:v=1:a=1[v][a];[v]format=yuv420p{look}[picture];"
                 f"[a]loudnorm=I=-14:TP=-1.5:LRA=11,aresample=48000[sound]")
    (out / "graph.txt").write_text(";\n".join(graph))
    p = subprocess.run(["ffmpeg", "-v", "error", "-y", "-nostdin", "-i", str(video.resolve()),
                        "-filter_complex_script", "graph.txt", "-map", "[picture]", "-map", "[sound]",
                        "-c:v", "libx264", "-crf", "18", "-preset", "medium", "-c:a", "aac", "-b:a", "192k",
                        "-movflags", "+faststart", "cut.mp4"], cwd=out, capture_output=True, text=True)
    (out / "graph.txt").unlink()
    if p.returncode:
        die(f"ffmpeg failed: {p.stderr.strip()[-800:]}")


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("video", type=Path)
    ap.add_argument("--out", type=Path, required=True, help="a new folder")
    ap.add_argument("--plan", action="store_true", help="stop before rendering, to review plan.json")
    ap.add_argument("--from-plan", type=Path, help="render an edited plan.json")
    ap.add_argument("--model", default="base.en", help="faster-whisper model name or local folder")
    ap.add_argument("--language", default="en", help="two-letter code, or auto")
    ap.add_argument("--longest", type=float, default=0.6, help="shorten pauses longer than this many seconds")
    ap.add_argument("--keep", type=float, default=0.3, help="seconds of each pause to leave")
    ap.add_argument("--no-burn", action="store_true", help="write captions.srt without drawing it on the picture")
    ap.add_argument("--font", default="Arial")
    a = ap.parse_args()
    for tool in ("ffmpeg", "ffprobe"):
        if not shutil.which(tool):
            die(f"{tool} is not installed")
    if not a.video.is_file():
        die(f"no such file: {a.video}")
    if not 0 <= a.keep < a.longest:
        die("--keep must be smaller than --longest")
    if a.out.exists() and any(a.out.iterdir()):
        die(f"{a.out} is not empty; choose a new folder")
    a.out.mkdir(parents=True, exist_ok=True)
    info = probe(a.video)
    if a.from_plan:
        plan = json.loads(a.from_plan.read_text())
        if abs(plan["seconds"] - info["seconds"]) > 0.05:
            die("this plan belongs to a different video")
    else:
        wav = a.out / "sound.wav"
        run(["ffmpeg", "-v", "error", "-y", "-nostdin", "-i", a.video, "-vn", "-ac", 1, "-ar", 16000, wav])
        data = samples(wav)
        words = transcribe(data, a.model, None if a.language == "auto" else a.language)
        if not words:
            die("no speech found")
        plan = dict(seconds=round(info["seconds"], 3), words=words,
                    pauses=find_pauses(words, levels(data), info["seconds"], a.longest, a.keep))
        wav.unlink()
    (a.out / "plan.json").write_text(json.dumps(plan, indent=1, ensure_ascii=False))
    frames = math.floor(info["seconds"] * info["fps"] + 1e-6)
    ranges = kept(plan["pauses"], frames, info["fps"])
    after = sum(b - s for s, b in ranges) / info["fps"]
    report = dict(before=round(info["seconds"], 2), after=round(after, 2),
                  removed=round(info["seconds"] - after, 2), cuts=len(ranges) - 1 + (ranges[0][0] > 0) + (ranges[-1][1] < frames))
    if not a.plan:
        limit = 22 if info["height"] > info["width"] else 38
        (a.out / "captions.srt").write_text(srt(captions(plan["words"], ranges, info["fps"], limit)), encoding="utf-8")
        render(a.video, info, ranges, a.out, not a.no_burn, a.font)
        report["measured"] = round(probe(a.out / "cut.mp4")["seconds"], 2)
        if abs(report["measured"] - after) > 0.12:
            die(f"length check failed: expected {after:.2f}s, got {report['measured']}s")
    print(json.dumps(report))


if __name__ == "__main__":
    main()
