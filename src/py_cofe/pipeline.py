"""Batch processing: crop photos at the soil line, then extract traits for every plant."""
import logging
import os
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path

import cv2
import numpy as np
import pandas as pd

from . import qc
from .calibrate import ColorRule, fit_color_rule, marker_diameter
from .imageio import jpeg_round_trip, list_images, read_image, read_mask, write_image
from .segment import PRESETS, Preset, crop_at_soil_line, segment_root
from .traits import RowProfile, adjusted_depths, angle_traits, global_traits, trim

AUTO = "auto"
CALIBRATION_PHOTOS = 12

log = logging.getLogger("py_cofe")


@dataclass(frozen=True)
class Settings:
    px_per_cm: float | None = None  # None: measure the orange marker in every photo
    marker_cm: float = 5.0  # marker diameter
    preset: str = AUTO  # or a name from PRESETS
    calibration: str | None = None  # calibration.json of an earlier run, for preset "auto"
    mask_left: int | None = None
    rotate: bool = False  # 90 degrees clockwise
    lossless: bool = False  # skip the JPEG compression that MATLAB COFE applied to cropped photos
    save_images: bool = True
    workers: int = 0  # 0 means choose automatically


def _parallel(function, items, workers):
    """Run function on items in threads. Returns ({item: result}, {item: error text}).

    Threads suffice because the time goes into OpenCV and NumPy calls that release the GIL.
    """
    def guarded(item):
        try:
            return function(item), None
        except Exception as error:  # one bad photo must not stop the batch
            log.warning("%s: %s", item, error)
            return None, f"{type(error).__name__}: {error}"

    items = list(dict.fromkeys(items))
    with ThreadPoolExecutor(workers or min(8, os.cpu_count() or 1)) as pool:
        outcomes = dict(zip(items, pool.map(guarded, items)))
    return ({k: r for k, (r, e) in outcomes.items() if e is None},
            {k: e for k, (_, e) in outcomes.items() if e is not None})


# ---------------------------------------------------------------- cropping

def read_photo(path, settings):
    image = read_image(path)
    return cv2.rotate(image, cv2.ROTATE_90_CLOCKWISE) if settings.rotate else image


def crop_folder(photos, output, settings, soil_rows=None):
    """Crop every photo in a folder into `output`. Returns {file name: error}."""
    output = Path(output)
    output.mkdir(parents=True, exist_ok=True)
    soil_rows = soil_rows or {}

    def task(path):
        write_image(output / path.name, crop_at_soil_line(read_photo(path, settings), soil_rows.get(path.name)))

    done, failed = _parallel(task, list_images(photos), settings.workers)
    log.info("cropped %d photos, %d failed", len(done), len(failed))
    return {path.name: error for path, error in failed.items()}


# ---------------------------------------------------------------- traits

def measure(mask, px_per_cm):
    """Traits of one segmented root. Returns (traits, trimmed mask, profile, soil edges)."""
    trimmed = trim(mask)
    profile = RowProfile(trimmed)
    angles, soil_edges = angle_traits(trimmed, profile)
    traits = global_traits(profile, px_per_cm)
    mean_width, mode_width = traits.pop("MeanWidth"), traits.pop("ModeWidth")
    traits |= angles | adjusted_depths(profile, px_per_cm)
    traits |= {"MeanWidth": mean_width, "ModeWidth": mode_width}
    return traits, trimmed, profile, soil_edges


def read_annotation(path, rep):
    """Plants of one repetition: plantid, genotype, photo1, photo2.

    Columns are found by name, ignoring case and spaces ("ID" also counts as plantid),
    or else taken to be the first four. A file with a single sheet needs no sheet called `rep`.
    """
    sheets = pd.read_excel(path, sheet_name=None)
    match = [name for name in sheets if name.lower() == rep.lower()]
    if not match and len(sheets) == 1:
        match = list(sheets)
    if not match:
        raise ValueError(f"no sheet {rep!r} in {path}; found {', '.join(sheets)}")
    table = sheets[match[0]]
    columns = ["plantid", "genotype", "photo1", "photo2"]
    names = [str(name).lower().replace(" ", "") for name in table.columns]
    if "plantid" not in names:
        names = ["plantid" if name == "id" else name for name in names]
    if set(columns) <= set(names):
        table = table.set_axis(names, axis=1)[columns]
    else:
        table = table.iloc[:, :4].set_axis(columns, axis=1)
    table = table.dropna().reset_index(drop=True)
    return table.astype({"photo1": str, "photo2": str})


def marker_scale(image, settings):
    """Pixels per cm from the orange marker, or None if it is not visible."""
    diameter = marker_diameter(image)
    return diameter and diameter / settings.marker_cm


def calibrate(names, load, settings):
    """Colour preset and typical scale from a sample of photos spread over the whole set."""
    preset = None if settings.preset == AUTO else PRESETS[settings.preset]
    if preset is None and settings.calibration:
        preset = Preset(ColorRule.load(settings.calibration))
    if preset is not None and settings.px_per_cm:
        return preset, settings.px_per_cm

    names = sorted(set(names))
    picks = np.unique(np.linspace(0, len(names) - 1, min(len(names), CALIBRATION_PHOTOS)).round().astype(int))
    loaded, _ = _parallel(load, [names[i] for i in picks], settings.workers)
    if not loaded:
        raise ValueError("none of the photos sampled for calibration could be read and cropped")
    if preset is None:
        preset = Preset(fit_color_rule([image for image, _ in loaded.values()]))
        log.info("calibrated on %d photos: %s", len(loaded), preset.rule)
    scales = [scale for _, scale in loaded.values() if scale]
    return preset, settings.px_per_cm or (float(np.median(scales)) if scales else None)


