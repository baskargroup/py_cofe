"""Build one self-contained HTML page for exploring the results of a run."""
import base64
import json
import logging
import math
from importlib.resources import files
from pathlib import Path

import cv2
import numpy as np
import pandas as pd

from .imageio import read_mask
from .pipeline import Settings, _parallel, read_photo
from .segment import find_soil_line
from .traits import ANGLE_ROWS, RowProfile, angle_traits

log = logging.getLogger("py_cofe")
PHOTO_WIDTH = 1400
THUMB_WIDTH = 220
REMOVED, MEASURED = 128, 255  # grey levels in the mask pictures


def _encode(image, extension, *params):
    ok, data = cv2.imencode(extension, image, list(params))
    if not ok:
        raise OSError(f"cannot encode {extension} picture")
    return base64.b64encode(data).decode()


def _upright(photo, start):
    """Undo what cropping did: photos with the soil line at the bottom were turned."""
    if start > 0:
        try:
            if find_soil_line(photo) > len(photo) / 2:
                return cv2.rotate(photo, cv2.ROTATE_180)
        except ValueError:  # cropped by hand
            pass
    return photo


def _picture(name, photos, results, settings):
    """Small versions of one photo and its masks, and the positions of the measurements."""
    stem = Path(name).stem
    photo = read_photo(photos / name, settings)
    segmented = read_mask(results / "segmented" / f"{stem}.png")
    trimmed = read_mask(results / "trimmed" / f"{stem}.png")
    height, width = photo.shape[:2]
    start = height - len(trimmed)  # rows cut off above the soil line
    photo = _upright(photo, start)

    size = (PHOTO_WIDTH, round(height * PHOTO_WIDTH / width))
    layers = np.zeros((size[1], size[0]), np.uint8)
    for mask, level in ((segmented, REMOVED), (trimmed, MEASURED)):
        full = np.zeros((height, width), np.uint8)
        full[start:] = mask.view(np.uint8) * 255
        layers[cv2.resize(full, size, interpolation=cv2.INTER_AREA) > 90] = level

    profile = RowProfile(trimmed)
    angles, edges = angle_traits(trimmed, profile)
    widest = min(int(round(profile.max_width_row)) - 1, len(trimmed) - 1)
    lines = []
    if edges:
        for x, angle, side in ((edges[0], -angles["La"], -1), (edges[1], 90 - angles["Ra"], 1)):
            if not np.isnan(angle) and angle > 1:
                lines.append([x, start, round(x + side * ANGLE_ROWS / math.tan(math.radians(angle))),
                              start + ANGLE_ROWS])
    geometry = {
        "w": width, "h": height, "start": start,
        "top": start + profile.top, "bottom": start + profile.bottom,
        "widest": [int(profile.first[widest]), int(profile.last[widest]), start + widest],
        "angles": lines,
    }
    small = cv2.resize(photo, size, interpolation=cv2.INTER_AREA)
    thumb = cv2.resize(small, (THUMB_WIDTH, round(height * THUMB_WIDTH / width)), interpolation=cv2.INTER_AREA)
    return {
        "photo": _encode(small, ".webp", cv2.IMWRITE_WEBP_QUALITY, 70),
        "mask": _encode(layers, ".png", cv2.IMWRITE_PNG_COMPRESSION, 9),
        "thumb": _encode(thumb, ".webp", cv2.IMWRITE_WEBP_QUALITY, 60),
        "geometry": geometry,
    }


def build(photos, results, title="Root traits", settings=Settings()):
    """Write RESULTS/explorer.html from the photos and the results of `cofe run`."""
    photos, results = Path(photos), Path(results)
    sheets = pd.read_excel(results / "traits.xlsx", sheet_name=None)
    plants, scale = sheets["Plants"], sheets["Scale"].set_index("ImageID").PxPerCm
    if not (results / "trimmed").is_dir():
        raise ValueError(f"no masks in {results}; run cofe without --no-images")

    names = [*plants.Photo1, *plants.Photo2]
    pictures, failed = _parallel(lambda name: _picture(name, photos, results, settings), names, settings.workers)
    if failed:
        raise ValueError(f"{len(failed)} photos could not be added, for example {next(iter(failed.items()))}")

    traits = [column[2:] for column in plants if column.startswith("lg")]

    def numbers(row, prefix):
        return [None if pd.isna(row[prefix + trait]) else float(f"{row[prefix + trait]:.5g}") for trait in traits]

    views = [sheets[view].set_index("ImageID") for view in "NW"]
    records = []
    for plant in plants.to_dict("records"):
        records.append({
            "id": str(plant["Repinfo"]), "genotype": str(plant["Genotype"]).strip(),
            "lg": numbers(plant, "lg"), "sm": numbers(plant, "sm"),
            "views": [{"name": name, "scale": round(float(scale[name]), 3),
                       "values": numbers(view.loc[name], prefix), **pictures[name]["geometry"]}
                      for name, view, prefix in zip((plant["Photo1"], plant["Photo2"]), views, "NW")],
        })

    data = json.dumps({"title": title, "marker": settings.marker_cm, "traits": traits, "plants": records}, allow_nan=False)
    store = "\n".join(
        f'<script type="text/plain" id="{kind}-{i}-{j}">{pictures[view["name"]][kind]}</script>'
        for i, record in enumerate(records) for j, view in enumerate(record["views"])
        for kind in ("photo", "mask", "thumb") if kind != "thumb" or j == 0)
    page = files("py_cofe").joinpath("explorer.html").read_text(encoding="utf-8")
    page = page.replace("/*DATA*/null", data.replace("<", "\\u003c")).replace("<!--PICTURES-->", store)
    output = results / "explorer.html"
    output.write_text(page, encoding="utf-8")
    log.info("wrote %s, %d plants, %.0f MB", output, len(records), output.stat().st_size / 1e6)
    return output
