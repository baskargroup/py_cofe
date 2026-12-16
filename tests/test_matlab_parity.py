"""Compare with files produced by MATLAB COFE.

Uses the data2test folder of this repository. Set COFE_MATLAB to a clone of the MATLAB
version to also test the automatic segmentation on its second sample, data/.
"""
import os
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from py_cofe import explorer, pipeline
from py_cofe.calibrate import fit_color_rule
from py_cofe.imageio import jpeg_round_trip, list_images, read_image, read_mask
from py_cofe.segment import Preset, crop_at_soil_line, segment_root
from py_cofe.traits import trim

ROOT = Path(os.environ.get("COFE_MATLAB", Path(__file__).parents[1])) / "data2test"
PHOTOS, OUTPUT = ROOT / "sampleinput" / "sample_photo_jpeg", ROOT / "sampleoutput"
pytestmark = pytest.mark.skipif(not OUTPUT.exists(), reason="MATLAB reference data not found")


def test_crop():
    for path in list_images(OUTPUT / "croppedimages"):
        photo = read_image(PHOTOS / path.name)
        cropped = crop_at_soil_line(photo)
        assert np.array_equal(jpeg_round_trip(cropped), read_image(path)), path.name
        assert np.array_equal(crop_at_soil_line(photo[::-1, ::-1].copy()), cropped), path.name


def test_masks_are_identical():
    for path in list_images(OUTPUT / "segmentedimages"):
        mask = segment_root(read_image(OUTPUT / "croppedimages" / path.name), "2023")
        assert np.array_equal(mask, read_mask(path)), path.name
        assert np.array_equal(trim(mask), read_mask(OUTPUT / "trimmedimages" / path.name)), path.name


@pytest.mark.parametrize("command", ["run", "extract"])
def test_traits(tmp_path, command):
    source = PHOTOS if command == "run" else OUTPUT / "croppedimages"
    settings = pipeline.Settings(px_per_cm=25, preset="2023")
    annotation = ROOT / "sampleinput" / "sample_annotation.xlsx"
    assert not getattr(pipeline, command)(source, annotation, tmp_path, "rep1", settings)
    for view in ("N", "W", "GM"):
        ours = pd.read_excel(tmp_path / "traits.xlsx", sheet_name=view)
        matlab = pd.read_excel(OUTPUT / "rep1_ExtractedData" / f"{view}_Global.xls")
        # The convex hull is filled slightly differently (about 1 pixel in 50 000)
        hull = [c for c in matlab if c.endswith(("ConArea", "Solidity"))]
        pd.testing.assert_frame_equal(ours[hull], matlab[hull], rtol=5e-5, check_dtype=False)
        pd.testing.assert_frame_equal(ours.drop(columns=hull), matlab.drop(columns=hull),
                                      rtol=1e-9, check_dtype=False)


def test_automatic_calibration_covers_the_matlab_masks():
    """The automatic mask must contain the hand-tuned one."""
    for folder in (OUTPUT, ROOT.parent / "data" / "sampleoutput"):
        if not folder.exists():
            continue
        masks = {path.name: read_mask(path) for path in list_images(folder / "segmentedimages")}
        images = {name: read_image(folder / "croppedimages" / name) for name in masks}
        preset = Preset(fit_color_rule(images.values()))
        for name, matlab in masks.items():
            ours = segment_root(images[name], preset)
            assert (ours & matlab).sum() > 0.98 * matlab.sum(), name
            assert (ours & matlab).sum() > 0.75 * (ours | matlab).sum(), name


def test_explorer_page(tmp_path):
    import json
    annotation = ROOT / "sampleinput" / "sample_annotation.xlsx"
    settings = pipeline.Settings()
    pipeline.run(PHOTOS, annotation, tmp_path, "rep1", settings)
    page = explorer.build(PHOTOS, tmp_path, "Roots </script> & more", settings).read_text(encoding="utf-8")
    line = next(line for line in page.splitlines() if line.startswith("const DATA = "))
    data = json.loads(line.removeprefix("const DATA = ").removesuffix(";"))
    assert [plant["id"] for plant in data["plants"]] == ["17-1464-rep1-1", "17-1373-rep1-1"]
    view = data["plants"][0]["views"][0]
    assert view["start"] == 433  # first row below the soil line, as in test_crop
    depth = view["values"][data["traits"].index("Depth")]
    assert (view["bottom"] - view["top"]) / view["scale"] == pytest.approx(depth, rel=1e-3)
    assert page.count('type="text/plain" id="photo-') == 4
    assert "http://" not in page.replace("http://www.w3.org/2000/svg", "") and "https://" not in page