def choose_scale(measured, typical, settings):
    """Scale for one photo and where it came from."""
    if settings.px_per_cm:
        return settings.px_per_cm, "given"
    if not typical:
        raise ValueError("no orange marker found; give the scale with --px-per-cm")
    if measured and abs(measured / typical - 1) < 0.1:
        return measured, "marker"
    return typical, "median of other photos"


def extract_traits(plants, load, output, settings, segmented=False):
    """Measure both photos of every plant and write the trait tables.

    load(file name) returns the cropped photo, or the mask if `segmented`, and the
    photo's scale or None. Returns {file name: error}.
    """
    output = Path(output)
    output.mkdir(parents=True, exist_ok=True)
    names = [*plants.photo1, *plants.photo2]
    if segmented:
        if not settings.px_per_cm:
            raise ValueError("segmented images need --px-per-cm")
        preset, typical_scale = None, settings.px_per_cm
    else:
        preset, typical_scale = calibrate(names, load, settings)
        if isinstance(preset.rule, ColorRule):
            preset.rule.save(output / "calibration.json")

    folders = {name: output / name for name in ("segmented", "trimmed", "qc")}
    if settings.save_images:
        for folder in folders.values():
            folder.mkdir(exist_ok=True)

    def task(name):
        image, measured_scale = load(name)
        scale, source = choose_scale(measured_scale, typical_scale, settings)
        mask = image if segmented else segment_root(image, preset, settings.mask_left)
        traits, trimmed, profile, soil_edges = measure(mask, scale)
        if settings.save_images:
            stem = Path(name).stem
            write_image(folders["segmented"] / f"{stem}.png", mask)
            write_image(folders["trimmed"] / f"{stem}.png", trimmed)
            write_image(folders["qc"] / f"{stem}.jpg", qc.draw(trimmed, profile, traits, soil_edges, scale))
        return traits, scale, source

    results, failed = _parallel(task, names, settings.workers)
    tables = build_tables(plants, {name: traits for name, (traits, _, _) in results.items()})
    log.info("measured %d of %d plants", len(tables["GM"]), len(plants))
    tables["Scale"] = pd.DataFrame([(name, scale, source) for name, (_, scale, source) in results.items()],
                                   columns=["ImageID", "PxPerCm", "Source"])
    tables["Failed"] = pd.DataFrame(failed.items(), columns=["ImageID", "Error"])
    with pd.ExcelWriter(output / "traits.xlsx") as writer:
        for sheet, table in tables.items():
            table.to_excel(writer, sheet_name=sheet, index=False)
    return failed


def build_tables(plants, measured):
    """Tables that combine the two photos of each plant; a plant needs both.

    Plants: larger (lg) and smaller (sm) of the two views for every trait, as in Zheng et al. 2020.
    N and W: photo1 and photo2 on their own. GM: geometric mean of the two.
    """
    rows = {"Plants": [], "N": [], "W": [], "GM": []}
    for plant in plants.itertuples():
        if plant.photo1 not in measured or plant.photo2 not in measured:
            continue
        n, w = measured[plant.photo1], measured[plant.photo2]
        plant_info = {"Genotype": plant.genotype, "Repinfo": plant.plantid}
        pairs = {}
        for key in n:
            # np.maximum and np.minimum give NaN unless both views have a value
            pairs["lg" + key], pairs["sm" + key] = np.maximum(n[key], w[key]), np.minimum(n[key], w[key])
        rows["Plants"].append(plant_info | {"Photo1": plant.photo1, "Photo2": plant.photo2} | pairs)
        n_is_big = n["Area"] > w["Area"]
        for view, traits, photo, big in (("N", n, plant.photo1, n_is_big),
                                         ("W", w, plant.photo2, not n_is_big)):
            rows[view].append(plant_info | {"ImageID": photo, "RootID": "Big" if big else "Small"}
                              | {view + key: value for key, value in traits.items()})
        size_traits = list(n)[:list(n).index("WPA")]
        rows["GM"].append(plant_info | {"ImageID": plant.photo1}
                          | {"GM" + key: np.sqrt(n[key] * w[key]) for key in size_traits})
    return {view: pd.DataFrame(r) for view, r in rows.items()}


def run(photos, annotation, output, rep, settings, soil_rows=None):
    """Photos to traits in one pass, with the same result as crop_folder followed by extract."""
    photos, soil_rows = Path(photos), soil_rows or {}

    def load(name):
        photo = read_photo(photos / name, settings)
        cropped = crop_at_soil_line(photo, soil_rows.get(name))
        if not settings.lossless:
            cropped = jpeg_round_trip(cropped)
        return cropped, None if settings.px_per_cm else marker_scale(photo, settings)

    return extract_traits(read_annotation(annotation, rep), load, output, settings)


def extract(images, annotation, output, rep, settings, segmented=False):
    """Traits from images that are already cropped, or already segmented."""
    images = Path(images)

    def load(name):
        if segmented:
            return read_mask(images / name), None
        image = read_image(images / name)
        return image, None if settings.px_per_cm else marker_scale(image, settings)

    return extract_traits(read_annotation(annotation, rep), load, output, settings, segmented)
