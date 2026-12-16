"""Draw the README figures from the sample photos of the MATLAB version.

    python docs/make_figures.py

Needs matplotlib.
"""
from pathlib import Path

import cv2
import matplotlib as mpl
import matplotlib.pyplot as plt
import numpy as np
from matplotlib.patches import FancyArrowPatch

from py_cofe.calibrate import ColorRule, fit_color_rule, marker_diameter
from py_cofe.color import rgb_to_lab
from py_cofe.imageio import jpeg_round_trip, read_image
from py_cofe.pipeline import measure
from py_cofe.segment import Preset, crop_at_soil_line, segment_root
from py_cofe.traits import ANGLE_ROWS

OUTPUT = Path(__file__).parent / "figures"
PHOTOS = Path(__file__).parents[1] / "data2test" / "sampleinput" / "sample_photo_jpeg"
PAIR = ("IMG_2387.JPG", "IMG_2388.JPG")
SAMPLE = [f"IMG_{n}.JPG" for n in range(2387, 2395)]
BLUE, SKY, GREEN, RED, ORANGE, PURPLE = "#0072B2", "#56B4E9", "#009E73", "#D55E00", "#E69F00", "#CC79A7"

mpl.rcParams.update({
    "font.family": "serif", "font.serif": ["DejaVu Serif"], "mathtext.fontset": "dejavuserif",
    "font.size": 8, "axes.titlesize": 9, "axes.titleweight": "bold", "axes.labelsize": 8.5,
    "legend.frameon": False, "axes.spines.top": False, "axes.spines.right": False,
    "savefig.dpi": 200, "savefig.bbox": "tight", "savefig.pad_inches": 0.05,
})


def show(ax, image):
    """Draw a BGR photo or a mask in full-size pixel coordinates."""
    height, width = image.shape[:2]
    if image.dtype == bool:
        image = cv2.cvtColor(image.view(np.uint8) * 255, cv2.COLOR_GRAY2BGR)
    small = cv2.resize(image, (1200, round(1200 * height / width)), interpolation=cv2.INTER_AREA)
    ax.imshow(small[..., ::-1], extent=(0, width, height, 0))
    ax.set(xlim=(0, width), ylim=(height, 0), xticks=[], yticks=[])
    for spine in ax.spines.values():
        spine.set_visible(False)


def draw_angles(ax, traits, soil_edges, **style):
    for x, angle, side in ((soil_edges[0], -traits["La"], -1), (soil_edges[1], 90 - traits["Ra"], 1)):
        ax.plot([x, x + side * ANGLE_ROWS / np.tan(np.radians(angle))], [0, ANGLE_ROWS], **style)


def note(ax, text, xy, xytext, color):
    ax.annotate(text, xy, xytext, color="white", fontsize=8, ha="center", va="center",
                bbox={"boxstyle": "round,pad=0.35", "fc": color, "ec": "none"},
                arrowprops={"arrowstyle": "-|>", "color": color, "lw": 1.6})


def photo_guide(photo):
    figure, ax = plt.subplots(figsize=(6.4, 3.7))
    show(ax, photo)
    note(ax, "Painted red soil line", (1700, 230), (900, 620), RED)
    note(ax, "Root, hanging down", (2300, 1750), (1150, 2350), GREEN)
    note(ax, "Plain blue or green cloth", (3550, 1050), (4350, 800), BLUE)
    note(ax, "Label, not touching a root", (4020, 1560), (3950, 1890), PURPLE)
    note(ax, "Orange cap, 5 cm wide", (4420, 2420), (3400, 2750), "#8A5A00")
    figure.savefig(OUTPUT / "photo_guide.png")


