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


def border_color(image):
    """Estimate the UV background using only visible, original-resolution pixels."""
    from collections import Counter
    w,h=image.size
    colors=Counter()
    for box in ((0,0,w,1),(0,h-1,w,h),(0,0,1,h),(w-1,0,w,h)):
        edge=image.crop(box)
        colors.update(px[:3] for px in (edge.get_flattened_data() if hasattr(edge,"get_flattened_data") else edge.getdata()) if px[3])
    return colors.most_common(1)[0][0] if colors else (0,0,0)


def color_mask(image, color, tolerance=0, softness=0):
    """Key every matching region, including gaps enclosed by UV islands."""
    import numpy as np
    result=Image.new("L",image.size)
    key=np.array(color,dtype=np.int16)
    # Work in strips to bound peak allocations on large atlases.
    step=max(1,524288//image.width)
    for y in range(0,image.height,step):
        strip=np.asarray(image.crop((0,y,image.width,min(y+step,image.height))))
        distance=np.abs(strip[:,:,:3]-key).max(axis=2)
        alpha=strip[:,:,3]
        if softness:
            weight=np.clip(distance-tolerance,0,softness).astype(np.float32)/softness
            out=np.rint(alpha*weight).astype("uint8")
        else:
            out=np.where(distance<=tolerance,0,alpha).astype("uint8")
        result.paste(Image.fromarray(out),(0,y))
    return result


def excessive_removal(image,mask):
    from PIL import ImageStat
    return ImageStat.Stat(mask).sum[0] < ImageStat.Stat(image.getchannel("A")).sum[0]*0.20
