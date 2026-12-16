"""Command line: cofe run | crop | extract | explore."""
import argparse
import logging
import sys
import time

from . import __version__, explorer, pipeline
from .imageio import list_images, read_image
from .segment import PRESETS


def _click_soil_lines(folder, rotate):
    """Ask the user to click the soil line in every photo."""
    import cv2
    import matplotlib.pyplot as plt

    rows = {}
    for path in list_images(folder):
        image = read_image(path)
        if rotate:
            image = cv2.rotate(image, cv2.ROTATE_90_CLOCKWISE)
        figure, axes = plt.subplots()
        axes.imshow(image[..., ::-1])
        axes.set_title(f"{path.name}: click on the soil line")
        clicks = plt.ginput(1, timeout=0)
        plt.close(figure)
        if clicks:
            rows[path.name] = max(int(clicks[0][1]), 0)
    return rows


def _parser():
    parser = argparse.ArgumentParser(prog="cofe", description="Root traits from photos of excavated roots.")
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    commands = parser.add_subparsers(dest="command", required=True)

    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("images", help="folder with the images")
    common.add_argument("output", help="folder for the results")
    common.add_argument("--workers", type=int, default=0, help="images processed at once (default: up to 8)")

    photo = argparse.ArgumentParser(add_help=False)
    photo.add_argument("--rotate", action="store_true", help="rotate photos 90 degrees clockwise first")
    photo.add_argument("--manual", action="store_true",
                       help="click the soil line instead of detecting the red line (needs matplotlib)")

    traits = argparse.ArgumentParser(add_help=False)
    traits.add_argument("--annotation", required=True, help="xlsx with plantid, genotype, photo1, photo2")
    traits.add_argument("--rep", default="rep1", help="sheet of the annotation file (default: rep1)")
    traits.add_argument("--px-per-cm", type=float,
                        help="image scale (default: measured from the orange marker in each photo)")
    traits.add_argument("--marker-cm", type=float, default=5.0,
                        help="diameter of the orange marker (default: %(default)s)")
    traits.add_argument("--preset", choices=[pipeline.AUTO, *PRESETS], default=pipeline.AUTO,
                        help="segmentation colour rule; auto fits one to the photos (default: %(default)s)")
    traits.add_argument("--calibration", help="reuse the calibration.json of an earlier run")
    traits.add_argument("--mask-left", type=int, help="ignore this many left columns (default: from the preset)")
    traits.add_argument("--no-images", action="store_true", help="write only the trait table")

    run = commands.add_parser("run", parents=[common, photo, traits], help="photos to traits")
    run.add_argument("--lossless", action="store_true",
                     help="skip the JPEG compression MATLAB COFE applied after cropping "
                          "(cleaner, but traits are not comparable with earlier results)")
    commands.add_parser("crop", parents=[common, photo], help="only crop photos at the soil line")
    extract = commands.add_parser("extract", parents=[common, traits], help="traits from cropped images")
    extract.add_argument("--segmented", action="store_true", help="the images are black and white root masks")
    explore = commands.add_parser("explore", help="one web page to explore the results of a run")
    explore.add_argument("images", help="folder with the photos")
    explore.add_argument("output", help="results folder of cofe run; explorer.html is written there")
    explore.add_argument("--title", default="Root traits", help="title of the page")
    explore.add_argument("--rotate", action="store_true", help="if cofe run was used with --rotate")
    explore.add_argument("--marker-cm", type=float, default=5.0, help="the value used with cofe run")
    explore.add_argument("--workers", type=int, default=0, help="images processed at once (default: up to 8)")
    return parser


def main(argv=None):
    args = _parser().parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    start = time.perf_counter()

    settings = pipeline.Settings(
        px_per_cm=getattr(args, "px_per_cm", None),
        marker_cm=getattr(args, "marker_cm", 5.0),
        preset=getattr(args, "preset", pipeline.AUTO),
        calibration=getattr(args, "calibration", None),
        mask_left=getattr(args, "mask_left", None),
        rotate=getattr(args, "rotate", False),
        lossless=getattr(args, "lossless", False),
        save_images=not getattr(args, "no_images", False),
        workers=args.workers,
    )
    soil_rows = _click_soil_lines(args.images, args.rotate) if getattr(args, "manual", False) else None

    if args.command == "explore":
        explorer.build(args.images, args.output, args.title, settings)
        return 0
    if args.command == "crop":
        failed = pipeline.crop_folder(args.images, args.output, settings, soil_rows)
    elif args.command == "run":
        failed = pipeline.run(args.images, args.annotation, args.output, args.rep, settings, soil_rows)
    else:
        failed = pipeline.extract(args.images, args.annotation, args.output, args.rep, settings, args.segmented)
    logging.info("done in %.1f s", time.perf_counter() - start)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
