import unittest
from odin_display.fixture_cycle import FixtureCycle, EMPTY, PRESENT, UNKNOWN, WAIT_EMPTY, READY, ACTIVE, LOCKED
from odin_display.fixture_model import FixtureModel,LENGTH,GRID,presence_config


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
        self.assertEqual(frames(c,1.2,UNKNOWN,21),["presence_lost"])
        self.assertEqual(c.state,LOCKED)
        self.assertFalse(frames(c,3.5,PRESENT))
        self.assertEqual(frames(c,4.1,EMPTY),["removed"])

    def test_short_uncertainty_pauses_until_stable_presence(self):
        c=self.ready()
        frames(c,.6,PRESENT)
        c.note_activity(True)
        self.assertFalse(frames(c,1.1,UNKNOWN,2))
        self.assertEqual(c.state,ACTIVE)
        self.assertFalse(c.can_sample())
        self.assertFalse(frames(c,1.32,PRESENT,2))
        self.assertFalse(c.can_sample())
        self.assertFalse(frames(c,1.54,PRESENT,2))
        self.assertTrue(c.can_sample())
        self.assertTrue(c.activity_seen)

    def test_recovery_after_longer_uncertainty_rechecks_all(self):
        c=self.ready()
        frames(c,.6,PRESENT)
        c.note_activity(True)
        self.assertFalse(frames(c,1.1,UNKNOWN,9))
        self.assertFalse(c.can_sample())
        self.assertEqual(frames(c,2.09,PRESENT,5),["recheck"])
        self.assertTrue(c.can_sample())
        self.assertFalse(c.activity_seen)
        self.assertEqual(c.state,ACTIVE)

    def test_brief_empty_followed_by_presence_rechecks(self):
        c=self.ready()
        frames(c,.6,PRESENT)
        self.assertFalse(frames(c,1.1,EMPTY,1))
        self.assertEqual(frames(c,1.21,PRESENT,5),["recheck"])
        self.assertEqual(c.state,ACTIVE)

    def test_uncertain_recovery_does_not_reset_timeout_before_stable(self):
        c=self.ready()
        frames(c,.6,PRESENT)
        frames(c,1.1,UNKNOWN,18)
        self.assertEqual(frames(c,3.08,PRESENT,3),["presence_lost"])
        self.assertEqual(c.state,LOCKED)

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
    roi=(.3,.3,.3,.3)

    def config(self):
        c=presence_config(None,self.roi)
        c["samples"]={"empty":[20]*LENGTH,"off":[100]*LENGTH,"on":[105]*LENGTH}
        return c

    def test_three_states_and_ambiguous_occlusion(self):
        m=FixtureModel(self.config())
        v=lambda x:[x]*LENGTH
        self.assertEqual(m.classify(v(20))[0],EMPTY)
        self.assertEqual(m.classify(v(100))[0],PRESENT)
        self.assertEqual(m.classify(v(105))[0],PRESENT)
        self.assertEqual(m.classify(v(60))[0],UNKNOWN)

    def test_original_context_succeeds_when_crop_has_no_physical_details(self):
        c=self.config()
        # The display area itself is identical when empty and OFF.
        for y in range(15,28):
            for x in range(15,28):
                k=(y*GRID+x)*3
                c["samples"]["off"][k:k+3]=[20]*3
                c["samples"]["on"][k:k+3]=[255]*3
        m=FixtureModel(c)
        self.assertGreaterEqual(len(m.cells),16)
        self.assertEqual(m.classify(c["samples"]["off"])[0],PRESENT)
        self.assertEqual(m.classify(c["samples"]["on"])[0],PRESENT)
        self.assertEqual(m.classify(c["samples"]["empty"])[0],EMPTY)

    def test_full_crop_light_changes_do_not_affect_presence(self):
        c=self.config()
        m=FixtureModel(c)
        bright=list(c["samples"]["off"])
        for y in range(15,28):
            for x in range(15,28):
                k=(y*GRID+x)*3
                bright[k:k+3]=[255]*3
        self.assertEqual(m.classify(bright)[0],PRESENT)
        self.assertTrue(all(not (15<=i%GRID<28 and 15<=i//GRID<28) for i in m.cells))

    def test_old_crop_only_requires_one_time_capture(self):
        old={"version":3,"excluded":[list(self.roi)],"samples":{"empty":[20]*3072}}
        c=presence_config(old,self.roi)
        self.assertEqual(c["samples"],{})
        self.assertEqual(c["version"],4)

    def test_geometry_change_requires_new_profile(self):
        c=self.config()
        self.assertEqual(presence_config(c,self.roi),c)
        self.assertEqual(presence_config(c,(.4,.3,.3,.3))["samples"],{})

    def test_unstable_physical_features_reject(self):
        c=self.config()
        c["samples"]["on"]=[210]*LENGTH
        with self.assertRaises(ValueError):
            FixtureModel(c)

    def test_no_physical_contrast_rejects(self):
        c=self.config()
        c["samples"]["off"]=[20]*LENGTH
        c["samples"]["on"]=[20]*LENGTH
        with self.assertRaises(ValueError):
            FixtureModel(c)

    def test_only_display_differs_rejects(self):
        c=self.config()
        c["samples"]["off"]=[20]*LENGTH
        c["samples"]["on"]=[20]*LENGTH
        for y in range(15,28):
            for x in range(15,28):
                k=(y*GRID+x)*3
                c["samples"]["off"][k:k+3]=[100]*3
                c["samples"]["on"][k:k+3]=[105]*3
        with self.assertRaises(ValueError):
            FixtureModel(c)

    def test_missing_hi_reference_rejected(self):
        c=self.config()
        del c["samples"]["on"]
        with self.assertRaises(ValueError):
            FixtureModel(c)
