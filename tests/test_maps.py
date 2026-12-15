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
