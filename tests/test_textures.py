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
