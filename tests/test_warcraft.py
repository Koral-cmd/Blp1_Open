from io import BytesIO
import os
from pathlib import Path
import runpy
import struct
import sys
import unittest

os.environ.setdefault("QT_QPA_PLATFORM","offscreen")
from PIL import Image
from PySide6.QtWidgets import QApplication

GUI=Path(__file__).resolve().parents[1]/"gui"
sys.path.insert(0,str(GUI))
from warcraft import core, decode_blp, inspect_texture, candidates


def palette(w,h,depth,levels):
    data=bytearray(1180)
    struct.pack_into("<4s6I",data,0,b"BLP1",1,depth,w,h,5,int(len(levels)>1))
    data[156:160]=bytes([19,77,202,0])
    for i,mask in enumerate(levels):
        size=max(1,w>>i)*max(1,h>>i)
        struct.pack_into("<I",data,28+4*i,len(data))
        struct.pack_into("<I",data,92+4*i,size+len(mask))
        data.extend(bytes(size)+mask)
    return bytes(data)


class Warcraft126(unittest.TestCase):
    def test_jpeg_flag_six(self):
        stream=BytesIO()
        Image.new("CMYK",(64,64),(235,215,195,127)).save(stream,"JPEG",quality=100)
        jpeg=stream.getvalue()
        data=bytearray(160)
        struct.pack_into("<4s6I",data,0,b"BLP1",0,6,64,64,4,0)
        struct.pack_into("<I",data,28,170)
        struct.pack_into("<I",data,92,len(jpeg)-10)
        struct.pack_into("<I",data,156,10)
        data+=jpeg
        image,meta=decode_blp(bytes(data))
        self.assertEqual(meta["alpha"],8)
        self.assertEqual(image.getpixel((0,0)),(60,40,20,128))
        with self.assertRaises(ValueError):
            decode_blp(palette(1,1,6,[bytes(1)]))
        with self.assertRaises(ValueError):
            decode_blp(bytes(data[:-1]))

    def test_jpeg_dispatch_and_channels(self):
        for mode,channels,expected in [
            ("CMYK",(235,215,195,127),(60,40,20,128)),
            ("RGB",(90,90,90),(90,90,90,255))]:
            stream=BytesIO()
            Image.new(mode,(4,2),channels).save(stream,"JPEG",quality=100)
            jpeg=stream.getvalue()
            for compression,flag in [(0,0),(0,7),(2,0xffffffff)]:
                data=bytearray(160)
                struct.pack_into("<4s6I",data,0,b"BLP1",compression,flag,4,2,4,0)
                struct.pack_into("<I",data,28,183)
                struct.pack_into("<I",data,92,len(jpeg)-16)
                struct.pack_into("<I",data,156,16)
                data+=jpeg[:16]+bytes(7)+jpeg[16:]
                image,meta=decode_blp(bytes(data))
                self.assertEqual(image.getpixel((0,0)),expected)
                self.assertEqual(meta["raw_alpha"],flag)
                self.assertEqual(meta["alpha"],8 if mode=="CMYK" else 0)

    def test_native_mip_limits(self):
        data=bytearray(palette(2,2,0,[b""]))
        for offset,value in [(12,0),(16,0xffffffff),(28,0xfffffff0),(92,0xffffffff),(28,1179)]:
            bad=data.copy()
            struct.pack_into("<I",bad,offset,value)
            with self.assertRaises(ValueError):decode_blp(bytes(bad))
        struct.pack_into("<I",data,4,0)
        struct.pack_into("<I",data,156,1021)
        with self.assertRaisesRegex(ValueError,"пересекает"):decode_blp(bytes(data))
        for n in (0,4,155,159):
            with self.assertRaises(ValueError):decode_blp(bytes(data[:n]))

    def test_native_alpha(self):
        for depth,mask,expected in [
            (0,b"",[255]*3),(1,b"\x05",[255,0,255]),
            (1,b"\x81\x01",[255]+[0]*6+[255,255]),
            (4,b"\x21\x0f",[17,34,255]),(8,b"\x00\x40\xff",[0,64,255])]:
            im,_=decode_blp(palette(len(expected),1,depth,[mask]))
            self.assertEqual(im.getchannel("A").tobytes(),bytes(expected))
            self.assertEqual(im.getpixel((0,0))[:3],(202,77,19))

    def test_mips(self):
        self.assertEqual(core().wc_levels(256,64,1),9)
        self.assertEqual(core().wc_levels(256,64,0),1)
        data=palette(8,2,0,[b""]*4)
        images,first,name,_=inspect_texture("test",{"test.blp":data}.__getitem__,4)
        self.assertEqual((first,name),(1,"test.blp"))
        self.assertEqual([im.size for im in images],[(4,1),(2,1),(1,1)])
        for bad in (data[:-1],palette(8,2,0,[b""]*2),palette(1,1,8,[b""])):
            result,_,name,notes=inspect_texture("bad.blp",{"bad.blp":bad}.__getitem__)
            self.assertIsNone(name)
            self.assertEqual(result[0].getpixel((0,0)),(0,255,0,255))
            self.assertIn("bad.blp",notes[0])

    def test_alternate(self):
        self.assertEqual(list(candidates("A.B.TGA")),["A.B.TGA","A.B.blp"])
        self.assertEqual(core().wc_kind(b"abc.dds"),3)
        stream=BytesIO()
        Image.new("RGBA",(2,2),(4,5,6,7)).save(stream,"TGA")
        images,_,name,_=inspect_texture("a.blp",{"a.blp":b"BLP2","a.tga":stream.getvalue()}.__getitem__)
        self.assertEqual(name,"a.tga")
        self.assertEqual(images[0].getpixel((0,0)),(4,5,6,7))

    def test_dialog(self):
        app=QApplication.instance() or QApplication([])
        ui=runpy.run_path(str(GUI/"blp_laboratory.pyw"))
        data=palette(4,2,0,[b""]*3)
        dialog=ui["GamePreview"](None,"test.blp",lambda _:data)
        dialog.show()
        app.processEvents()
        dialog.sampling.setCurrentIndex(1)
        dialog.lod.setValue(150)
        self.assertIn("1.5",dialog.details.text())
        dialog.alpha.setChecked(True)
        self.assertFalse(dialog.preview.pixmap().isNull())
        dialog.close()
