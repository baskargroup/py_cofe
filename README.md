# py_cofe

**Core Root Feature Extraction in Python.** `py_cofe` measures root traits from photos of
excavated crop roots, two photos per plant. One command takes a folder of photos to a
spreadsheet with one row per plant.

![Python 3.10 to 3.14](https://img.shields.io/badge/python-3.10%20to%203.14-0072B2)
![License: MIT](https://img.shields.io/badge/license-MIT-009E73)

![Workflow: photo, crop at soil line, segment, trim, measure, one row per plant](docs/figures/workflow.png)

It is the Python version of [COFE for MATLAB](https://github.com/znjubery/Cofe), described in
[Zheng et al. 2020](https://doi.org/10.1104/pp.19.00752). It needs no MATLAB and reproduces the
MATLAB results ([details](#agreement-with-matlab-cofe)). New in this version:

- the segmentation adapts to each set of photos, so there is no threshold to tune
- the scale is read from the orange cap in each photo
- about 1 second per plant on 8 CPU threads (274 plants, 548 photos of 17 megapixels: 5 minutes)

**Contents:** [Requirements](#requirements) · [Installation](#installation) ·
[Quick start](#quick-start) · [Taking the photos](#taking-the-photos) ·
[Annotation file](#annotation-file) · [Results](#results) · [Sharing results](#sharing-results) · [Traits](#traits) ·
[Commands and options](#commands-and-options) · [How it works](#how-it-works) ·
[Troubleshooting](#troubleshooting) · [Agreement with MATLAB COFE](#agreement-with-matlab-cofe) ·
[Development](#development) · [Citation](#citation) · [License](#license)

## Requirements

| Software | Oldest version | Newest version tested |
|---|---|---|
| Python | 3.10 | 3.14 |
| NumPy | 1.26 | 2.5 |
| OpenCV (`opencv-python-headless`) | 4.8 | 5.1 |
| pandas | 2.0 | 3.1 |
| openpyxl | 3.1 | 3.1 |
| Matplotlib, only for `--manual` and the README figures | | 3.10 |

`pip` installs the packages. Both ends of the range pass the tests on Linux. Windows and macOS
have not been tested. No MATLAB and no graphics card are needed. With 8 photos of 17 megapixels
at a time it uses about 2.5 GB of memory; `--workers` lowers this.

## Installation

```bash
git clone git@github.com:znjubery/py_cofe.git
cd py_cofe
python3 -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install .
cofe --version
```

For `--manual`, install with `pip install ".[manual]"`.

## Quick start

The repository contains sample photos, so this works right away:

```bash
cofe run data2test/sampleinput/sample_photo_jpeg results/example \
    --annotation data2test/sampleinput/sample_annotation.xlsx
```

`results/example/traits.xlsx` then starts like this (3 of the 27 traits):

| Genotype | Repinfo | lgDepth | smDepth | lgArea | smArea | lgMaxWidth | smMaxWidth |
|---|---|---|---|---|---|---|---|
| NC358@ | 17-1464-rep1-1 | 19.8 | 18.6 | 245.5 | 191.9 | 22.0 | 16.8 |
| H91@ | 17-1373-rep1-1 | 22.8 | 21.9 | 345.5 | 343.6 | 28.7 | 27.8 |

For your own photos:

1. Take two photos of every root as shown [below](#taking-the-photos) and put them in one folder.
2. List them in an [annotation file](#annotation-file).
3. Measure the orange cap with a ruler.
4. Run `cofe run PHOTOS RESULTS --annotation plants.xlsx --marker-cm 5.0`
5. Look through `RESULTS/qc/` before using the numbers.

## Taking the photos

![What a photo needs: red soil line, plain cloth, root, label, orange cap](docs/figures/photo_guide.png)

- Photograph each root twice: between the rows, then turned by 90 degrees (within the row).
- Keep the backdrop and lighting the same for the whole set. Any plain colour works except brown
  and yellow, which are too close to the root.
- Paint or tape the soil line red, across at least a quarter of the photo.
- Lay the orange cap flat, at the same distance from the camera as the root.
- Keep the label clear of the root.

A photo taken upside down, with the soil line in the bottom half, is rotated automatically.

## Annotation file

An `.xlsx` file with one row per plant:

| plantid | genotype | photo1 | photo2 |
|---|---|---|---|
| 17-1464-rep1-1 | NC358@ | IMG_2387.JPG | IMG_2388.JPG |
| 17-1373-rep1-1 | H91@ | IMG_2389.JPG | IMG_2390.JPG |

`photo1` is the view between rows, `photo2` the view within the row. Capitals, spaces and extra
columns do not matter, and `ID` is accepted for `plantid`. Without these names, the first four
columns are used in this order. Rows with a missing entry are skipped. If the file has several
sheets, choose one with `--rep`, for example `--rep rep2`.

## Results

| File | Content |
|---|---|
| `traits.xlsx` | all traits, see below |
| `qc/` | one check picture per photo: trimmed root with depths and angles drawn on it |
| `segmented/`, `trimmed/` | root masks before and after trimming |
| `calibration.json` | the fitted colour rule, to reuse with `--calibration` |

Sheets in `traits.xlsx`:

| Sheet | Content |
|---|---|
| `Plants` | one row per plant, combining both photos: every trait as the larger (`lg`) and smaller (`sm`) of the two views, as in Zheng et al. 2020 |
| `N`, `W` | photo 1 and photo 2 separately |
| `GM` | geometric mean of the two views, for size traits |
| `Scale` | pixels per cm of every photo, and where the value came from |
| `Failed` | photos that could not be measured, and why |

A plant needs both photos. In `Plants`, a trait is empty if either view has no value for it.

## Sharing results

```bash
cofe explore PHOTOS RESULTS --title "Maize roots, 2026"
```

writes `RESULTS/explorer.html`, a single file that opens in any browser without internet or
installation. It shows both photos of every plant with the measured root, the trimmed roots and the
main traits drawn on them, next to charts by genotype and the full trait table. It contains reduced
photos of all plants, about 0.2 MB per plant. Use the same `--rotate` and `--marker-cm` as in
`cofe run`, and do not use `--no-images` there.

## Traits

![Traits drawn on a trimmed root, and the adjusted depth](docs/figures/traits.png)

| Trait | Meaning | Unit |
|---|---|---|
| `Depth` | from the top to the bottom of the root | cm |
| `Area` | root pixels | cm² |
| `ConArea` | convex hull | cm² |
| `Solidity` | `Area` / `ConArea` | |
| `CofMass`, `RCofMass` | depth of the centre of mass; the same relative to `Depth` | cm, ratio |
| `MedWidth`, `MeanWidth`, `ModeWidth`, `MaxWidth` | median, mean, most common and largest width over all rows | cm |
| `LofMaxWidth`, `RelLofMaxWidth` | depth of the widest row; the same relative to `Depth` | cm, ratio |
| `DAtMaxWidthL`, `DAtMaxWidthZ` | share of root pixels in the widest row; mean over the 0.5 cm above it | ratio |
| `WPA` | width profile angle, from how the width grows below the soil line | degrees |
| `PWPA` | as `WPA`, without subtracting the width at the soil line | degrees |
| `La`, `Ra` | angle of the left and right outline. `La` is negative | degrees |
| `BWidth` | width at the soil line | **pixels** |
| `ADepth_01` to `ADepth_08` | adjusted depth: deepest row, below the widest, where root pixels exceed 10% to 80% of `MaxWidth` | cm |

Zheng et al. recommend choosing the adjusted depth cutoff anew for each project, for example the
one with the highest heritability.

## Commands and options

| Command | Use |
|---|---|
| `cofe run PHOTOS RESULTS` | photos to traits |
| `cofe crop PHOTOS CROPPED` | only crop at the soil line |
| `cofe explore PHOTOS RESULTS` | one web page to explore and share the results of `cofe run`, see [below](#sharing-results) |
| `cofe extract CROPPED RESULTS` | traits from cropped photos, or with `--segmented` from black and white masks |

Options of `run` and `extract`:

| Option | Meaning |
|---|---|
| `--annotation FILE` | annotation file (required) |
| `--rep NAME` | sheet of the annotation file. Default `rep1` |
| `--marker-cm CM` | diameter of the orange cap. Default 5 |
| `--px-per-cm N` | fixed scale instead of the cap |
| `--calibration FILE` | reuse the `calibration.json` of an earlier run |
| `--preset NAME` | a fixed MATLAB colour rule (`2023`, `2025`, `2025-woodruff`, `2025-woodruff-rest`) instead of `auto` |
| `--mask-left N` | ignore the left N columns, for example to hide a cable |
| `--no-images` | write only the tables |
| `--workers N` | photos processed at once. Default: up to 8 |

Options of `run` and `crop`: `--rotate` turns sideways photos 90 degrees clockwise, `--manual`
lets you click the soil line. `cofe run --help` lists everything.

The exit status is 0 if every photo worked and 1 if some failed.

## How it works

1. **Crop.** The red soil line is detected and the photo is cut 100 pixels below it.
2. **Segment.** One colour rule is fitted to up to 12 photos spread over the set, then used for
   all of them so that plants stay comparable. The backdrop is the most common colour, the root
   the brown to yellow colours away from it. The cut lies where colours in between are rarest.
   The largest connected region is the root.
3. **Trim.** Stray roots are removed as published: the mask is blurred with a Gaussian of standard
   deviation 100 pixels and kept where the result exceeds 0.25. This also shortens thin root tips,
   so `Depth` is less than the length of the longest root.
4. **Measure.** Traits are computed row by row from the trimmed mask.
5. **Scale.** The cap's diameter gives the pixels per cm of each photo. If the cap is missing, or
   its size is more than 10% off, the median of the sampled photos is used.

![Fitting the colour rule and reading the scale](docs/figures/calibration.png)

## Troubleshooting

| Message or problem | What to do |
|---|---|
| `no soil line found` | Use `--manual`, or crop the photos yourself and use `cofe extract` |
| `automatic calibration found no root colours`, `backdrop and root colours are too similar` | The backdrop does not stand out from the root. Try a `--preset` |
| `no orange marker found` | Give the scale with `--px-per-cm` |
| `nothing left after segmentation`, `root is far below the soil line` | Look at the photo and at `segmented/` |
| Angles are empty | The root does not fill the first 1000 pixel rows below the cut, or its outline does not widen enough |
| All lengths are off by the same factor | Check `--marker-cm`. A 4% error in the cap gives 4% in lengths and 8% in areas |

## Agreement with MATLAB COFE

With the MATLAB settings (`--preset 2023 --px-per-cm 25`), compared with MATLAB output on the
photos in `data2test`:

| Stage | Result |
|---|---|
| Cropped photos (8) | identical pixels |
| Segmented and trimmed masks (4 each) | identical pixels |
| Traits | identical; `ConArea` and `Solidity` within 0.003% |

**Do not mix automatic results with older MATLAB results.** The automatic masks include pale and
thin roots that the fixed rules missed. In 8 photos they were 14 to 30% larger. Rerun the older
photos instead.

<details>
<summary>Differences from MATLAB COFE, and behaviour kept on purpose</summary>

Changed:

- If the MATLAB rule finds no line-shaped region, a second rule looks for the red soil line.
- MATLAB saved cropped photos as JPEG before segmenting them, which affects the traits. This is
  reproduced in memory. `cofe run --lossless` skips it.
- Failed photos are listed instead of silently dropped.
- Depth lines in the check pictures are drawn at the right height.

Kept, so that numbers stay comparable:

- `AdjustDepth` never changed anything (it compared photo 1 with itself), so it is left out. The
  two views are not cropped to equal depth.
- `DAtMaxWidthZ` covers 0.5 cm above the widest row, not above and below.
- `BWidth` is in pixels.
- `CofMass` and the width profile start at the top of the cropped photo, not the top of the root.

</details>

## Development

```bash
pip install -e ".[test,manual]"
pytest                         # includes the comparison with MATLAB
python docs/make_figures.py    # redraws the figures above
```

| Path | Content |
|---|---|
| `src/py_cofe/` | `segment.py` soil line and masks, `calibrate.py` colour rule and scale, `color.py` fast colour lookup, `traits.py` trimming and traits, `pipeline.py` batch processing and tables, `qc.py` check pictures, `explorer.py` and `explorer.html` web page, `cli.py` commands |
| `tests/` | tests on synthetic shapes, and against MATLAB output |
| `data2test/` | sample photos, annotation and MATLAB output |
| `docs/` | figures and the script that draws them |

## Citation

If you use this software, please cite:

> Zheng Z, Hey S, Jubery T, Liu H, Yang Y, Coffey L, Miao C, Sigmon B, Schnable JC, Hochholdinger F,
> Ganapathysubramanian B, Schnable PS (2020) Shared Genetic Control of Root System Architecture
> between *Zea mays* and *Sorghum bicolor*. *Plant Physiology* 182(2): 977–991.
> https://doi.org/10.1104/pp.19.00752

The trimming and the COFE protocol are described in its Supplemental Text S1. The article is free
to read at the link; it is not included here because its copyright belongs to the American Society
of Plant Biologists.

## Credits

Developed by Zaki Jubery in the Ganapathysubramanian group, Iowa State University. The original
[MATLAB COFE](https://github.com/znjubery/Cofe) is by the same authors.

## License

[MIT](LICENSE), © 2018–2026 Zaki Jubery and Baskar Ganapathysubramanian.
