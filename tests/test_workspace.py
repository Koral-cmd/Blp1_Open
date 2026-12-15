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


class Workspace(unittest.TestCase):
    def test_workspace(self):
        app=QApplication.instance() or QApplication([])
        ui=runpy.run_path(str(GUI/"blp_laboratory.pyw"))
        w=ui["Window"]()
        w.show()
        app.processEvents()
        with tempfile.TemporaryDirectory() as tmp:
            a,b=[Path(tmp)/name for name in ("red.png","blue.png")]
            Image.new("RGB",(32,32),"red").save(a)
            Image.new("RGB",(32,32),"blue").save(b)
            w.add(a)
            w.slider.setValue(50)
            w.setzoom(1.25)
            w.add(b)
            self.assertEqual(w.slider.value(),100)
            w.add(a)
            self.assertEqual(w.docs.count(),2)
            self.assertEqual(w.slider.value(),50)
            self.assertEqual(w.zoom,1.25)
            self.assertEqual(w.im.getpixel((0,0)),(255,0,0,128))
            w.docs.setCurrentIndex(1)
            self.assertEqual(w.path,b)
            w.docs.setCurrentIndex(0)
            self.assertEqual(w.files.currentRow(),0)
            old=w.glass.value()
            pixels=w.im.tobytes()
            w.glass.setValue(0)
            w.glass.setValue(90)
            w.glass.setValue(old)
            self.assertEqual(w.im.tobytes(),pixels)
            seen=[]
            def escape():
                dlg=app.activeModalWidget()
                seen.append(dlg.isFullScreen() and not dlg.preview.pixmap().isNull())
                QTest.keyClick(dlg,Qt.Key_Escape)
            QTimer.singleShot(200,escape)
            w.full_view()
            self.assertEqual(seen,[True])
            with patch.object(QMessageBox,"question",return_value=QMessageBox.No):
                w.close_document(0)
                self.assertEqual(w.docs.count(),2)
            with patch.object(QMessageBox,"question",return_value=QMessageBox.Yes):
                w.close_document(0)
            self.assertEqual(w.path,b)
            w.close_document(0)
            self.assertIsNone(w.im)
            self.assertEqual(w.files.count(),2)
        w.close()

    def test_themes(self):
        from PySide6.QtCore import QSettings
        from PySide6.QtWidgets import QToolButton
        app=QApplication.instance() or QApplication([])
        ui=runpy.run_path(str(GUI/"blp_laboratory.pyw"))
        with tempfile.TemporaryDirectory() as tmp:
            prefs=QSettings(str(Path(tmp)/'test.ini'),QSettings.IniFormat)
            with patch.dict(ui["Window"].__init__.__globals__,QSettings=lambda *_:prefs):
                w=ui["Window"]()
                w.show()
                app.processEvents()
                self.assertEqual(w.theme.count(),4)
                for index in (1,3,2):
                    w.theme.setCurrentIndex(index)
                    w.tabs.setCurrentIndex(index%3)
                QTest.qWait(420)
                self.assertEqual(w.centralWidget().colors[0].name(),ui["THEMES"]["Нефрит"][0])
                self.assertIsNone(w.tabs.currentWidget().graphicsEffect())
                buttons=[b for b in w.findChildren(QToolButton) if b.menu()]
                self.assertEqual(len(buttons),2)
                for button in buttons:
                    self.assertFalse(button.icon().pixmap(18,18).isNull())
                w.close()
                reopened=ui["Window"]()
                self.assertEqual(reopened.theme.currentText(),"Нефрит")
                reopened.close()
