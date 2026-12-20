import os
import runpy
import struct
import sys
import tempfile
import unittest
from io import BytesIO
from pathlib import Path
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PIL import Image
from PySide6.QtWidgets import QApplication, QFileDialog

GUI = Path(__file__).resolve().parents[1] / "gui"
sys.path.insert(0, str(GUI))
from textures import decode, encode


class TextureTests(unittest.TestCase):
    def test_blp1_export(self):
        from textures import batch_convert
        src=Image.new("RGBA",(17,9),(210,50,90,77))
        src.putpixel((0,0),(50,255,170,0))
        for codec in ("Палитра","JPEG"):
            data=encode(src,"BLP1",codec)
            self.assertEqual(data[:4],b"BLP1")
            for level,size in enumerate([(17,9),(8,4),(4,2),(2,1),(1,1)]):
                image,meta=decode(data,level)
                self.assertEqual(image.size,size)
                self.assertEqual(meta["mips"],5)
                if level==0:
                    if codec=="Палитра":self.assertEqual(image.tobytes(),src.tobytes())
                    for v,ref in zip(image.getpixel((14,6)),(210,50,90,77)):
                        self.assertLessEqual(abs(v-ref),3)
            image,meta=decode(encode(src,"BLP1",codec,False,False))
            self.assertEqual(meta["mips"],1)
            self.assertEqual(image.getchannel("A").getextrema(),(255,255))
            with tempfile.TemporaryDirectory() as tmp:
                jobs=batch_convert([Path("file.png")],Path(tmp),lambda p:(src,{}),"BLP1",codec,True,True,1)
                _,path,error=next(jobs)
                self.assertIsNone(error)
                self.assertEqual(path.suffix,".blp")
                self.assertEqual(decode(path.read_bytes())[0].size,(34,18))

    def test_blp1_controls(self):
        from PySide6.QtWidgets import QPushButton
        app=QApplication.instance() or QApplication([])
        gui=runpy.run_path(str(GUI/"blp_laboratory.pyw"))
        w=gui["Window"]()
        with tempfile.TemporaryDirectory() as tmp:
            src=Path(tmp)/"source.png"
            dst=Path(tmp)/"target.blp"
            Image.new("RGBA",(128,64),"orange").save(src)
            w.add(src)
            w.show()
            w.format.setCurrentText("BLP1")
            app.processEvents()
            self.assertTrue(w.blp_codec.isVisible())
            self.assertFalse(w.codec.isVisible())
            def click(label):
                next(b for b in w.findChildren(QPushButton) if b.text()==label and b.isVisible()).click()
            click("+")
            self.assertEqual(w.zoom,1.25)
            click("−")
            self.assertEqual(w.zoom,1)
            click("÷2")
            w.compare.setChecked(True)
            self.assertEqual(w.im.size,(128,64))
            with patch.object(QFileDialog,"getSaveFileName",return_value=(str(dst),"")):
                w.convert()
            self.assertEqual(decode(dst.read_bytes())[0].size,(64,32))
            click("×2")
            click("×2")
            self.assertEqual(decode(w.encoded())[0].size,(256,128))
            click("Исходный")
            self.assertEqual(decode(w.encoded())[0].size,(128,64))
        w.close()

    def test_roundtrip(self):
        for fmt in ("BLP2", "DDS"):
            for codec, alpha in (("DXT1", 0), ("DXT3", 68), ("DXT5", 70)):
                with self.subTest(fmt=fmt, codec=codec):
                    im = Image.new("RGBA", (7, 5), (255, 0, 0, 70))
                    data = encode(im, fmt, codec)
                    with Image.open(BytesIO(data)) as check:
                        self.assertEqual(check.convert("RGBA").getpixel((0,0))[3], alpha)
                    for i, size in enumerate([(7,5), (3,2), (1,1)]):
                        out, meta = decode(data, i)
                        self.assertEqual(meta["mips"], 3)
                        self.assertEqual(out.size, size)
                        self.assertEqual(out.getpixel((0,0))[3], alpha)
                    with self.assertRaises(ValueError):
                        decode(data[:-1], 2)
                    opaque = encode(im, fmt, codec, False, False)
                    out, meta = decode(opaque)
                    self.assertEqual(meta["mips"], 1)
                    self.assertEqual(out.getpixel((0,0))[3], 255)

    def test_gradient(self):
        from PIL import ImageChops, ImageStat
        src = Image.new("RGBA", (64,64))
        src.putdata([(x*4, y*4, 255-x*4, y*4) for y in range(64) for x in range(64)])
        for codec in ("DXT1","DXT3","DXT5"):
            out, _ = decode(encode(src, "DDS", codec, alpha=False))
            diff = ImageChops.difference(src.convert("RGB"),out.convert("RGB"))
            self.assertLess(max(ImageStat.Stat(diff).mean), 8)

    def test_palette(self):
        header = bytearray(1172)
        struct.pack_into("<4sI4BIII", header, 0, b"BLP2", 1, 1, 4, 0, 0, 2, 1, 1172)
        header[84] = 3
        header[150] = 255
        im, _ = decode(bytes(header)+bytes([0,0,0xf0]))
        self.assertEqual(im.getpixel((1,0)), (255,0,0,255))
        self.assertEqual(im.getpixel((0,0))[3], 0)

    def test_editor(self):
        app = QApplication.instance() or QApplication([])
        window = runpy.run_path(str(GUI/"blp_laboratory.pyw"))["Window"]()
        window.show()
        app.processEvents()
        with tempfile.TemporaryDirectory() as tmp:
            src = Path(tmp)/"source.png"
            out = Path(tmp)/"out.blp"
            Image.new("RGBA", (32,16), (90,80,70,200)).save(src)
            window.add(src)
            self.assertFalse(window.files.item(0).icon().isNull())
            window.slider.setValue(50)
            self.assertEqual(window.im.getpixel((0,0))[3], 100)
            window.invert.setChecked(True)
            self.assertEqual(window.im.getpixel((0,0))[3], 28)
            window.reset_alpha()
            mask = Path(tmp)/"mask.png"
            Image.new("L", (32,16), 87).save(mask)
            with patch.object(QFileDialog,"getOpenFileName",return_value=(str(mask),"")):
                window.import_mask()
            self.assertEqual(window.im.getpixel((0,0))[3], 87)
            window.format.setCurrentText("BLP2")
            window.compare.setChecked(True)
            window.divider.setValue(75)
            self.assertIsNotNone(window.result)
            with patch.object(QFileDialog,"getSaveFileName",return_value=(str(out),"")):
                window.convert()
            self.assertEqual(out.read_bytes(),window.payload)
            window.add(out)
            window.mip.setCurrentIndex(2)
            self.assertEqual(window.im.size,(8,4))
        window.close()

    def test_quick_actions(self):
        from PySide6.QtWidgets import QToolButton
        app = QApplication.instance() or QApplication([])
        window = runpy.run_path(str(GUI/"blp_laboratory.pyw"))["Window"]()
        buttons = [b for b in window.findChildren(QToolButton) if b.menu()]
        self.assertEqual([b.text() for b in buttons],["Импорт","Экспорт"])
        with tempfile.TemporaryDirectory() as tmp:
            src = Path(tmp)/"source.png"
            out = Path(tmp)/"export.png"
            Image.new("RGB",(8,8),"blue").save(src)
            with patch.object(QFileDialog,"getOpenFileName",return_value=(str(src),"")):
                buttons[0].click()
            with patch.object(QFileDialog,"getSaveFileName",return_value=(str(out),"")):
                buttons[1].click()
            self.assertTrue(out.exists())
            self.assertIn("Пакетная", buttons[1].menu().actions()[-1].text())
        window.close()

    def test_batch(self):
        from textures import batch_convert
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            paths = [root/"same.jpg", root/"bad.png", root/"same.bmp"]
            for path in paths[::2]:
                Image.new("RGB",(8,8),"orange").save(path)
            paths[1].write_bytes(b"bad")
            existing = root/"same.png"
            existing.write_bytes(b"original")
            def read(path):
                with Image.open(path) as src:
                    return src.convert("RGBA"), {}
            results = list(batch_convert(paths,root,read,"PNG","DXT5",False,True))
            self.assertEqual(existing.read_bytes(),b"original")
            self.assertEqual(results[0][1].name,"same_2.png")
            self.assertTrue(results[1][2])
            self.assertEqual(results[2][1].name,"same_3.png")

    def test_views(self):
        app = QApplication.instance() or QApplication([])
        gui = runpy.run_path(str(GUI/"blp_laboratory.pyw"))
        w = gui["Window"]()
        w.show()
        app.processEvents()
        w.im = Image.new("RGBA",(64,64),"orange")
        w.checker.setChecked(False)
        w.format.setCurrentText("DDS")
        w.compare.setChecked(True)
        w.view.setCurrentIndex(1)
        self.assertFalse(w.compare.isChecked())
        first = w.preview.pixmap().toImage()
        self.assertEqual(first.pixelColor(first.width()//2, first.height()//2).alpha(),255)
        w.preview.angle += 1
        w.render()
        self.assertNotEqual(first,w.preview.pixmap().toImage())
        w.view.setCurrentIndex(2)
        sphere = w.preview.pixmap().toImage()
        self.assertEqual(sphere.pixelColor(1,1).alpha(),0)
        w.checker.setChecked(True)
        self.assertEqual(w.preview.pixmap().toImage().pixelColor(1,1).alpha(),255)
        w.view.setCurrentIndex(0)
        self.assertTrue(w.compare.isEnabled())
        w.close()