def workflow(photos, crops, masks, results):
    figure, axes = plt.subplots(2, 5, figsize=(11, 2.65), gridspec_kw={"wspace": 0.16, "hspace": 0.02})
    titles = ("1  Photo", "2  Crop at soil line", "3  Segment", "4  Trim stray roots", "5  Measure")
    for row, (name, photo, crop, mask, result) in enumerate(zip(PAIR, photos, crops, masks, results)):
        traits, trimmed, profile, soil_edges = result
        for ax, image in zip(axes[row], (photo, crop, mask, trimmed, trimmed)):
            show(ax, image)
            ax.set_anchor("N")
        axes[row, 0].set_ylabel(f"photo {row + 1}", fontsize=8.5)
        measured = axes[row, 4]
        measured.axhline(profile.max_width_row, color=ORANGE, lw=1.4)
        measured.axhline(profile.bottom, color=SKY, lw=1.4)
        draw_angles(measured, traits, soil_edges, color=GREEN, lw=1.8)
    for ax, title in zip(axes[0], titles):
        ax.set_title(title)
    figure.canvas.draw()
    for row in axes:
        for left, right in zip(row[:-1], row[1:]):
            a, b = left.get_position(), right.get_position()
            y = (b.y0 + b.y1) / 2
            figure.add_artist(FancyArrowPatch((a.x1 + 0.002, y), (b.x0 - 0.002, y), arrowstyle="-|>",
                                              mutation_scale=11, color="black", lw=1.2,
                                              transform=figure.transFigure))
    n, w = results[0][0], results[1][0]
    figure.text(0.51, 0.07, "6  One row per plant:   " + "    ".join(
        f"{label} {max(n[key], w[key]):.1f} / {min(n[key], w[key]):.1f} {unit}"
        for key, label, unit in (("Depth", "depth", "cm"), ("MaxWidth", "max width", "cm"),
                                 ("Area", "area", "cm²"))) + "    (larger / smaller view)",
        ha="center", va="top", fontsize=9, bbox={"boxstyle": "round,pad=0.5", "fc": "#EEF4F8", "ec": BLUE})
    figure.savefig(OUTPUT / "workflow.png")


def trait_guide(result, scale):
    traits, trimmed, profile, soil_edges = result
    height = profile.bottom + 250
    figure, (ax, side) = plt.subplots(1, 2, figsize=(8.6, 3.6), sharey=True,
                                      gridspec_kw={"width_ratios": [1.7, 1], "wspace": 0.28})
    columns = np.flatnonzero(trimmed.any(axis=0))
    x0, x1 = columns[0] - 900, columns[-1] + 900
    show(ax, ~trimmed)
    ax.images[0].set_alpha(0.45)
    rows = np.flatnonzero(profile.filled)
    outline = np.concatenate([np.column_stack((profile.first[rows], rows)),
                              np.column_stack((profile.last[rows], rows))]).astype(np.int32)
    hull = cv2.convexHull(outline)[:, 0]
    ax.plot(*np.vstack([hull, hull[:1]]).T, color=PURPLE, lw=1.4, ls="--", label="ConArea (convex hull)")
    widest = int(round(profile.max_width_row)) - 1
    ax.annotate("", (profile.first[widest], widest), (profile.last[widest], widest),
                arrowprops={"arrowstyle": "<->", "color": RED, "lw": 1.8, "shrinkA": 0, "shrinkB": 0})
    ax.plot([], [], color=RED, lw=1.8, label="MaxWidth, at depth LofMaxWidth")
    ax.annotate("", (x0 + 250, profile.top), (x0 + 250, profile.bottom),
                arrowprops={"arrowstyle": "<->", "color": BLUE, "lw": 1.8, "shrinkA": 0, "shrinkB": 0})
    ax.plot([], [], color=BLUE, lw=1.8, label="Depth")
    draw_angles(ax, traits, soil_edges, color=GREEN, lw=1.8)
    ax.plot([], [], color=GREEN, lw=1.8, label="La, Ra (root angles)")
    centre_x = np.flatnonzero(trimmed)
    ax.plot((centre_x % trimmed.shape[1]).mean(), traits["CofMass"] * scale, "o", color=ORANGE, ms=7,
            mec="black", ls="none", label="CofMass (centre of mass)")
    ax.set(xlim=(x0, x1), ylim=(height, -60), title="Traits on the trimmed root")
    ax.legend(loc="upper center", bbox_to_anchor=(0.5, 0.0), ncol=2, fontsize=7.5, handlelength=1.8)

    depth = np.arange(1, profile.depth + 1)
    side.plot(profile.pixels / profile.max_width, depth, color=BLUE, lw=0.8)
    for cutoff, name in ((0.2, "ADepth_02"), (0.5, "ADepth_05"), (0.8, "ADepth_08")):
        if not np.isnan(traits[name]):
            row = traits[name] * scale
            side.plot([cutoff, cutoff], [profile.max_width_row, row], color="black", lw=0.8, ls=":")
            side.plot(cutoff, row, "o", color=ORANGE, mec="black", ms=6)
            side.text(cutoff + 0.04, row + 30, name, fontsize=7.5, va="top",
                      bbox={"fc": "white", "ec": "none", "alpha": 0.8, "pad": 0.5})
    side.axhline(profile.max_width_row, color=RED, lw=1.2)
    side.text(0.03, profile.max_width_row - 25, "widest row", color=RED, fontsize=7.5)
    ticks = np.arange(0, height / scale, 5)
    side.set_yticks(ticks * scale, [f"{t:.0f}" for t in ticks])
    side.tick_params(labelleft=True)
    # ax keeps square pixels, so give side the same height to line the depths up
    figure.canvas.draw()
    box, beside = ax.get_position(), side.get_position()
    side.set_position([beside.x0, box.y0, beside.width, box.height])
    side.set(xlim=(0, 1.15), xlabel="Root pixels in row / MaxWidth", ylabel="Depth (cm)", title="Adjusted depth")
    figure.savefig(OUTPUT / "traits.png")


