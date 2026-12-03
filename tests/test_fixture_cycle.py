import unittest
from odin_display.fixture_cycle import *
from odin_display.fixture_model import FixtureModel,LENGTH


def frames(c,start,presence,power,n=5):
    events=[]
    for i in range(n):
        t=start+i*.11
        event=c.observe(round(t*10000),t,presence,power)
        if event:
            events.append(event)
    return events


class CycleTests(unittest.TestCase):
    def ready(self):
        c=FixtureCycle()
        self.assertEqual(frames(c,0,EMPTY,UNKNOWN),["removed"])
        return c

    def test_boot_with_board_requires_removal(self):
        c=FixtureCycle()
        self.assertFalse(frames(c,0,PRESENT,ON))
        self.assertEqual(c.state,WAIT_EMPTY)
        self.assertEqual(frames(c,.6,EMPTY,UNKNOWN),["removed"])
        self.assertEqual(frames(c,1.2,PRESENT,OFF),["start"])

    def test_one_cycle_until_removal(self):
        c=self.ready()
        self.assertEqual(frames(c,.6,PRESENT,OFF),["start"])
        self.assertTrue(c.can_sample(True))
        self.assertFalse(c.can_sample(False))
        frames(c,1.2,PRESENT,ON)
        self.assertTrue(c.can_sample(False))
        c.lock()
        self.assertFalse(frames(c,1.8,PRESENT,OFF))
        self.assertFalse(frames(c,2.4,PRESENT,ON))
        self.assertEqual(c.state,LOCKED)
        self.assertEqual(frames(c,3,EMPTY,UNKNOWN),["removed"])
        self.assertEqual(frames(c,3.6,PRESENT,OFF),["start"])

    def test_unknown_and_brief_empty_never_release(self):
        c=self.ready()
        frames(c,.6,PRESENT,OFF)
        c.lock()
        frames(c,1.2,UNKNOWN,UNKNOWN)
        frames(c,1.8,EMPTY,UNKNOWN,2)
        frames(c,2.02,PRESENT,OFF)
        self.assertEqual(c.state,LOCKED)

    def test_power_loss_locks_active_cycle(self):
        c=self.ready()
        frames(c,.6,PRESENT,OFF)
        frames(c,1.2,PRESENT,ON)
        self.assertTrue(c.can_sample(False))
        self.assertEqual(frames(c,1.8,PRESENT,OFF),["power_loss"])
        self.assertEqual(c.state,LOCKED)

    def test_missing_camera_cannot_release(self):
        c=self.ready()
        frames(c,.6,PRESENT,OFF)
        c.interrupt()
        self.assertEqual(c.state,LOCKED)
        frames(c,1.2,PRESENT,ON)
        self.assertEqual(c.state,LOCKED)
        self.assertEqual(frames(c,1.8,EMPTY,UNKNOWN),["removed"])

    def test_actual_removal_during_inspection(self):
        c=self.ready()
        frames(c,.6,PRESENT,OFF)
        self.assertEqual(frames(c,1.2,EMPTY,UNKNOWN),["removed"])
        self.assertEqual(c.state,READY)

    def test_already_energized_requires_off_before_arm(self):
        c=self.ready()
        frames(c,.6,PRESENT,ON)
        self.assertFalse(c.can_sample(True))
        self.assertFalse(c.powered)
        frames(c,1.2,PRESENT,OFF)
        self.assertTrue(c.can_sample(True))

    def test_sustained_occlusion_locks_instead_of_resuming_on_new_board(self):
        c=self.ready()
        frames(c,.6,PRESENT,OFF)
        self.assertEqual(frames(c,1.2,UNKNOWN,UNKNOWN,8),["presence_lost"])
        self.assertEqual(c.state,LOCKED)
        self.assertFalse(frames(c,2.2,PRESENT,ON))
        self.assertEqual(c.state,LOCKED)
        self.assertEqual(frames(c,2.8,EMPTY,UNKNOWN),["removed"])

    def test_power_uncertainty_after_power_on_locks(self):
        c=self.ready()
        frames(c,.6,PRESENT,OFF)
        frames(c,1.2,PRESENT,ON)
        self.assertTrue(c.can_sample(False))
        self.assertEqual(frames(c,1.8,PRESENT,UNKNOWN,8),["power_uncertain"])
        self.assertEqual(c.state,LOCKED)

    def test_duplicate_token_never_confirms_empty(self):
        c=FixtureCycle()
        for i in range(10):
            c.observe(1,i*.11,EMPTY,UNKNOWN)
        self.assertEqual(c.state,WAIT_EMPTY)


class FixtureModelTests(unittest.TestCase):
    def config(self):
        v=lambda x:[x]*LENGTH
        return {"version":1,"rois":{"presence":[0,0,.2,.2],"power":[.5,0,.2,.2]},
                "samples":{"empty":{"presence":v(20),"power":v(10)},
                           "off":{"presence":v(100),"power":v(10)},
                           "on":{"presence":v(105),"power":v(200)}}}

    def test_three_states_and_ambiguous_occlusion(self):
        m=FixtureModel(self.config())
        v=lambda x:[x]*LENGTH
        self.assertEqual(m.classify(v(20),v(10))[:2],(EMPTY,UNKNOWN))
        self.assertEqual(m.classify(v(100),v(10))[:2],(PRESENT,OFF))
        self.assertEqual(m.classify(v(105),v(200))[:2],(PRESENT,ON))
        self.assertEqual(m.classify(v(60),v(10))[:2],(UNKNOWN,UNKNOWN))

    def test_no_power_contrast_rejects_calibration(self):
        c=self.config()
        c["samples"]["on"]["power"]=c["samples"]["off"]["power"]
        with self.assertRaises(ValueError):
            FixtureModel(c)

    def test_presence_region_changes_with_power_rejected(self):
        c=self.config()
        c["samples"]["on"]["presence"]=[210]*LENGTH
        with self.assertRaises(ValueError):
            FixtureModel(c)
