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

 def test_library_layout(self):
  from PySide6.QtCore import QSettings,QMimeData,QUrl
  from unittest.mock import Mock
  app=QApplication.instance() or QApplication([])
  ui=runpy.run_path(str(GUI/"blp_laboratory.pyw"))
  with tempfile.TemporaryDirectory() as tmp:
   prefs=QSettings(str(Path(tmp)/"test.ini"),QSettings.IniFormat)
   with patch.dict(ui["Window"].__init__.__globals__,{"QSettings":lambda *args:prefs}):
    w=ui["Window"]()
    w.show()
    app.processEvents()
    paths=[Path(tmp)/name for name in ("Base.png","Mask.png")]
    for path in paths:Image.new("RGBA",(8,8),"white").save(path)
    event=Mock()
    mime=QMimeData()
    mime.setUrls([QUrl.fromLocalFile(str(p)) for p in paths]+[QUrl("https://example.org/a.png")])
    event.mimeData.return_value=mime
    w.dropEvent(event)
    event.acceptProposedAction.assert_called_once()
    self.assertEqual(w.files.count(),2)
    w.search.setText("BASE")
    w.grid.click()
    self.assertTrue(w.files.item(1).isHidden())
    w.open_match()
    self.assertEqual(w.path,paths[0])
    w.slider.setValue(30)
    with patch.object(QMessageBox,"question",side_effect=[QMessageBox.No,QMessageBox.Yes]):
     w.remove_item(w.files.item(0))
     self.assertEqual(w.files.count(),2)
     w.remove_item(w.files.item(0))
    self.assertEqual(w.files.count(),1)
    self.assertTrue(paths[0].exists())
    w.split.setSizes([320,800,330])
    w.checker.setChecked(True)
    sizes=w.split.sizes()
    w.close()
    other=ui["Window"]()
    other.show()
    app.processEvents()
    self.assertTrue(other.grid.isChecked())
    self.assertTrue(other.checker.isChecked())
    self.assertAlmostEqual(other.split.sizes()[0],sizes[0],delta=5)
    other.close()
