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
    masks=[{"id":"MASK_001","roi":[.3,.3,.3,.3]}]

    def config(self):
        c=presence_config(None,self.masks)
        c["samples"]={"empty":[20]*LENGTH,"off":[100]*LENGTH,"on":[105]*LENGTH}
        return c

    def test_three_states_and_ambiguous_occlusion(self):
        m=FixtureModel(self.config())
        v=lambda x:[x]*LENGTH
        self.assertEqual(m.classify(v(20))[0],EMPTY)
        self.assertEqual(m.classify(v(100))[0],PRESENT)
        self.assertEqual(m.classify(v(105))[0],PRESENT)
        self.assertEqual(m.classify(v(60))[0],UNKNOWN)

    def test_luminous_mask_does_not_affect_presence(self):
        c=self.config()
        m=FixtureModel(c)
        bright=list(c["samples"]["off"])
        for y in range(10,19):
            for x in range(10,19):
                k=(y*GRID+x)*3
                bright[k:k+3]=[255,255,255]
        self.assertEqual(m.classify(bright)[0],PRESENT)
        self.assertTrue(all(not (10<=i%GRID<19 and 10<=i//GRID<19) for i in m.cells))

    def test_old_independent_roi_requires_recapture(self):
        old={"version":2,"rois":{"presence":[0,0,.2,.2]},
             "samples":{"empty":{"presence":[20]*768}}}
        c=presence_config(old,self.masks)
        self.assertEqual(c["samples"],{})
        self.assertEqual(c["version"],3)

    def test_mask_geometry_change_requires_recapture(self):
        c=self.config()
        self.assertEqual(presence_config(c,self.masks),c)
        changed=[{"id":"MASK_001","roi":[.4,.3,.3,.3]}]
        self.assertEqual(presence_config(c,changed)["samples"],{})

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

    def test_only_luminous_region_differs_rejects(self):
        c=self.config()
        c["samples"]["off"]=[20]*LENGTH
        c["samples"]["on"]=[20]*LENGTH
        for y in range(10,19):
            for x in range(10,19):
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


    def test_other_check_photos_veto_light_sensitive_cells(self):
        c=self.config()
        blue=list(c["samples"]["off"])
        # Brightness changes away from HI masks in one third of the crop.
        for i in range(GRID*GRID):
            if i%GRID<12:
                blue[3*i:3*i+3]=[200]*3
        before=FixtureModel(c)
        self.assertEqual(before.classify(blue)[0],UNKNOWN)
        model=FixtureModel(c,[blue])
        self.assertGreater(model.phase_excluded,0)
        self.assertEqual(model.phase_reference_count,1)
        self.assertEqual(model.classify(blue)[0],PRESENT)
        self.assertEqual(model.classify(c["samples"]["empty"])[0],EMPTY)
        self.assertEqual(model.classify([60]*LENGTH)[0],UNKNOWN)

    def test_other_check_photo_cannot_create_new_presence_evidence(self):
        c=self.config()
        # Additional CHECK reference visually indistinguishable from empty
        # cannot become a positive presence template.
        with self.assertRaises(ValueError):
            FixtureModel(c,[c["samples"]["empty"]])
