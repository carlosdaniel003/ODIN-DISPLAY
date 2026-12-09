import os
import unittest
from concurrent.futures import Future
from unittest.mock import Mock

os.environ.setdefault("QT_QPA_PLATFORM","offscreen")
from PyQt6.QtGui import QImage
from PyQt6.QtWidgets import QApplication

from odin_display.defect_detail import Detail
from odin_display.defect_detail_controller import DefectDetailController


class DefectDetailControllerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app=QApplication.instance() or QApplication([])

    def setUp(self):
        self.executor=Mock()
        self.future=Future()
        self.executor.submit.return_value=self.future
        self.controller=DefectDetailController(executor=self.executor)
        self.addCleanup(self.controller.close)
        self.results=[]
        self.controller.ready.connect(self.results.append)
        self.image=QImage(100,50,QImage.Format.Format_RGB888)

    def test_success_once(self):
        self.controller.request(self.image)
        self.future.set_result(Detail("resultado"))
        self.controller.poll()
        self.assertEqual(self.results[-1].message,"resultado")
        self.executor.submit.assert_called_once()
        self.assertFalse(self.controller.timer.isActive())

    def test_old_result_discarded_after_release_and_new_ng(self):
        self.controller.request(self.image)
        self.controller.request(None)
        self.controller.request(self.image)
        self.future.set_result(Detail("resultado antigo"))
        self.controller.poll()
        self.assertNotEqual(self.results[-1].message,"resultado antigo")
        self.executor.submit.assert_called_once()

    def test_exception_only_affects_detail(self):
        self.controller.request(self.image)
        self.future.set_exception(RuntimeError("broken"))
        self.controller.poll()
        self.assertIn("falha",self.results[-1].message)
