"""Run with: python3 -m unittest discover -s tests"""
import http.client
import json
import re
import subprocess
import sys
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from PIL import Image, ImageChops

SKILLS = Path(__file__).resolve().parent.parent / "skills"
SHOP = SKILLS / "sweatshop/scripts/sweatshop.py"
OBSERVE = SKILLS / "observe/scripts/observe.py"
COMPARE = SKILLS / "yoink/scripts/compare.py"


def run(script, *args):
    return subprocess.run([sys.executable, str(script), *map(str, args)], capture_output=True, text=True)


class Format(unittest.TestCase):
    def test_frontmatter_and_links(self):
        for folder in SKILLS.iterdir():
            text = (folder / "SKILL.md").read_text(encoding="utf-8")
            head = re.match(r"---\nname: (.+)\ndescription: (.+)\n---\n", text)
            self.assertIsNotNone(head, folder)
            self.assertEqual(head[1], folder.name)
            self.assertLessEqual(len(head[2]), 1024)
            self.assertNotRegex(head[2], r"[<>]|: ")
            for path in re.findall(r"(?:scripts|references)/[\w.]+", text):
                self.assertTrue((folder / path).is_file(), path)


class Sweatshop(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.tmp = Path(temp.name)
        self.root = self.tmp / "shop"

    def shop(self, *args):
        return run(SHOP, "--dir", self.root, *args)

    def get(self, path, host=None):
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=5)
        conn.request("GET", path, headers={"Host": host} if host else {})
        response = conn.getresponse()
        body = response.read()
        conn.close()
        return response.status, body

    def test_bad_input_is_rejected(self):
        for args in (["../evil"], ["a/b"], ["a", "--done", 3], ["a", "--done", 6, "--total", 5],
                     ["a", "--snapshot", "/etc/passwd"], ["a", "--status", "vibing"]):
            self.assertNotEqual(self.shop("report", *args).returncode, 0, args)
        self.assertFalse((self.root / "agents").exists())

    def test_parallel_reports_and_server(self):
        with ThreadPoolExecutor(8) as pool:
            jobs = [pool.submit(self.shop, "report", "同一工位", "--note", str(i)) for i in range(40)]
            self.assertTrue(all(job.result().returncode == 0 for job in jobs))
        image = self.tmp / "shot.png"
        Image.new("RGB", (4, 4), "red").save(image)
        self.shop("report", "b", "--done", 2, "--total", 5, "--snapshot", image)
        server = subprocess.Popen([sys.executable, str(SHOP), "--dir", str(self.root), "serve", "--port", "18765"],
                                  stdout=subprocess.PIPE, text=True)
        self.addCleanup(server.stdout.close)
        self.addCleanup(server.wait)
        self.addCleanup(server.terminate)
        self.port = int(server.stdout.readline().rsplit(":", 1)[1])
        agents = {a["id"]: a for a in json.loads(self.get("/api/agents")[1])["agents"]}
        self.assertEqual({h["note"] for h in agents["同一工位"]["history"]}, {str(i) for i in range(40)})
        shot = agents["b"]["history"][0]["snapshot"]
        self.assertEqual(self.get("/snapshots/" + shot), (200, image.read_bytes()))
        self.assertEqual(self.get("/")[0], 200)
        self.assertEqual(self.get("/snapshots/../agents/b.jsonl")[0], 404)
        self.assertEqual(self.get("/snapshots/..%2Fagents%2Fb.jsonl")[0], 404)
        self.assertEqual(self.get("/api/agents", host="evil.example")[0], 403)

    def test_status_is_kept_when_omitted(self):
        self.shop("report", "a", "--status", "done")
        self.shop("report", "a", "--note", "补一句")
        self.assertIn("[done]", self.shop("status").stdout)

    def hook(self, **event):
        return subprocess.run([sys.executable, str(SHOP), "--dir", str(self.root), "hook"],
                              input=json.dumps(event), capture_output=True, text=True)

    def test_hooks(self):
        config = json.loads(self.shop("hooks-config").stdout)["hooks"]
        command = config["SubagentStart"][0]["hooks"][0]["command"]
        start = {"hook_event_name": "SubagentStart", "agent_id": "ab/../c1", "agent_type": "Explore"}
        result = subprocess.run(command, shell=True, input=json.dumps(start), capture_output=True, text=True)
        context = json.loads(result.stdout)["hookSpecificOutput"]["additionalContext"]
        line = next(row for row in context.splitlines() if " report " in row)
        self.assertEqual(subprocess.run(line, shell=True, capture_output=True).returncode, 0)
        self.assertEqual([p.name for p in (self.root / "agents").iterdir()], ["ab----c1.jsonl"])
        stop = {"hook_event_name": "SubagentStop", "agent_id": "ab/../c1", "last_assistant_message": "找到\n三处"}
        self.assertEqual(self.hook(**stop).stdout, "")
        self.assertRegex(self.shop("status").stdout, r"\[done\].*找到 三处")
        self.hook(hook_event_name="SubagentStart", agent_id="x")
        self.shop("report", "x", "--status", "failed")
        self.hook(hook_event_name="SubagentStop", agent_id="x", last_assistant_message=None)
        self.assertIn("[failed]", self.shop("status").stdout)
        broken = self.hook(nothing=1)
        self.assertEqual((broken.returncode, broken.stdout), (0, ""))

    def test_clear_needs_confirmation(self):
        self.shop("report", "a")
        self.assertNotEqual(self.shop("clear").returncode, 0)
        self.assertIn("a", self.shop("status").stdout)
        self.assertEqual(self.shop("clear", "--yes").returncode, 0)
        self.assertIn("还没有人", self.shop("status").stdout)


