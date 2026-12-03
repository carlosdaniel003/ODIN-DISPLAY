import unittest
from copy import deepcopy

from odin_display.checks import new_plan, ON, OFF
from odin_display.mask_edit import add_mask, toggle_state, move_mask, delete_mask, translated_rect


def fixture():
    p = new_plan()
    p["checks"] = [{"name":n,"states":{},"reference":{},"stable_ms":300} for n in ("HI","FM")]
    a = add_mask(p,[.1,.1,.1,.1])
    b = add_mask(p,[.4,.1,.1,.1])
    for i,c in enumerate(p["checks"]):
        c["states"] = {a:ON if i==0 else OFF,b:OFF if i==0 else ON}
        c["reference"] = {a:[200,250] if i==0 else [0,10],b:[0,10] if i==0 else [200,250]}
    p["board_off"] = {a:[0,10],b:[0,10]}
    p["masks"][0]["manual"] = {ON:[200,250]}
    return p,a,b


class MaskEditTests(unittest.TestCase):
    def test_toggle_is_local(self):
        p,a,b = fixture()
        old = deepcopy(p)
        self.assertEqual(toggle_state(p,0,a),OFF)
        self.assertEqual(p["checks"][1],old["checks"][1])
        self.assertEqual(p["masks"],old["masks"])
        self.assertNotIn(a,p["checks"][0]["reference"])
        self.assertEqual(toggle_state(p,0,a),ON)

    def test_new_mask_shared_but_unlabeled(self):
        p,a,b = fixture()
        c = add_mask(p,[.7,.1,.1,.1])
        self.assertEqual(c,"MASK_003")
        self.assertTrue(all(c not in check["states"] for check in p["checks"]))
        self.assertEqual(toggle_state(p,1,c),ON)
        self.assertNotIn(c,p["checks"][0]["states"])

    def test_move_preserves_other_evidence_and_all_expectations(self):
        p,a,b = fixture()
        old = deepcopy(p)
        self.assertTrue(move_mask(p,a,[.1,.4,.1,.1]))
        self.assertEqual(p["masks"][0]["roi"],[.1,.4,.1,.1])
        self.assertEqual(p["masks"][0]["manual"],{})
        self.assertNotIn(a,p["board_off"])
        for c,prior in zip(p["checks"],old["checks"]):
            self.assertEqual(c["states"],prior["states"])
            self.assertNotIn(a,c["reference"])
            self.assertEqual(c["reference"][b],prior["reference"][b])
        self.assertEqual(p["board_off"][b],old["board_off"][b])

    def test_invalid_move_is_atomic_and_noop_keeps_calibration(self):
        p,a,b = fixture()
        old = deepcopy(p)
        with self.assertRaises(ValueError):
            move_mask(p,a,[.4,.1,.1,.1])
        self.assertEqual(p,old)
        self.assertFalse(move_mask(p,a,p["masks"][0]["roi"]))
        self.assertEqual(p,old)

    def test_delete_and_replace_has_new_id_and_no_old_state(self):
        p,a,b = fixture()
        self.assertTrue(delete_mask(p,a))
        c = add_mask(p,[.1,.1,.1,.1])
        self.assertNotEqual(a,c)
        self.assertNotIn(a,p["board_off"])
        for check in p["checks"]:
            self.assertNotIn(a,check["states"])
            self.assertNotIn(a,check["reference"])
            self.assertNotIn(c,check["states"])
            self.assertIn(b,check["states"])

    def test_no_masks_without_check_and_clamp(self):
        with self.assertRaises(ValueError):
            add_mask(new_plan(),[.1,.1,.1,.1])
        self.assertEqual(translated_rect([.1,.1,.2,.3],10,-10),[.8,0.,.2,.3])
