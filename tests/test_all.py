# Copyright (C) 2026 Phạm Đức Phương Nam
# SPDX-License-Identifier: Apache-2.0
"""Runs every check that needs no download. python -m unittest discover -s tests"""
import json, pathlib, subprocess, sys, tempfile, unittest
ROOT = pathlib.Path(__file__).resolve().parents[1]


def run(*args):
    return subprocess.run([sys.executable, "-B", *map(str, args)], cwd=ROOT, capture_output=True, text=True, encoding="utf-8")


class Checks(unittest.TestCase):
    def ok(self, *args):
        r = run(*args); self.assertEqual(r.returncode, 0, r.stdout[-3000:] + r.stderr[-3000:]); return r.stdout

    def test_seeded_changes(self): self.ok("tests/seeded.py")
    def test_random_plants(self): self.assertIn("ERRORS 0", self.ok("tests/random_plants.py", 1000))
    def test_piping_that_can_be_shut_in(self): self.ok("tests/shut_in_plants.py", 4000)
    def test_example_files_match_their_script(self):
        with tempfile.TemporaryDirectory() as d:
            script = pathlib.Path(d, "make_example.py"); script.write_bytes((ROOT / "examples/make_example.py").read_bytes()); self.ok(script)
            for f in ("rev_a.svg", "rev_b.svg", "rev_a.json", "rev_b.json"): self.assertEqual(pathlib.Path(d, f).read_text(encoding="utf-8"), (ROOT / "examples" / f).read_text(encoding="utf-8"), f)

    def test_dexpi_reader(self): self.ok("tests/dexpi_check.py")
    def test_drawings_in_the_report(self): self.ok("tests/picture_check.py")

    def test_cases_with_outside_answers(self):
        for n, total in ((1, 24), (2, 16)): self.assertIn("%d/%d" % (total, total), self.ok("tests/score_cases.py", "tests/data/cases/set_%d.json" % n))

    def test_command_line(self):
        with tempfile.TemporaryDirectory() as d:
            page, data = pathlib.Path(d, "r.html"), pathlib.Path(d, "r.json")
            out = self.ok("-m", "pid_rev", "examples/rev_a.json", "examples/rev_b.json", "-o", page, "--json", data)
            self.assertIn("E-101B", out); self.assertIn("E-101B", page.read_text(encoding="utf-8"))
            for text in (out, page.read_text(encoding="utf-8"), data.read_text(encoding="utf-8")): self.assertIn("An empty list is not a clearance", text)
            self.assertEqual({x["tag"] for x in json.loads(data.read_text(encoding="utf-8"))["relief"]}, {"E-101A", "E-101B"})

    def test_command_line_on_dexpi_and_page_images(self):
        d = ROOT / "examples"
        self.assertIn("E-101A", self.ok("-m", "pid_rev", d / "rev_a.xml", d / "rev_b.xml"))
        with tempfile.TemporaryDirectory() as t:
            page = pathlib.Path(t, "r.html")
            self.ok("-m", "pid_rev", d / "rev_a.json", d / "rev_b.json", "-o", page, "--pages", d / "pages/rev_a", d / "pages/rev_b")
            self.assertIn("data:image/png", page.read_text(encoding="utf-8"))
        r = run("-m", "pid_rev", d / "rev_a.json", d / "rev_b.json", "-o", "x.html", "--pages", d, d)
        self.assertEqual((r.returncode, "Traceback" in r.stderr), (2, False))

    def test_not_a_graph(self):
        with tempfile.TemporaryDirectory() as d:
            f = pathlib.Path(d, "x.json"); f.write_text("{}", encoding="utf-8"); r = run("-m", "pid_rev", f, f)
            self.assertEqual(r.returncode, 2); self.assertNotIn("Traceback", r.stderr)


if __name__ == "__main__": unittest.main()
