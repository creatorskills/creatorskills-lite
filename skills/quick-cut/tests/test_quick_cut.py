import json
import math
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import quick_cut as q  # noqa: E402


def level(spans, seconds, talk=-20.0, room=-60.0):
    return [talk if any(a <= i / 100 < b for a, b in spans) else room for i in range(round(seconds * 100))]


class Pauses(unittest.TestCase):
    def test_long_pause_is_shortened_and_short_one_kept(self):
        spans = [(0.5, 2.0), (2.4, 4.0), (6.0, 8.0)]
        words = [dict(text="w", start=a, end=b) for a, b in spans]
        p = q.find_pauses(words, level(spans, 8.0), 8.0, 0.6, 0.3)
        self.assertEqual([(x["start"], x["end"]) for x in p], [(4.15, 5.85)])

    def test_word_stretched_over_silence_does_not_hide_the_pause(self):
        spans = [(0.1, 2.0), (4.0, 6.0)]
        words = [dict(text="late", start=1.5, end=3.6), dict(text="next", start=4.0, end=6.0)]
        p = q.find_pauses(words, level(spans, 6.0), 6.0, 0.6, 0.3)
        self.assertEqual([(x["start"], x["end"]) for x in p], [(2.15, 3.85)])

    def test_soft_word_inside_a_quiet_run_is_protected(self):
        spans = [(0.1, 2.0), (6.0, 8.0)]
        words = [dict(text="a", start=0.1, end=2.0), dict(text="soft", start=3.5, end=4.0), dict(text="b", start=6.0, end=8.0)]
        p = q.find_pauses(words, level(spans, 8.0), 8.0, 0.6, 0.3)
        self.assertTrue(all(x["end"] <= 3.5 or x["start"] >= 4.0 for x in p))
        self.assertEqual(len(p), 2)

    def test_room_noise_moves_the_line(self):
        db = level([(0, 2), (4, 6)], 6.0, talk=-18, room=-38)
        self.assertTrue(-38 < q.quiet_line(db) < -18)


class Timeline(unittest.TestCase):
    def test_words_move_with_the_cut(self):
        ranges = q.kept([dict(start=1.0, end=2.0, cut=True)], 100, 25)
        self.assertEqual(ranges, [(0, 25), (50, 100)])
        self.assertAlmostEqual(q.moved(0.5, ranges, 25), 0.5)
        self.assertAlmostEqual(q.moved(1.5, ranges, 25), 1.0)
        self.assertAlmostEqual(q.moved(3.0, ranges, 25), 2.0)

    def test_disabled_pause_stays(self):
        self.assertEqual(q.kept([dict(start=1, end=2, cut=False)], 100, 25), [(0, 100)])

    def test_captions_do_not_overlap(self):
        words = [dict(text=f"word{i}", start=i * .4, end=i * .4 + .35) for i in range(60)]
        rows = q.captions(words, [(0, 750)], 25, 22)
        self.assertTrue(all(a[1] <= b[0] + 1e-9 for a, b in zip(rows, rows[1:])))
        self.assertTrue(all(len(line) <= 24 for r in rows for line in r[2].split("\n")))
        self.assertEqual(" ".join(r[2] for r in rows).split(), [w["text"] for w in words])

    def test_clock(self):
        self.assertEqual(q.clock(3661.0426), "01:01:01,043")


@unittest.skipUnless(shutil.which("ffmpeg"), "ffmpeg is not installed")
class Render(unittest.TestCase):
    def test_plan_to_video(self):
        with tempfile.TemporaryDirectory() as d:
            d = Path(d)
            subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "testsrc2=s=320x180:r=30000/1001:d=6",
                            "-f", "lavfi", "-i", "sine=f=300:d=6", "-c:v", "libx264", "-preset", "ultrafast",
                            "-c:a", "aac", str(d / "in.mp4")], check=True)
            seconds = q.probe(d / "in.mp4")["seconds"]
            (d / "plan.json").write_text(json.dumps(dict(
                seconds=seconds, words=[dict(text="Hello", start=.5, end=1.0), dict(text="there.", start=4.5, end=5.0)],
                pauses=[dict(start=1.2, end=4.2, cut=True)])))
            p = subprocess.run([sys.executable, str(ROOT / "scripts/quick_cut.py"), str(d / "in.mp4"),
                                "--from-plan", str(d / "plan.json"), "--out", str(d / "out")], capture_output=True, text=True)
            self.assertEqual(p.returncode, 0, p.stderr)
            r = json.loads(p.stdout)
            self.assertTrue(math.isclose(r["removed"], 3.0, abs_tol=.1), r)
            self.assertIn("there.", (d / "out/captions.srt").read_text())


if __name__ == "__main__":
    unittest.main()
