"""Quality-control picture: trimmed root with the measured angles and depths drawn on it."""
import cv2
import numpy as np

from .traits import ANGLE_ROWS, DENSITY_CUTOFFS

# BGR, Okabe-Ito
_ORANGE, _BLUE, _GREEN = (0, 159, 230), (233, 180, 86), (115, 158, 0)


def draw(mask, profile, traits, soil_edges, px_per_cm, max_side=1600):
    scale = min(1.0, max_side / max(mask.shape))
    size = (round(mask.shape[1] * scale), round(mask.shape[0] * scale))
    grey = cv2.resize(mask.view(np.uint8) * 255, size, interpolation=cv2.INTER_AREA)
    picture = cv2.cvtColor(grey, cv2.COLOR_GRAY2BGR)

    def point(x, y):
        return round(float(x) * scale), round(float(y) * scale)

    def depth_line(row, label, color):
        y = point(0, row)[1]
        cv2.line(picture, (0, y), (size[0], y), color, 1, cv2.LINE_AA)
        cv2.putText(picture, label, (5, y - 4), cv2.FONT_HERSHEY_SIMPLEX, 0.5, color, 1, cv2.LINE_AA)

    depth_line(profile.max_width_row, "max width", _ORANGE)
    for i, cutoff in enumerate(DENSITY_CUTOFFS, start=1):
        depth = traits[f"ADepth_{i:02d}"]
        if not np.isnan(depth):
            depth_line(depth * px_per_cm, f"{cutoff:.1f}", _BLUE)

    if soil_edges:
        left, right = soil_edges
        for x, angle, side in ((left, -traits["La"], -1), (right, 90 - traits["Ra"], 1)):
            if not np.isnan(angle):
                # angle is measured from horizontal; draw down to ANGLE_ROWS
                reach = ANGLE_ROWS / max(np.tan(np.radians(angle)), 1e-6)
                reach = min(reach, mask.shape[1])
                down = reach * np.tan(np.radians(angle))
                cv2.line(picture, point(x, 0), point(x + side * reach, down), _GREEN, 2, cv2.LINE_AA)
    return picture