def calibration(photo, crops, rule):
    figure, (left, middle, right) = plt.subplots(1, 3, figsize=(10, 2.9),
                                                 gridspec_kw={"width_ratios": [1, 1.15, 1], "wspace": 0.35})
    pixels = np.concatenate([crop[::4, ::4].reshape(-1, 3) for crop in crops])
    _, a, b = rgb_to_lab(pixels[:, 2], pixels[:, 1], pixels[:, 0])
    left.hist2d(a, b, bins=160, range=[[-30, 60], [-30, 60]], norm=mpl.colors.LogNorm(), cmap="cividis")
    direction = np.subtract(rule.root, rule.backdrop) / np.hypot(*np.subtract(rule.root, rule.backdrop))
    cut = np.add(rule.backdrop, rule.cut * direction)
    normal = np.array([-direction[1], direction[0]])
    left.plot(*np.column_stack([cut - 60 * normal, cut + 60 * normal]), color=RED, lw=1.8)
    for (x, y), text, offset in ((rule.backdrop, "backdrop", (-27, -22)), (rule.root, "root", (22, 1))):
        left.plot(x, y, "o", color="white", mec="black", ms=6)
        left.annotate(text, (x, y), offset, fontsize=8, arrowprops={"arrowstyle": "-", "lw": 0.8})
    left.set(xlim=(-30, 60), ylim=(-30, 60), xlabel="a* (green to red)", ylabel="b* (blue to yellow)",
             title="Colours in the photos")

    position = ColorRule(rule.backdrop, rule.root, 0).position(a, b)
    middle.hist(position[a < 35], bins=np.arange(-12, 50, 0.5), color=SKY)
    middle.axvline(rule.cut, color=RED, lw=1.8)
    middle.text(rule.cut + 1, 0.97, "cut", color=RED, transform=middle.get_xaxis_transform(), va="top")
    middle.set(yscale="log", xlabel="Distance from backdrop towards root", ylabel="Pixels", title="Segmentation rule")

    diameter = marker_diameter(photo)
    show(right, photo)
    right.set(xlim=(4000, 4850), ylim=(2700, 1850), title="Scale from the orange cap")
    red, green, blue = (photo[1850:2700, 4000:4850, i] for i in (2, 1, 0))
    _, a, b = rgb_to_lab(red, green, blue)
    rows, cols = np.nonzero((a > 35) & (b > 35))
    x, y = 4000 + cols.mean(), 1850 + rows.mean()
    right.annotate("", (x - diameter / 2, y), (x + diameter / 2, y),
                   arrowprops={"arrowstyle": "<->", "color": "black", "lw": 1.8, "shrinkA": 0, "shrinkB": 0})
    right.text(x, y - 30, f"{diameter:.0f} px = 5 cm", ha="center", va="bottom", fontsize=8.5)
    right.text(x, 2660, f"{diameter / 5:.1f} px per cm", ha="center", fontsize=8.5)
    figure.savefig(OUTPUT / "calibration.png")


def main():
    OUTPUT.mkdir(exist_ok=True)
    photos = {name: read_image(PHOTOS / name) for name in SAMPLE}
    crops = {name: jpeg_round_trip(crop_at_soil_line(photo)) for name, photo in photos.items()}
    rule = fit_color_rule(crops.values())
    masks = [segment_root(crops[name], Preset(rule)) for name in PAIR]
    scales = [marker_diameter(photos[name]) / 5 for name in PAIR]
    results = [measure(mask, scale) for mask, scale in zip(masks, scales)]
    photo_guide(photos[PAIR[0]])
    workflow([photos[n] for n in PAIR], [crops[n] for n in PAIR], masks, results)
    trait_guide(results[0], scales[0])
    calibration(photos[PAIR[0]], list(crops.values()), rule)


if __name__ == "__main__":
    main()
