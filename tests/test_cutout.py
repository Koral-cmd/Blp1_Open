import os
import runpy
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM","offscreen")
from PIL import Image
from PySide6.QtWidgets import QApplication, QFileDialog
from PySide6.QtCore import QEventLoop, QTimer

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"gui"))
import cutout


class TestCutout(unittest.TestCase):
    def test_existing_alpha(self):
        im = Image.new("RGBA",(3,1),"red")
        im.putalpha(Image.frombytes("L",(3,1),bytes([0,128,255])))
        with patch.object(cutout,"foreground",return_value=Image.new("L", im.size,128)):
            self.assertEqual(cutout.cutout(im).tobytes(),bytes([0,64,128]))

    def test_offline_cutout_export_and_undo(self):
        app = QApplication.instance() or QApplication([])
        gui = runpy.run_path(str(ROOT/"gui"/"blp_laboratory.pyw"))
        window = gui["Window"]()
        window.show()
        window.tabs.setCurrentIndex(1)
        app.processEvents()
        with tempfile.TemporaryDirectory() as tmp:
            src = Path(tmp)/"source.png"
            dst = Path(tmp)/"result.png"
            with Image.open(ROOT/"assets"/"BLP-Laboratory.ico") as im:
                im.convert("RGB").save(src)
            original = src.read_bytes()
            window.add(src)
            window.slider.setValue(80)
            before = window.im.tobytes()
            loop = QEventLoop()
            window.ai.click()
            window.job.finished.connect(loop.quit)
            QTimer.singleShot(20000,loop.quit)
            loop.exec()
            self.assertIsNone(window.job)
            self.assertTrue(window.checker.isChecked())
            self.assertTrue(window.undo_ai.isEnabled())
            with patch.object(QFileDialog,"getSaveFileName",return_value=(str(dst),"")):
                window.export_png()
            with Image.open(dst) as out:
                self.assertEqual(out.mode,"RGBA")
                self.assertEqual(out.size,window.original.size)
                self.assertLess(out.getpixel((1,1))[3],10)
                self.assertGreater(out.getpixel((128,128))[3],150)
                self.assertLessEqual(out.getextrema()[3][1],204)
            window.undo_ai.click()
            self.assertEqual(before,window.im.tobytes())
            self.assertEqual(src.read_bytes(),original)
        window.close()
