"""Image reading and writing. Images are BGR uint8 arrays, masks are boolean."""
from pathlib import Path

import cv2
import numpy as np

JPEG_QUALITY = 75  # MATLAB imwrite's default; segmentation results depend on it
EXTENSIONS = {".jpg", ".jpeg", ".png", ".tif", ".tiff"}


def read_image(path):
    """Read a colour image as stored, ignoring EXIF rotation (as MATLAB's imread does)."""
    image = cv2.imread(str(path), cv2.IMREAD_COLOR | cv2.IMREAD_IGNORE_ORIENTATION)
    if image is None:
        raise FileNotFoundError(f"cannot read image {path}")
    return image


def read_mask(path):
    """Read an already segmented black and white image."""
    mask = cv2.imread(str(path), cv2.IMREAD_GRAYSCALE | cv2.IMREAD_IGNORE_ORIENTATION)
    if mask is None:
        raise FileNotFoundError(f"cannot read image {path}")
    return mask > 127


def write_image(path, image, jpeg_quality=JPEG_QUALITY):
    if image.dtype == bool:
        image = image.view(np.uint8) * 255
    params = []
    if Path(path).suffix.lower() in {".jpg", ".jpeg"}:
        params = [cv2.IMWRITE_JPEG_QUALITY, jpeg_quality]
    if not cv2.imwrite(str(path), image, params):
        raise OSError(f"cannot write image {path}")


def jpeg_round_trip(image):
    """The image as it would be after saving it as JPEG and reading it back."""
    _, data = cv2.imencode(".jpg", image, [cv2.IMWRITE_JPEG_QUALITY, JPEG_QUALITY])
    return cv2.imdecode(data, cv2.IMREAD_COLOR)


def list_images(folder):
    return sorted(p for p in Path(folder).iterdir() if p.suffix.lower() in EXTENSIONS)
