import unittest

from odin_display.camera_policy import Device, Kind, candidates, choose, classify


class CameraPolicyTests(unittest.TestCase):
    def setUp(self):
        self.internal = Device("usb#vid_1111", "Integrated Camera")
        self.usb = Device("usb#vid_2222", "USB Camera")
        self.external = Device("usb#vid_3333", "Logitech C920")
        self.virtual = Device("virtual", "OBS Virtual Camera")

    def test_desktop_only_usb(self):
        self.assertEqual(choose([self.usb], desktop_hint=True), self.usb)

    def test_notebook_prefers_usb_not_order(self):
        for devices in ([self.internal, self.usb], [self.usb, self.internal]):
            self.assertEqual(choose(devices), self.usb)

    def test_notebook_no_usb(self):
        self.assertIsNone(choose([self.internal, self.virtual]))
        self.assertEqual(candidates([self.internal, self.virtual]), [])

    def test_integrated_usb_identity_not_external(self):
        self.assertEqual(classify(self.internal), Kind.INTERNAL)
        self.assertIsNone(choose([self.internal], desktop_hint=True))

    def test_front_position(self):
        front = Device("usb#vid_1", "USB Camera", "front")
        self.assertEqual(classify(front), Kind.INTERNAL)
        self.assertIsNone(choose([front], preferred_id=front.id))

    def test_known_external(self):
        self.assertEqual(choose([self.internal, self.external]), self.external)

    def test_unknown_usb_on_portable_requires_confirmation(self):
        self.assertIsNone(choose([self.usb]))
        self.assertEqual(choose([self.usb], self.usb.id), self.usb)

    def test_external_model_beats_generic_usb(self):
        self.assertEqual(choose([self.usb, self.external]), self.external)

    def test_two_external_models_require_confirmation(self):
        second = Device("usb#vid_4444", "Lumus Camera")
        self.assertIsNone(choose([second, self.external]))
        self.assertEqual(choose([second, self.external], self.external.id), self.external)

    def test_two_generic_usb_devices_require_confirmation(self):
        second = Device("usb#vid_4444", "USB Camera")
        self.assertIsNone(choose([second, self.usb], desktop_hint=True))

    def test_saved_device_removed_never_uses_internal(self):
        self.assertIsNone(choose([self.internal], self.usb.id))

    def test_virtual_never_eligible_even_if_saved(self):
        self.assertIsNone(choose([self.virtual], self.virtual.id))

    def test_unknown_name_requires_confirmation(self):
        self.assertIsNone(choose([Device("abc", "Video device")], desktop_hint=True))


if __name__ == "__main__":
    unittest.main()
