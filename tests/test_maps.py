import os
import runpy
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM","offscreen")
from PySide6.QtWidgets import QApplication,QFileDialog
from PIL import Image

GUI = Path(__file__).resolve().parents[1]/"gui"
sys.path.insert(0,str(GUI))
from mpq import Archive,import_copy,library


class Maps(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        try:
            library()
        except OSError:
            if os.name == 'nt':
                raise
            raise unittest.SkipTest("Install libstorm9")

    def test_map_roundtrip(self):
        app = QApplication.instance() or QApplication([])
        gui = runpy.run_path(str(GUI/'blp_laboratory.pyw'))
        main = gui['Window']()
        for suffix in ('.w3x','.w3m'):
            with self.subTest(suffix=suffix), tempfile.TemporaryDirectory() as tmp:
                folder = Path(tmp)
                original = folder/('original'+suffix)
                img = folder/'red.png'
                Image.new('RGBA',(16,16),'red').save(img)
                name = b'Textures\\red.png'
                script = folder/'script.j'
                script.write_bytes(b'call Load("Textures\\\\red.png")')
                with Archive(original,create=True) as arc:
                    arc.add(script,b'war3map.j')
                    arc.add(img,name)
                before = original.read_bytes()
                d = gui['MapWindow'](main,original)
                d.show()
                app.processEvents()
                self.assertIn(name,d.entries)
                self.assertIn(name,d.names)
                listing = folder/'out.txt'
                with patch.object(QFileDialog,'getSaveFileName',return_value=(str(listing),'')):
                    d.save_list()
                self.assertIn(name,listing.read_bytes().splitlines())
                output = folder/'export'
                output.mkdir()
                d.items.setCurrentRow(d.entries.index(name))
                with patch.object(QFileDialog,'getExistingDirectory',return_value=str(output)):
                    d.export()
                self.assertEqual((output/'red.png').read_bytes(),img.read_bytes())
                Image.new('RGBA',(32,32),'blue').save(img)
                copy = folder/('copy'+suffix)
                import_copy(original,copy,img,name)
                with Archive(copy) as arc:
                    self.assertEqual(arc.read(name),img.read_bytes())
                with self.assertRaises(FileExistsError):
                    import_copy(original,original,img,name)
                d.close()
                d.archive.close()
                self.assertEqual(before,original.read_bytes())

    def test_dictionary_without_internal_list(self):
        import ctypes as c
        from mpq import native,PATH,HANDLE,PSEUDO
        import listfiles as lf
        with tempfile.TemporaryDirectory() as td:
            folder=Path(td)
            with patch.object(lf,'history_path',return_value=folder/'test.sqlite3'):
                path=folder/'blind.w3x'
                create=library().SFileCreateArchive2
                create.argtypes=[PATH,c.c_void_p,c.POINTER(HANDLE)]
                create.restype=c.c_bool
                # SFILE_CREATE_MPQ x64 with dwFileFlags1=0: omit (listfile).
                params=(c.c_uint32*14)(56,0,0,0,0,0,0,0,0,0,4096,0,128,0)
                h=HANDLE()
                self.assertTrue(create(native(path),params,c.byref(h)))
                library().SFileCloseArchive(h)
                source=folder/'data'
                source.write_bytes(b'BLP1')
                with Archive(path,write=True) as arc:
                    for name in [b'!!AD!!.blp',b'Textures\\!!AD!!3.mdx',b'UniqueAuto2392.blp',b'UI\\669.wav']:
                        arc.add(source,name)
                    source.write_bytes(b'call Preload("Unique"+"Auto2392"+".blp")')
                    arc.add(source,b'war3map.j')
                before=path.read_bytes()
                with Archive(path) as arc:
                    self.assertTrue(all(PSEUDO.fullmatch(n) for n in arc.names()))
                    names,textures=arc.discover()
                    self.assertIn(b'!!AD!!.blp',textures)
                    self.assertIn(b'UniqueAuto2392.blp',textures)
                    self.assertEqual(arc.unknown,2)
                    names,_=arc.discover(deep=True)
                    self.assertIn(b'Textures\\!!AD!!3.mdx',names)
                    self.assertEqual(arc.unknown,0)
                    self.assertEqual(arc.learned,2)
                with Archive(path) as arc:
                    names,_=arc.discover()
                    self.assertIn(b'UI\\669.wav',names)
                    self.assertEqual(arc.learned,0)
                    self.assertEqual(arc.unknown,0)
                self.assertEqual(path.read_bytes(),before)
                self.assertEqual(len(lf.history().splitlines()),3)
                self.assertNotIn(b'!!AD!!.blp',lf.history().splitlines())
                # A second map must not inherit unrelated names.
                other=folder/'other.w3m'
                with Archive(other,create=True) as arc:arc.add(source,b'war3map.j')
                with Archive(other) as arc:
                    names,_=arc.discover()
                    self.assertNotIn(b'UI\\669.wav',names)
