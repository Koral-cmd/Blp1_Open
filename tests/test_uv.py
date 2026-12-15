import os
import runpy
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM","offscreen")
from PIL import Image
from PySide6.QtWidgets import QApplication,QMessageBox
from PySide6.QtCore import QTimer,Qt
from PySide6.QtTest import QTest

GUI=Path(__file__).resolve().parents[1]/"gui"
sys.path.insert(0,str(GUI))
from PySide6.QtWidgets import QFileDialog
from cutout import border_color,color_mask,excessive_removal


class UVTests(unittest.TestCase):
 def test_islands(self):
  image=Image.new("RGBA",(9,9),(33,33,35,255))
  image.putpixel((2,2),(220,0,0,127))
  image.putpixel((6,6),(38,33,35,255))
  key=border_color(image)
  mask=color_mask(image,key)
  self.assertEqual(mask.getpixel((2,2)),127)
  self.assertEqual(mask.getpixel((6,6)),255)
  self.assertEqual(mask.getpixel((4,4)),0)
  self.assertEqual(color_mask(image,key,1,8).getpixel((6,6)),128)
  self.assertTrue(excessive_removal(image,mask))

 def test_controls(self):
  app=QApplication.instance() or QApplication([])
  ui=runpy.run_path(str(GUI/"blp_laboratory.pyw"))
  w=ui["Window"]()
  self.addCleanup(w.close)
  with tempfile.TemporaryDirectory() as tmp:
   src=Path(tmp)/"atlas.png"
   dst=Path(tmp)/"out.png"
   im=Image.new("RGBA",(16,16),"black")
   im.putpixel((8,8),(255,255,255,155))
   im.save(src)
   w.add(src)
   with patch.object(QFileDialog,"getOpenFileName",return_value=("","")) as pick:
    w.map_button.click()
    pick.assert_called_once()
   for fmt in ("BLP2","DDS","PNG"):
    w.format.setCurrentText(fmt)
    self.assertEqual(w.mips.isHidden(),fmt=="PNG")
    self.assertEqual(w.codec.isHidden(),fmt=="PNG")
   dialog=ui["UVDialog"](w,w.im)
   dialog.accept()
   w.apply_mask(dialog.mask)
   with patch.object(QFileDialog,"getSaveFileName",return_value=(str(dst),"")):
    w.export_png()
    with Image.open(dst) as out:
     self.assertEqual(out.getpixel((8,8))[3],155)
     self.assertEqual(out.getpixel((0,0))[3],0)
    w.keepalpha.click()
    w.export_png()
    with Image.open(dst) as out:self.assertEqual(out.mode,"RGB")
   with patch.object(QMessageBox,"question",side_effect=[QMessageBox.No,QMessageBox.Yes]):
    w.clear_button.click()
    self.assertEqual(w.files.count(),1)
    w.clear_button.click()
    self.assertEqual(w.files.count(),0)
    self.assertEqual(w.docs.count(),0)
    self.assertIsNone(w.im)
    self.assertTrue(src.exists())
