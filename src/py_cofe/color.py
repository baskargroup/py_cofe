"""Colour thresholding through lookup tables.

Every COFE colour rule depends on one pixel's RGB value only. An 8-bit image has
just 256**3 possible colours, so each rule is evaluated once per colour and then
applied to images by indexing. The result is identical to converting every pixel
to Lab or HSV, and much faster.
"""
from concurrent.futures import ThreadPoolExecutor
from functools import lru_cache
from threading import Lock

import cv2
import numpy as np

_RGB_TO_XYZ = np.array([[0.4124564, 0.3575761, 0.1804375],
                        [0.2126729, 0.7151522, 0.0721750],
                        [0.0193339, 0.1191920, 0.9503041]])
_build_lock = Lock()


def rgb_to_lab(r, g, b):
    """sRGB in 0..255 to CIE L*a*b* (D65)."""
    c = np.arange(256) / 255
    linear = np.where(c <= 0.04045, c / 12.92, ((c + 0.055) / 1.055) ** 2.4)
    rgb = linear[r], linear[g], linear[b]
    f = []
    for row in _RGB_TO_XYZ:
        t = sum(w * ch for w, ch in zip(row, rgb)) / row.sum()
        f.append(np.where(t > (6 / 29) ** 3, np.cbrt(t), t * (29 / 6) ** 2 / 3 + 4 / 29))
    fx, fy, fz = f
    return 116 * fy - 16, 500 * (fx - fy), 200 * (fy - fz)


def rgb_to_hsv(r, g, b):
    """sRGB in 0..255 to HSV, each channel in 0..1."""
    r, g, b = (np.asarray(x, dtype=float) / 255 for x in (r, g, b))
    v = np.maximum(np.maximum(r, g), b)
    delta = v - np.minimum(np.minimum(r, g), b)
    d = np.where(delta == 0, 1, delta)
    h = np.where(b == v, 4 + (r - g) / d, np.where(g == v, 2 + (b - r) / d, (g - b) / d)) / 6
    h = np.where(delta == 0, 0, np.where(h < 0, h + 1, h))
    return h, delta / np.where(v == 0, 1, v), v


@lru_cache(maxsize=8)
def _table(rule):
    # Index is R<<16 | G<<8 | B, so the table is filled one red level at a time.
    g, b = (x.ravel() for x in np.mgrid[:256, :256])
    table = np.empty((256, 65536), dtype=np.uint8)

    def fill(red):
        table[red] = rule(np.full(65536, red), g, b)

    with ThreadPoolExecutor() as pool:
        list(pool.map(fill, range(256)))
    return table.ravel()


def apply_rule(image, rule):
    """Boolean mask of the pixels of a BGR uint8 image whose colour satisfies rule(r, g, b)."""
    with _build_lock:  # lru_cache alone would let several threads build the same table
        table = _table(rule)
    packed = cv2.cvtColor(image, cv2.COLOR_BGR2BGRA).view("<u4")[..., 0] & 0xFFFFFF
    return table[packed].view(bool)
