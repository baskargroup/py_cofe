# py_cofe

Python version of COFE (Core rOot Feature Extraction). It measures root traits from
photos of excavated crop roots, two photos per plant.

## Install

    python3 -m venv .venv && . .venv/bin/activate
    pip install -e .            # add [manual] to click soil lines, [test] to run the tests

## Use

    cofe run PHOTOS OUTPUT --annotation plants.xlsx

Nothing needs tuning for a new set of photos, as long as they share one backdrop, the soil
line is painted red and the 5 cm orange cap is in view.

| Command | Does |
|---|---|
| `cofe run` | photos to traits in one step |
| `cofe crop` | only crops photos at the soil line |
| `cofe extract` | traits from cropped images (`--segmented`: from black and white masks) |

The annotation sheet needs the columns plantid (or ID), genotype, photo1 (between rows) and
photo2 (within row). Without those names, the first four columns are used in that order.
Rows missing any of them are skipped. `--rep` picks the sheet if there are several.

Results in `OUTPUT`:

- `traits.xlsx`: sheet `Plants` has one row per plant that combines both photos. Every trait is
  given as the larger (`lg`) and smaller (`sm`) of the two views, as in Zheng et al. 2020; both
  are empty if one view has no value. A plant needs both photos. Further sheets: `N` (photo 1), `W` (photo 2), `GM` (geometric mean), `Scale`
  (pixels per cm of every photo and where it came from) and `Failed`
- `calibration.json`: the fitted colour rule
- `segmented/`, `trimmed/`: root masks
- `qc/`: trimmed root with measured depths and angles drawn on it. Check these first.

The exit status is 1 if any photo failed.

### Segmentation

By default (`--preset auto`) one colour rule is fitted to 12 photos spread over the set and
used for all of them: the backdrop is the most common colour, the root is the brown to yellow
cluster away from it, and the cut lies where colours in between are rarest. Pass
`--calibration OUTPUT/calibration.json` to use the same rule for a later batch. It cannot
work on a brown or yellow backdrop, and says so.

The rules of the MATLAB version are available as `--preset 2023`, `2025`, `2025-woodruff` and
`2025-woodruff-rest`, for comparison with earlier results. The `woodruff` presets ignore the
left 500 columns, where a power strip was visible; change this with `--mask-left`.

Stray roots are then trimmed as published (Zheng et al. 2020, Supplemental Text S1): the mask
is blurred with a Gaussian of standard deviation 100 pixels and kept where it exceeds 0.25.
This also shortens thin root tips.

### Scale

The scale comes from the diameter of the orange cap in each photo (`--marker-cm`, default 5).
If the cap is missing, or its size is more than 10% off, the median of the sampled photos is
used. `--px-per-cm` overrides this. An error in the cap diameter carries over in full to every
length, and doubled to every area.

### Soil line

The painted line is detected and the photo is cropped 100 pixels below it. If the line is
in the bottom half, the photo is first rotated by 180 degrees. Use `--rotate` for sideways
photos and `--manual` for photos without a line.

## Compared with MATLAB COFE

With `--preset 2023 --px-per-cm 25`, results on `data2test` match MATLAB; `pytest` compares with MATLAB output in `../Cofe_v2/data2test` (or set `COFE_MATLAB`).
Crops and masks are identical. Traits are identical except convex area and solidity,
which differ by less than 0.005%.

Differences:

- If the MATLAB colour rule finds no line-shaped region, a second rule looks for red.
- Photos are compressed in memory after cropping, as MATLAB did by saving JPEGs. Traits
  depend on this. `--lossless` skips it, but results are then not comparable.
- Failed photos are listed instead of silently dropped.
- Depth lines in the QC pictures are drawn at the right height.

Behaviour kept from MATLAB so that numbers stay comparable:

- `AdjustDepth` never changed anything (it compared photo 1 with itself), so it is left out.
  The two views are not cropped to equal depth.
- `DAtMaxWidthZ` covers 0.5 cm above the widest row, not above and below.
- `BWidth` is in pixels, not cm.
- `CofMass` and the width profile start at the top of the image, not the top of the root.
- Angles need a root that fills the first 1000 rows; otherwise they are empty.
