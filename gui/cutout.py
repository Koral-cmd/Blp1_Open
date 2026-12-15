"""Offline U²-Net portrait and object masks, using the compact U2NETP model."""
from functools import lru_cache
from pathlib import Path
import sys

from PIL import Image, ImageChops
from PySide6.QtCore import QThread


@lru_cache(maxsize=1)
def session():
    import onnxruntime as ort

    root = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parents[1]))
    options = ort.SessionOptions()
    options.intra_op_num_threads = 3
    return ort.InferenceSession(str(root / "assets" / "u2netp.onnx"), options,
                                providers=["CPUExecutionProvider"])


def foreground(image):
    import numpy as np

    small = image.resize((320, 320), Image.Resampling.LANCZOS)
    rgb = Image.new("RGB", small.size, (127, 127, 127))
    rgb.paste(small, mask=small.getchannel("A"))
    pixels = np.asarray(rgb, dtype=np.float32)
    pixels /= max(float(pixels.max()), 1)
    pixels -= (0.485, 0.456, 0.406)
    pixels /= (0.229, 0.224, 0.225)
    net = session()
    tensor = np.ascontiguousarray(pixels.transpose(2, 0, 1)[None])
    result = net.run([net.get_outputs()[0].name], {net.get_inputs()[0].name: tensor})[0][0, 0]
    low, high = float(result.min()), float(result.max())
    if not np.isfinite(result).all() or high < 0.2 or high - low < 0.05:
        raise ValueError("Не удалось уверенно выделить объект. Попробуйте загрузить маску.")
    values = np.clip((result - low) / (high - low), 0, 1)
    mask = Image.fromarray(np.rint(values * 255).astype("uint8"))
    return mask.resize(image.size, Image.Resampling.LANCZOS)


def cutout(image):
    mask = ImageChops.multiply(image.getchannel("A"), foreground(image))
    if not mask.getbbox():
        raise ValueError("Выделение пустое. Изображение оставлено без изменений.")
    return mask


class CutoutJob(QThread):
    def __init__(self, image, parent):
        super().__init__(parent)
        self.image = image
        self.mask = None
        self.error = None

    def run(self):
        try:
            self.mask = cutout(self.image)
        except Exception as exc:
            self.error = str(exc) or type(exc).__name__
