"""Checks on shapes with known answers; no data files needed."""
import cv2
import numpy as np
import pytest

from py_cofe import pipeline, segment
from py_cofe.calibrate import marker_diameter
from py_cofe.color import apply_rule
from py_cofe.traits import RowProfile, angle_traits, global_traits, trim


def trapezoid(half_top=200, spread=0.5, rows=1200, columns=2400):
    y, x = np.mgrid[:rows, :columns]
    return np.abs(x - columns // 2) <= np.floor(half_top + spread * y)


def test_rectangle_traits():
    mask = np.zeros((300, 400), bool)
    mask[:201, 100:200] = True
    t = global_traits(RowProfile(mask), px_per_cm=10)
    assert t["Depth"] == 20
    assert t["Area"] == t["ConArea"] == 201
    assert t["Solidity"] == 1
    assert t["MedWidth"] == t["MaxWidth"] == t["ModeWidth"] == pytest.approx(9.9)
    assert t["CofMass"] == pytest.approx(10.1)
    assert t["DAtMaxWidthL"] == 1


def test_symmetric_root_has_symmetric_angles():
    mask = trapezoid()
    t, edges = angle_traits(mask, RowProfile(mask))
    assert 90 - t["Ra"] == pytest.approx(-t["La"])
    assert t["BWidth"] == 400
    assert edges == (1000, 1400)


def test_angles_missing_when_root_is_short():
    mask = trapezoid()[:800]
    t, edges = angle_traits(mask, RowProfile(mask))
    assert edges is None and all(np.isnan(v) for v in t.values())


def test_trim_removes_thin_stray_root():
    mask = np.zeros((1500, 2500), bool)
    mask[:800, 600:1400] = True
    mask[400:405, 1400:2400] = True
    trimmed = trim(mask)
    assert not trimmed[:, 1600:].any()
    assert trimmed[100:700, 700:1300].all()


def test_lookup_table_matches_direct_evaluation():
    image = np.random.default_rng(0).integers(0, 256, (50, 60, 3), np.uint8)
    b, g, r = (image[..., i].ravel() for i in range(3))
    for preset in segment.PRESETS.values():
        assert np.array_equal(apply_rule(image, preset.rule).ravel(), preset.rule(r, g, b))


def test_bad_photo_is_reported_and_others_continue(tmp_path):
    image = np.full((1300, 2400, 3), (200, 60, 20), np.uint8)
    image[trapezoid(rows=1300)] = (60, 110, 160)
    for name in ("a.png", "b.png", "c.png"):
        cv2.imwrite(str(tmp_path / name), image)
    import pandas as pd
    pd.DataFrame({"plantid": ["p1", "p2"], "genotype": ["g", "g"], "photo1": ["a.png", "c.png"],
                  "photo2": ["b.png", "missing.png"]}).to_excel(tmp_path / "a.xlsx", sheet_name="Rep1", index=False)
    settings = pipeline.Settings(px_per_cm=25, preset="2023")
    failed = pipeline.extract(tmp_path, tmp_path / "a.xlsx", tmp_path / "out", "rep1", settings)
    assert list(failed) == ["missing.png"]
    table = pd.read_excel(tmp_path / "out" / "traits.xlsx", sheet_name=None)
    assert list(table["N"].Repinfo) == ["p1"]
    assert list(table["Failed"].ImageID) == ["missing.png"]


def photo_with_line(backdrop):
    image = np.full((2000, 3000, 3), backdrop, np.uint8)
    image[100:150, 200:2800] = (40, 30, 200)
    image[150:1500, 1200:1800] = (60, 110, 160)
    return image


@pytest.mark.parametrize("backdrop", [(120, 60, 30), (210, 180, 60)])  # dark and light blue
def test_crop_finds_line_and_turns_upside_down_photos(backdrop):
    image = photo_with_line(backdrop)
    cropped = segment.crop_at_soil_line(image)
    assert np.array_equal(cropped, image[249:])
    upside_down = cv2.rotate(image, cv2.ROTATE_180)
    assert np.array_equal(segment.crop_at_soil_line(upside_down), cropped)
    assert np.array_equal(segment.crop_at_soil_line(upside_down, soil_row=1999 - 249), cropped)


def test_photo_without_line_is_rejected():
    image = np.full((2000, 3000, 3), (210, 180, 60), np.uint8)
    with pytest.raises(ValueError, match="no soil line"):
        segment.crop_at_soil_line(image)


def test_marker_diameter():
    image = np.full((2000, 3000, 3), (210, 180, 60), np.uint8)
    assert marker_diameter(image) is None
    cv2.circle(image, (2500, 1500), 200, (40, 110, 250), -1)
    assert marker_diameter(image) == pytest.approx(400, rel=0.01)
    cv2.rectangle(image, (100, 100), (1500, 400), (40, 110, 250), -1)  # larger but not round
    assert marker_diameter(image) == pytest.approx(400, rel=0.01)


@pytest.mark.parametrize("backdrop", [(120, 60, 30), (210, 180, 60), (90, 160, 60)])  # blue, cyan, green
def test_automatic_run_needs_no_settings(tmp_path, backdrop):
    import pandas as pd
    noise = np.random.default_rng(0).integers(-6, 7, (2000, 3000, 3))
    for name in ("a.png", "b.png"):
        image = photo_with_line(backdrop)
        cv2.circle(image, (2500, 1500), 200, (40, 110, 250), -1)
        cv2.imwrite(str(tmp_path / name), np.clip(image + noise, 0, 255).astype(np.uint8))
    pd.DataFrame({"plantid": ["p"], "genotype": ["g"], "photo1": ["a.png"], "photo2": ["b.png"]}).to_excel(
        tmp_path / "a.xlsx", sheet_name="rep1", index=False)
    assert not pipeline.run(tmp_path, tmp_path / "a.xlsx", tmp_path / "out", "rep1", pipeline.Settings())
    sheets = pd.read_excel(tmp_path / "out" / "traits.xlsx", sheet_name=None)
    assert sheets["Scale"].PxPerCm.to_numpy() == pytest.approx(80, rel=0.01)
    assert sheets["N"].NMaxWidth[0] == pytest.approx(600 / 80, rel=0.03)


def test_annotation_columns_are_found_by_name(tmp_path):
    import pandas as pd
    pd.DataFrame({"rows": [1, 1], "genotype": ["g", "g"], "ID": ["1-1", "1-2"], "Photo 1": ["a.JPG", None],
                  "Photo 2": ["b.JPG", None]}).to_excel(tmp_path / "a.xlsx", index=False)
    plants = pipeline.read_annotation(tmp_path / "a.xlsx", "rep1")  # only sheet is "Sheet1"
    assert plants.to_dict("records") == [
        {"plantid": "1-1", "genotype": "g", "photo1": "a.JPG", "photo2": "b.JPG"}]


def test_plants_sheet_combines_both_photos_trait_by_trait():
    import pandas as pd
    keys = ["Area", "Depth", "WPA"]
    plants = pd.DataFrame({"plantid": ["p"], "genotype": ["g"], "photo1": ["a"], "photo2": ["b"]})
    measured = {"a": dict(zip(keys, (4.0, 1.0, np.nan))), "b": dict(zip(keys, (2.0, 3.0, 5.0)))}
    row = pipeline.build_tables(plants, measured)["Plants"].iloc[0]
    assert (row.lgArea, row.smArea, row.lgDepth, row.smDepth) == (4, 2, 3, 1)
    assert np.isnan(row.lgWPA) and np.isnan(row.smWPA)
