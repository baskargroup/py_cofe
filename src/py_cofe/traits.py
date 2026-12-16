"""Root traits from a binary mask.

Formulas follow the MATLAB COFE code, including its 1-based pixel positions, so
that numbers stay comparable with earlier datasets.
"""
import cv2
import numpy as np

from .segment import largest_component

DENSITY_CUTOFFS = np.linspace(0.1, 0.8, 8)
TRIM_SIGMA = 100
TRIM_CUTOFF = 0.25
ANGLE_ROWS = 1000  # rows below the soil line used for angles
ANGLE_STEP = 100


def _round(x):
    """Round half away from zero for positive numbers, like MATLAB."""
    return int(np.floor(x + 0.5))


def trim(mask):
    """Remove stray roots as published (Zheng et al. 2020, Supplemental Text S1).

    The mask is blurred with a Gaussian of standard deviation 100 pixels, and root pixels
    are kept where the result exceeds 0.25.
    """
    radius = 2 * TRIM_SIGMA
    x = np.arange(-radius, radius + 1)
    kernel = np.exp(-x**2 / (2 * TRIM_SIGMA**2))
    kernel /= kernel.sum()

    # Only root pixels matter, so blur just the root's bounding box plus the kernel radius.
    left, top, width, height = cv2.boundingRect(mask.view(np.uint8))
    y0, y1 = max(top - radius, 0), min(top + height + radius, mask.shape[0])
    x0, x1 = max(left - radius, 0), min(left + width + radius, mask.shape[1])
    window = mask[y0:y1, x0:x1]
    blurred = cv2.sepFilter2D(window.astype(np.float32), cv2.CV_32F, kernel, kernel,
                              borderType=cv2.BORDER_REPLICATE)
    trimmed = np.zeros_like(mask)
    trimmed[y0:y1, x0:x1] = window & (blurred > TRIM_CUTOFF)
    return largest_component(trimmed)


class RowProfile:
    """First and last root column and number of root pixels in every row."""

    def __init__(self, mask):
        self.count = np.count_nonzero(mask, axis=1)
        self.filled = self.count > 0
        self.first = np.argmax(mask, axis=1)
        self.last = mask.shape[1] - 1 - np.argmax(mask[:, ::-1], axis=1)
        self.image_length = max(mask.shape)
        rows = np.flatnonzero(self.filled)
        if len(rows) == 0:
            raise ValueError("empty root mask")
        self.top, self.bottom = int(rows[0]), int(rows[-1])
        self.depth = self.bottom - self.top

        self.width = np.where(self.filled, self.last - self.first, np.nan)[:self.depth]
        self.pixels = np.where(self.filled, self.count, np.nan)[:self.depth]
        if not self.filled[:self.depth].any():
            raise ValueError("root is far below the soil line; check the segmentation")
        self.max_width = np.nanmax(self.width)
        # 1-based mean position of the widest rows
        self.max_width_row = np.flatnonzero(self.width == self.max_width).mean() + 1


def _convex_area(profile):
    """Pixels whose centre lies in the convex hull of the root's pixel edges."""
    rows = np.flatnonzero(profile.filled).astype(np.float64)
    first, last = profile.first[profile.filled], profile.last[profile.filled]
    points = np.concatenate([np.column_stack(p) for p in (
        (first - 0.5, rows), (last + 0.5, rows),
        (first, rows - 0.5), (first, rows + 0.5), (last, rows - 0.5), (last, rows + 0.5))])
    hull = cv2.convexHull(points.astype(np.float32))[:, 0].astype(np.float64)
    start, end = hull, np.roll(hull, -1, axis=0)
    left = np.full(len(rows), np.inf)
    right = np.full(len(rows), -np.inf)
    for (xa, ya), (xb, yb) in zip(start, end):
        if ya == yb:
            continue
        low, high = sorted((ya, yb))
        hit = slice(*np.searchsorted(rows, [low, high + 1e-9]))
        x = xa + (rows[hit] - ya) * (xb - xa) / (yb - ya)
        left[hit] = np.minimum(left[hit], x)
        right[hit] = np.maximum(right[hit], x)
    return float(np.sum(np.floor(right) - np.ceil(left) + 1))


