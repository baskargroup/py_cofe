"""Separate the root from the background, and find the painted soil line."""
from dataclasses import dataclass
from typing import Callable

import cv2
import numpy as np

from .color import apply_rule, rgb_to_hsv, rgb_to_lab

# MATLAB strel('disk', 2)
_DISK2 = np.array([[0, 0, 1, 0, 0],
                   [0, 1, 1, 1, 0],
                   [1, 1, 1, 1, 1],
                   [0, 1, 1, 1, 0],
                   [0, 0, 1, 0, 0]], dtype=np.uint8)


def _within(channels, limits):
    return np.logical_and.reduce([(c >= lo) & (c <= hi) for c, (lo, hi) in zip(channels, limits)])


def _backdrop_2023(r, g, b):
    h, s, v = rgb_to_hsv(r, g, b)
    return ((h >= 0.729) | (h <= 0.604)) & (s <= 0.361) & (v <= 0.891)


def _rule_2023(r, g, b):
    return ~_backdrop_2023(r, g, b)


def _rule_2025(r, g, b):
    lab = _within(rgb_to_lab(r, g, b), [(0.175, 96.980), (-0.519, 54.637), (-14.952, 73.419)])
    return lab & ~_backdrop_2023(r, g, b)


def _rule_woodruff_rest(r, g, b):
    return _within(rgb_to_lab(r, g, b), [(0.286, 99.781), (4.157, 23.853), (11.036, 63.359)])


def _rule_not_soil_line(r, g, b):
    return _within(rgb_to_lab(r, g, b), [(0.647, 98.155), (-13.251, 47.436), (-13.336, 64.540)])


def _rule_soil_line(r, g, b):
    return ~_rule_not_soil_line(r, g, b)


def _rule_red(r, g, b):
    _, a, b_star = rgb_to_lab(r, g, b)
    return (a > 35) & (a > 1.2 * b_star)  # the second test leaves out orange


@dataclass(frozen=True)
class Preset:
    """A colour rule for root pixels, and how many left columns to ignore."""
    rule: Callable
    mask_left: int = 0


PRESETS = {
    "2023": Preset(_rule_2023),
    "2025": Preset(_rule_2025),
    "2025-woodruff": Preset(_rule_2025, mask_left=500),  # hides the power strip
    "2025-woodruff-rest": Preset(_rule_woodruff_rest, mask_left=500),
}


def largest_component(mask):
    """Keep only the largest 8-connected component."""
    count, labels, stats, _ = cv2.connectedComponentsWithStats(mask.view(np.uint8), connectivity=8)
    if count < 2:
        raise ValueError("nothing left after segmentation")
    return labels == 1 + np.argmax(stats[1:, cv2.CC_STAT_AREA])


def segment_root(image, preset, mask_left=None):
    """Binary root mask of a cropped BGR image. `preset` is a Preset or the name of one."""
    if isinstance(preset, str):
        preset = PRESETS[preset]
    mask = apply_rule(image, preset.rule)
    mask[:, :preset.mask_left if mask_left is None else mask_left] = False
    dilated = cv2.dilate(mask.view(np.uint8), _DISK2)
    return largest_component(dilated.view(bool))


def _line_mask(image):
    """Pixels of the painted soil line.

    The MATLAB COFE colour rule is tried first. On light backdrops it matches the
    cloth instead, so its result counts only if it is shaped like a line.
    """
    height, width = image.shape[:2]
    for rule in (_rule_soil_line, _rule_red):
        mask = apply_rule(image, rule)
        if not mask.any():
            continue
        line = largest_component(mask)
        _, _, line_width, line_height = cv2.boundingRect(line.view(np.uint8))
        if line_width >= 0.25 * width and line_height <= 0.2 * height:
            return line
    raise ValueError("no soil line found; crop this photo with --manual")


def find_soil_line(image):
    """Row of the lower edge of the painted soil line."""
    per_row = np.count_nonzero(_line_mask(image), axis=1)
    rows = np.repeat(np.arange(len(per_row)), per_row)[-100:]
    # MATLAB rounds the 1-based mean half up
    return int(np.floor(rows.mean() + 1 + 0.5)) - 1


def crop_at_soil_line(image, soil_row=None, margin=100):
    """The part of the photo below the soil line.

    If the line is in the bottom half, the photo is upside down and is rotated by 180 degrees.
    soil_row is a row chosen by hand; otherwise the line is detected and cropping
    starts `margin` pixels below it.
    """
    detect = soil_row is None
    row = find_soil_line(image) if detect else soil_row
    if row > len(image) / 2:
        image = cv2.rotate(image, cv2.ROTATE_180)
        row = find_soil_line(image) if detect else len(image) - 1 - row
    return image[row + margin if detect else row:]
