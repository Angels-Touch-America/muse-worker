"""CPU-only tests: post-processing with real ffmpeg, workflow building and output parsing with ComfyUI mocked."""
import json
import os
import subprocess
import sys
import tempfile
import types
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.modules.setdefault("runpod", types.SimpleNamespace(serverless=types.SimpleNamespace(start=lambda *_: None)))
import handler  # noqa: E402
import postprocess  # noqa: E402


def make_clip(path, loop):
    # 3 s, 16 fps, 640x360 test pattern that moves; when loop=True it returns to where it started.
    expr = "x=50+100*sin(2*PI*t/3)" if loop else "x=50+40*t"
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "color=c=gray:s=640x360:r=16:d=3",
                    "-f", "lavfi", "-i", "color=c=white:s=80x80:r=16:d=3",
                    "-filter_complex", f"[0][1]overlay={expr.split('=',1)[1]}:y=140", "-c:v", "libx264",
                    "-pix_fmt", "yuv420p", path], check=True)


class Post(unittest.TestCase):
    def test_loop_and_finish(self):
        d = tempfile.mkdtemp()
        looped, drift = os.path.join(d, "a.mp4"), os.path.join(d, "b.mp4")
        make_clip(looped, True)
        make_clip(drift, False)
        self.assertLess(postprocess.loop_difference(looped), postprocess.loop_difference(drift))
        out = postprocess.finish(looped, os.path.join(d, "c.mp4"), square=540, fps=24)
        info = postprocess.probe(out)
        self.assertEqual((info["width"], info["height"]), (540, 540))
        self.assertAlmostEqual(info["fps"], 24, places=1)
        web = postprocess.finish(looped, os.path.join(d, "c.webm"), square=540, fmt="webm")
        self.assertEqual(postprocess.probe(web)["width"], 540)


class Build(unittest.TestCase):
    def test_flf2v_sets_inputs(self):
        with mock.patch.object(handler, "upload_from_url", side_effect=lambda url, name: name):
            wf = handler.build_flf2v({"prompt": "she smiles", "first_image": "https://x/a.png", "seed": 7,
                                      "width": 720, "height": 720, "length": 97})
        W = handler.WAN
        self.assertTrue(wf[W["start"]]["inputs"]["image"].startswith("first_"))
        self.assertTrue(wf[W["end"]]["inputs"]["image"].startswith("last_"))
        self.assertEqual(wf[W["positive"]]["inputs"]["text"], "she smiles")
        self.assertEqual(wf[W["flf"]]["inputs"]["length"], 97)
        self.assertEqual(wf[W["sampler_a"]]["inputs"]["noise_seed"], 7)
        # every link points at a node that exists
        for nid, n in wf.items():
            for v in n["inputs"].values():
                if isinstance(v, list):
                    self.assertIn(v[0], wf, f"{nid} links to missing node {v[0]}")

    def test_rejects_bad_sizes(self):
        with mock.patch.object(handler, "upload_from_url", side_effect=lambda url, name: name):
            with self.assertRaises(ValueError):
                handler.build_flf2v({"prompt": "p", "first_image": "u", "length": 80})

    def test_output_files(self):
        d = tempfile.mkdtemp()
        os.makedirs(os.path.join(d, "gw"))
        open(os.path.join(d, "gw", "x.mp4"), "w").close()
        with mock.patch.object(handler, "OUTPUT_DIR", d):
            got = handler.output_files({"61": {"images": [{"filename": "x.mp4", "subfolder": "gw", "type": "output"}],
                                               "animated": [True]}})
        self.assertEqual(got, [os.path.join(d, "gw", "x.mp4")])

    def test_error_is_returned_not_raised(self):
        with mock.patch.object(handler, "wait_for_comfy", side_effect=RuntimeError("ComfyUI did not start")):
            out = handler.handler({"input": {}})
        self.assertIn("ComfyUI did not start", out["error"])


if __name__ == "__main__":
    unittest.main()
