"""Temporary fixtures for the review utility. No simulated run is saved."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from review import check_evidence, check_manifest, inspect_project


class ReviewTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.entries = [
            {"id": f"practice-{n}", "base_sha": "a" * 40, "prompt": "Example"}
            for n in range(4)
        ]

    def test_unique_issues(self):
        notes = []
        self.assertEqual(len(check_manifest(self.entries, "example", notes)), 4)
        self.assertFalse(notes)

    def test_hidden_key_in_nested_metadata(self):
        notes = []
        self.entries[2]["meta"] = [{"FAIL_TO_PASS": []}]
        check_manifest(self.entries, "example", notes)
        self.assertIn("grading keys", notes[0])

    def test_repeated_id(self):
        notes = []
        self.entries[1] = self.entries[0]
        check_manifest(self.entries, "example", notes)
        self.assertIn("repeats an ID", notes[0])

    def test_unsafe_id_and_short_sha(self):
        notes = []
        self.entries[0].update(id="../outside", base_sha="a123", prompt="  ")
        check_manifest(self.entries, "example", notes)
        self.assertEqual(len(notes), 3)

    def test_distinguish_empty_patch_from_missing_patch(self):
        notes = []
        check_evidence(self.root, notes)
        self.assertTrue(any("candidate.patch" in note for note in notes))
        (self.root / "candidate.patch").touch()
        notes.clear()
        check_evidence(self.root, notes)
        self.assertFalse(any("candidate.patch" in note for note in notes))
        self.assertEqual(len(notes), 3)

    def test_cross_track_overlap_and_unmatched_model(self):
        folder = self.root / "manifests"
        folder.mkdir()
        for name in ("assigned_instances", "live_repo_manifest"):
            (folder / (name + ".json")).write_text(json.dumps(self.entries))
        (self.root / "results/intervention/C").mkdir(parents=True)
        (self.root / "results/baseline/A").mkdir(parents=True)
        notes = inspect_project(self.root)
        self.assertTrue(any("overlap" in line for line in notes))
        self.assertTrue(any("matching baseline" in line for line in notes))
        self.assertTrue(any("eight unique" in line for line in notes))

    def test_malformed_input_is_reported(self):
        folder = self.root / "manifests"
        folder.mkdir()
        (folder / "assigned_instances.json").write_text("{")
        self.assertTrue(any("JSONDecodeError" in n for n in inspect_project(self.root)))


if __name__ == "__main__":
    unittest.main()