class Yoink(unittest.TestCase):
    def test_compare(self):
        with tempfile.TemporaryDirectory() as temp:
            tmp = Path(temp)
            base = Image.new("RGB", (160, 80), "white")
            base.save(tmp / "a.png")
            changed = base.copy()
            changed.paste("black", (140, 70, 160, 80))
            changed.save(tmp / "b.png")
            base.resize((80, 40)).save(tmp / "small.png")
            same = json.loads(run(COMPARE, tmp / "a.png", tmp / "a.png").stdout)
            self.assertEqual(same["mean_difference_percent"], 0)
            self.assertEqual(same["spots"], [])
            diff = json.loads(run(COMPARE, tmp / "a.png", tmp / "b.png", "--out", tmp / "o/d.png").stdout)
            self.assertEqual(diff["spots"][0]["box"], [140, 70, 160, 80])
            self.assertAlmostEqual(diff["changed_pixels_percent"], 1.562, places=2)
            self.assertEqual((diff["differing_pixels"], diff["largest_difference"]), (200, 255))
            self.assertTrue(Path(diff["zoom"]).is_file())
            with Image.open(tmp / "o/d.png") as sheet:
                self.assertEqual(sheet.size, (500, 80))
            noise = Image.effect_noise((160, 80), 90).convert("RGB")
            noise.save(tmp / "n.png")
            moved = ImageChops.offset(noise, 3, -2)
            moved.paste("red", (50, 30, 56, 36))
            moved.save(tmp / "m.png")
            found = json.loads(run(COMPARE, tmp / "n.png", tmp / "m.png").stdout)
            self.assertEqual(found["shift_pixels"], {"right": 3, "down": -2})
            self.assertEqual(found["spots"][0]["box"], [47, 32, 53, 38])
            self.assertIn("warning", json.loads(run(COMPARE, tmp / "a.png", tmp / "small.png").stdout))


class Observe(unittest.TestCase):
    def test_local_video(self):
        with tempfile.TemporaryDirectory() as temp:
            tmp = Path(temp)
            colours = ["red", "lime", "blue"]
            inputs = [x for c in colours for x in ("-f", "lavfi", "-i", f"color={c}:s=320x180:d=2:r=10")]
            subprocess.run(["ffmpeg", "-v", "error", *inputs, "-filter_complex", "concat=n=3", tmp / "v.mp4"], check=True)
            result = run(OBSERVE, tmp / "v.mp4", "--at", "0:01", "3", "--out", tmp / "at")
            info = json.loads(result.stdout)
            self.assertEqual([f["seconds"] for f in info["frames"]], [1, 3])
            for frame, channel in zip(info["frames"], (0, 1)):
                with Image.open(frame["file"]) as image:
                    pixel = image.convert("RGB").getpixel((100, 90))
                self.assertEqual(pixel.index(max(pixel)), channel)
            even = json.loads(run(OBSERVE, tmp / "v.mp4", "--count", 3, "--out", tmp / "even").stdout)
            self.assertEqual([f["seconds"] for f in even["frames"]], [1, 3, 5])
            self.assertTrue(Path(even["contact_sheet"]).is_file())
            cuts = json.loads(run(OBSERVE, tmp / "v.mp4", "--scenes", "--out", tmp / "cuts").stdout)
            self.assertEqual([round(f["seconds"]) for f in cuts["frames"]], [0, 2, 4])
            for bad in ([tmp / "none.mp4"], [tmp / "v.mp4", "--at", "9"], ["ftp://x/y"],
                        [tmp / "v.mp4", "--start", "4", "--end", "2"]):
                self.assertNotEqual(run(OBSERVE, *bad, "--out", tmp / "bad").returncode, 0, bad)


if __name__ == "__main__":
    unittest.main()
