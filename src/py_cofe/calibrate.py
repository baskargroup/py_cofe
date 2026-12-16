"""Adapt to a new set of photos: colour rule from the photos, scale from the orange marker."""
import json
from dataclasses import asdict, dataclass

import cv2
import numpy as np

from .color import apply_rule, rgb_to_lab

_RED_LIMIT = 35  # a* above this is the soil line or the marker, never root
_BIN = 0.5


@dataclass(frozen=True)
class ColorRule:
    """Root if the colour lies more than `cut` from the backdrop in the direction of the root colour.

    Colours are (a*, b*) pairs; lightness is ignored so that shadows do not matter.
    """
    backdrop: tuple[float, float]
    root: tuple[float, float]
    cut: float

    def position(self, a, b):
        direction = np.subtract(self.root, self.backdrop)
        direction = direction / np.hypot(*direction)
        return (a - self.backdrop[0]) * direction[0] + (b - self.backdrop[1]) * direction[1]

    def __call__(self, red, green, blue):
        _, a, b = rgb_to_lab(red, green, blue)
        return (self.position(a, b) > self.cut) & (a < _RED_LIMIT)

    def save(self, path):
        with open(path, "w") as file:
            json.dump(asdict(self), file, indent=2)

    @classmethod
    def load(cls, path):
        with open(path) as file:
            data = json.load(file)
        return cls(tuple(data["backdrop"]), tuple(data["root"]), data["cut"])


def fit_color_rule(images):
    """Fit one ColorRule to cropped BGR photos that share a backdrop.

    The backdrop is the most common colour. The root is the median of the brown to
    yellow colours away from it. The cut is placed where colours between the two are rarest.
    """
    pixels = np.concatenate([image[::4, ::4].reshape(-1, 3) for image in images])
    _, a, b = rgb_to_lab(pixels[:, 2], pixels[:, 1], pixels[:, 0])

    counts, edges, _ = np.histogram2d(a, b, bins=200, range=[[-100, 100]] * 2)
    peak = np.unravel_index(cv2.GaussianBlur(counts, (0, 0), 1.5).argmax(), counts.shape)
    backdrop = tuple(float(edges[i] + 0.5) for i in peak)

    brown = (a > -10) & (a < _RED_LIMIT) & (b > 8) & (b < 45)
    brown &= np.hypot(a - backdrop[0], b - backdrop[1]) > 12
    if brown.mean() < 0.002:
        raise ValueError("automatic calibration found no root colours; choose a --preset")
    root = float(np.median(a[brown])), float(np.median(b[brown]))
    distance = float(np.hypot(root[0] - backdrop[0], root[1] - backdrop[1]))
    if distance < 15:
        raise ValueError("backdrop and root colours are too similar to calibrate; choose a --preset")

    position = ColorRule(backdrop, root, 0).position(a, b)[a < _RED_LIMIT]
    histogram, _ = np.histogram(position, bins=np.arange(0, distance + _BIN, _BIN))
    smooth = cv2.GaussianBlur(histogram[None].astype(float), (0, 0), 2)[0]
    return ColorRule(backdrop, root, float((smooth.argmin() + 0.5) * _BIN))


def _rule_orange(red, green, blue):
    _, a, b = rgb_to_lab(red, green, blue)
    return (a > 35) & (b > 35) & (a < 1.4 * b)


def marker_diameter(image):
    """Diameter in pixels of the round orange marker, or None if there is none."""
    mask = apply_rule(image, _rule_orange).view(np.uint8)
    _, labels, stats, _ = cv2.connectedComponentsWithStats(mask)
    by_size = 1 + np.argsort(-stats[1:, cv2.CC_STAT_AREA])
    for label in by_size[:5]:
        x, y, width, height, area = stats[label]
        if min(width, height) < 0.02 * max(image.shape):
            continue
        blob = (labels[y:y + height, x:x + width] == label).astype(np.uint8)
        outline = max(cv2.findContours(blob, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE)[0], key=len)
        hull = cv2.convexHull(outline)
        hull_area = cv2.contourArea(hull)
        if len(hull) < 5 or area < 0.9 * hull_area:
            continue
        _, axes, _ = cv2.fitEllipse(hull)
        if min(axes) > 0.85 * max(axes):
            return float(2 * np.sqrt(hull_area / np.pi))
    return None