def global_traits(profile, px_per_cm):
    """Size, shape and density traits (cm, cm2)."""
    p = profile
    depth = p.depth / px_per_cm
    area = p.count.sum()
    convex_area = _convex_area(p)
    centre = (p.count @ np.arange(1, len(p.count) + 1)) / area / px_per_cm
    values, counts = np.unique(p.width[~np.isnan(p.width)], return_counts=True)

    density = p.pixels / (p.width + 1)
    max_row = p.max_width_row
    lower = max(_round(max_row - 0.5 * px_per_cm) + 2, 1)
    upper = min(_round(max_row) - 2, p.image_length)
    zone = density[lower - 1:upper] if upper >= lower else density[:0]
    return {
        "Depth": depth,
        "Area": area / px_per_cm**2,
        "ConArea": convex_area / px_per_cm**2,
        "Solidity": area / convex_area,
        "CofMass": centre,
        "RCofMass": centre / depth,
        "MedWidth": np.median(p.width) / px_per_cm,
        "MaxWidth": p.max_width / px_per_cm,
        "LofMaxWidth": max_row / px_per_cm,
        "RelLofMaxWidth": max_row / p.depth,
        "DAtMaxWidthL": density[_round(max_row) - 1],
        "DAtMaxWidthZ": zone.mean() if len(zone) else np.nan,
        "MeanWidth": p.width.mean() / px_per_cm,
        "ModeWidth": values[np.argmax(counts)] / px_per_cm,
    }


def adjusted_depths(profile, px_per_cm):
    """Deepest position, below the widest row, where root pixels / max width exceeds each cutoff."""
    rows = np.arange(1, profile.depth + 1)
    density = np.where(rows > profile.max_width_row, profile.pixels / profile.max_width, np.nan)
    traits = {}
    for i, cutoff in enumerate(DENSITY_CUTOFFS, start=1):
        hits = np.flatnonzero(density > cutoff)
        traits[f"ADepth_{i:02d}"] = (hits[-1] + 1) / px_per_cm if len(hits) else np.nan
    return traits


def _mean_angle(y, x, first):
    """Mean of the angles fitted through the origin to the first n points, n = first..len(y)."""
    angles = []
    for n in range(first, len(y) + 1):
        yy = y[:n] @ y[:n]
        slope = (y[:n] @ x[:n]) / yy if yy != 0 else 0.0
        angles.append(np.degrees(np.arctan(slope)))
    angles = np.array(angles)
    valid = ~np.isnan(angles)
    return angles[valid].mean() if valid.any() else np.nan


def angle_traits(mask, profile):
    """Root angles from how the outline widens over the first 1000 rows.

    Returns the traits and the outline's left and right column at the soil line.
    All values are NaN if the root does not fill the first 1000 rows.
    """
    names = ("WPA", "La", "Ra", "PWPA", "BWidth")
    if len(mask) < ANGLE_ROWS or not profile.filled[:ANGLE_ROWS].all():
        return dict.fromkeys(names, np.nan), None

    left = profile.first[:ANGLE_ROWS].astype(float)
    right = profile.last[:ANGLE_ROWS].astype(float)
    width = right - left

    # At the soil line use only the longest run of root pixels
    edges = np.flatnonzero(np.diff(mask[0].astype(np.int8), prepend=0, append=0))
    starts, ends = edges[::2], edges[1::2]
    longest = np.argmax(ends - starts)
    left[0], right[0] = starts[longest], ends[longest] - 1

    # Means over 101 rows, every 100 rows
    windows = np.arange(0, ANGLE_ROWS - ANGLE_STEP, ANGLE_STEP)[:, None] + np.arange(ANGLE_STEP + 1)
    mean_width = width[windows].mean(axis=1)

    def growth(values):
        values = np.where(values < 0, np.nan, values)
        return np.concatenate([[0], values[2:]])[:6]

    x = np.concatenate([[0], np.arange(3, 8) * ANGLE_STEP]).astype(float)
    traits = {
        "WPA": _mean_angle(growth(mean_width - width[0]), x, 3),
        "La": -_mean_angle(growth(left[0] - left[windows].mean(axis=1)), x, 3),
        "Ra": 90 - _mean_angle(growth(right[windows].mean(axis=1) - right[0]), x, 3),
        "PWPA": _mean_angle(mean_width, 1.0 + ANGLE_STEP * np.arange(len(mean_width)), 3),
        "BWidth": width[0],
    }
    return traits, (int(left[0]), int(right[0]))
