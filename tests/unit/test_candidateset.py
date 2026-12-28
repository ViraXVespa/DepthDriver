"""A candidate workflow kept for future work stays runnable and adoptable (issue #3035)."""
import tempfile
import unittest
from pathlib import Path

from PIL import Image

from tools import candidateset as run


class CandidateSet(unittest.TestCase):
    def test_every_candidate_case_can_run_and_be_adopted(self):
        doc = run.load()
        self.assertTrue(doc["cases"])
        self.assertEqual(run.problems(doc), [])
        files = {p.name for p in (run.HERE / "workflows").glob("*.json")}
        self.assertEqual(files, {Path(c["file"]).name for c in doc["cases"]})

    def test_a_candidate_run_fills_its_workflow_and_judges_the_output(self):
        case = {**run.load()["cases"][0], "input_px": 64, "scale": 1, "check": "mask"}
        good = Image.new("RGB", (64, 64))
        good.paste((255, 255, 255), (16, 16, 48, 48))
        answers = [good, Image.new("RGB", (64, 64))]
        graphs = []

        class Fake:
            def upload(self, path):
                return "dd/in.png"

            def queue(self, graph):
                graphs.append(graph)
                return "1"

            def wait(self, prompt_id, poll):
                return {}

            def save_first(self, item, dest):
                answers.pop(0).save(dest)

            def clear_outputs(self, item):
                pass

        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp)
            picture = out / "p.png"
            Image.new("RGB", (32, 32), (90, 90, 90)).save(picture)
            rows = run.run_case(Fake(), case, picture, out, 3, None)
        self.assertEqual([r["ok"] for r in rows], [True, False])
        loaded = [n["inputs"]["image"] for n in graphs[0].values() if n["class_type"] == "LoadImage"]
        self.assertEqual(loaded, ["dd/in.png"])


if __name__ == "__main__":
    unittest.main()
