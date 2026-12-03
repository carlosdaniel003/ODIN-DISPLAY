import unittest
from odin_display.fixture_cycle import FixtureCycle, EMPTY, PRESENT, UNKNOWN, WAIT_EMPTY, READY, ACTIVE, LOCKED
from odin_display.fixture_model import FixtureModel,LENGTH,presence_config


def frames(c,start,presence,n=5):
    events=[]
    for i in range(n):
        t=start+i*.11
        event=c.observe(round(t*10000),t,presence)
        if event:
            events.append(event)
    return events


class CycleTests(unittest.TestCase):
    def ready(self):
        c=FixtureCycle()
        self.assertEqual(frames(c,0,EMPTY),["removed"])
        return c

    def test_boot_with_board_requires_removal(self):
        c=FixtureCycle()
        self.assertFalse(frames(c,0,PRESENT))
        self.assertEqual(c.state,WAIT_EMPTY)
        self.assertEqual(frames(c,.6,EMPTY),["removed"])
        self.assertEqual(frames(c,1.2,PRESENT),["start"])

    def test_one_cycle_until_removal(self):
        c=self.ready()
        self.assertEqual(frames(c,.6,PRESENT),["start"])
        self.assertTrue(c.can_sample())
        self.assertFalse(c.activity_seen)
        c.note_activity(True)
        self.assertTrue(c.activity_seen)
        c.lock()
        self.assertTrue(c.activity_seen)
        self.assertFalse(c.can_sample())
        self.assertFalse(frames(c,1.2,PRESENT))
        self.assertEqual(c.state,LOCKED)
        self.assertEqual(frames(c,1.8,EMPTY),["removed"])
        self.assertEqual(frames(c,2.4,PRESENT),["start"])
        self.assertFalse(c.activity_seen)

    def test_bluetooth_darkness_never_interrupts(self):
        c=self.ready()
        frames(c,.6,PRESENT)
        c.note_activity(True)
        for start in (1.2,1.8,2.4):
            self.assertFalse(frames(c,start,PRESENT))
            c.note_activity(False)
            self.assertTrue(c.can_sample())
            self.assertTrue(c.activity_seen)

    def test_unknown_and_brief_empty_never_release(self):
        c=self.ready()
        frames(c,.6,PRESENT)
        c.lock()
        frames(c,1.2,UNKNOWN)
        frames(c,1.8,EMPTY,2)
        frames(c,2.02,PRESENT)
        self.assertEqual(c.state,LOCKED)

    def test_missing_camera_cannot_release(self):
        c=self.ready()
        frames(c,.6,PRESENT)
        c.interrupt()
        self.assertEqual(c.state,LOCKED)
        frames(c,1.2,PRESENT)
        self.assertEqual(c.state,LOCKED)
        self.assertEqual(frames(c,1.8,EMPTY),["removed"])

    def test_actual_removal_during_inspection(self):
        c=self.ready()
        frames(c,.6,PRESENT)
        self.assertEqual(frames(c,1.2,EMPTY),["removed"])
        self.assertEqual(c.state,READY)

    def test_sustained_occlusion_locks(self):
        c=self.ready()
        frames(c,.6,PRESENT)
        self.assertEqual(frames(c,1.2,UNKNOWN,8),["presence_lost"])
        self.assertEqual(c.state,LOCKED)
        self.assertFalse(frames(c,2.2,PRESENT))
        self.assertEqual(frames(c,2.8,EMPTY),["removed"])

    def test_duplicate_token_never_confirms_empty(self):
        c=FixtureCycle()
        for i in range(10):
            c.observe(1,i*.11,EMPTY)
        self.assertEqual(c.state,WAIT_EMPTY)

    def test_activity_outside_active_cycle_ignored(self):
        c=self.ready()
        c.note_activity(True)
        self.assertFalse(c.activity_seen)


class FixtureModelTests(unittest.TestCase):
    def config(self):
        v=lambda x:[x]*LENGTH
        return {"version":2,"rois":{"presence":[0,0,.2,.2]},
                "samples":{"empty":{"presence":v(20)},
                           "off":{"presence":v(100)},
                           "on":{"presence":v(105)}}}

    def test_three_states_and_ambiguous_occlusion(self):
        m=FixtureModel(self.config())
        v=lambda x:[x]*LENGTH
        self.assertEqual(m.classify(v(20))[0],EMPTY)
        self.assertEqual(m.classify(v(100))[0],PRESENT)
        self.assertEqual(m.classify(v(105))[0],PRESENT)
        self.assertEqual(m.classify(v(60))[0],UNKNOWN)

    def test_legacy_presence_migrates_without_power(self):
        c=self.config()
        c["version"]=1
        c["rois"]["power"]=[.5,0,.2,.2]
        self.assertEqual(presence_config(c),self.config())
        self.assertEqual(FixtureModel(c).classify([100]*LENGTH)[0],PRESENT)

    def test_presence_region_changes_with_power_rejected(self):
        c=self.config()
        c["samples"]["on"]["presence"]=[210]*LENGTH
        with self.assertRaises(ValueError):
            FixtureModel(c)

    def test_missing_hi_reference_rejected(self):
        c=self.config()
        del c["samples"]["on"]
        with self.assertRaises(ValueError):
            FixtureModel(c)
