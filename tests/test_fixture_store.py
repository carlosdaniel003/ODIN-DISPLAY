import tempfile
import unittest
from pathlib import Path
from odin_display.fixture_model import presence_config,LENGTH
from odin_display.fixture_store import FixtureStore


class FixtureStoreTests(unittest.TestCase):
    def config(self):
        c=presence_config(None,(.3,.3,.3,.3))
        c["samples"]={"empty":[20]*LENGTH,"off":[100]*LENGTH,"on":[105]*LENGTH}
        return c

    def test_partial_capture_survives_reopen_without_activating(self):
        with tempfile.TemporaryDirectory() as root:
            c=self.config()
            del c["samples"]["on"]
            FixtureStore(root,"camera-a").save_draft(c)
            record=FixtureStore(root,"camera-a").load()
            self.assertEqual(record["draft"],c)
            self.assertIsNone(record["active"])

    def test_committed_survives_new_instance_and_different_geometry(self):
        with tempfile.TemporaryDirectory() as root:
            c=self.config()
            FixtureStore(root,"camera-a").commit(c)
            self.assertEqual(FixtureStore(root,"camera-a").load()["active"],c)
            self.assertIsNone(FixtureStore(root,"camera-b").load()["active"])

    def test_invalid_draft_does_not_replace_active(self):
        with tempfile.TemporaryDirectory() as root:
            store=FixtureStore(root,"camera-a")
            c=self.config()
            store.commit(c)
            draft=self.config()
            del draft["samples"]["on"]
            store.save_draft(draft)
            with self.assertRaises(ValueError):
                store.commit(draft)
            self.assertEqual(store.load()["active"],c)
            self.assertEqual(store.load()["draft"],draft)

    def test_focus_invalidation_preserves_backup(self):
        with tempfile.TemporaryDirectory() as root:
            store=FixtureStore(root,"camera-a")
            store.commit(self.config())
            store.invalidate()
            self.assertIsNone(store.load()["active"])
            self.assertIsNone(store.load()["draft"])
            self.assertEqual(len(list((Path(root)/"fixture"/"backups").glob("*.json"))),1)
