"""Per-frame image operations (pure NumPy/OpenCV, no pygame)."""

from __future__ import annotations

import cv2
import numpy as np


def mirror(frame: np.ndarray) -> np.ndarray:
    """Horizontal flip so the preview behaves like a mirror."""
    return cv2.flip(frame, 1)


def resize_to_width(frame: np.ndarray, width: int) -> np.ndarray:
    h, w = frame.shape[:2]
    if w == width:
        return frame
    height = max(1, round(h * width / w))
    interp = cv2.INTER_AREA if width < w else cv2.INTER_LINEAR
    return cv2.resize(frame, (width, height), interpolation=interp)


def brightness(frame: np.ndarray) -> float:
    """Mean luminance estimate (cheap: strided subsample)."""
    return float(frame[::8, ::8].mean())


def center_square_rect(width: int, height: int, fraction: float = 0.9) -> tuple[int, int, int]:
    """(x, y, side) of the centred square crop used for photographs."""
    side = int(min(width, height) * fraction)
    return ((width - side) // 2, (height - side) // 2, side)


def crop_photo(frame_rgb: np.ndarray, out_size: int, fraction: float = 0.9) -> np.ndarray:
    """Crop the centred square from a (mirrored) RGB frame and resize it."""
    h, w = frame_rgb.shape[:2]
    x, y, side = center_square_rect(w, h, fraction)
    square = frame_rgb[y:y + side, x:x + side]
    interp = cv2.INTER_AREA if side > out_size else cv2.INTER_CUBIC
    return np.ascontiguousarray(cv2.resize(square, (out_size, out_size), interpolation=interp))


def save_photo(photo_rgb: np.ndarray, path) -> bool:
    """Save an RGB photo as a high-quality JPEG (Pillow handles RGB natively)."""
    from PIL import Image

    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        Image.fromarray(np.ascontiguousarray(photo_rgb)).save(path, "JPEG", quality=93, optimize=True)
        return True
    except (OSError, ValueError):
        return False


def test_pattern(size: int = 720) -> np.ndarray:
    """A colourful generated image, used when no camera is available."""
    yy, xx = np.mgrid[0:size, 0:size].astype(np.float32) / size
    r = 0.5 + 0.5 * np.sin(6.0 * xx + 2.0 * yy)
    g = 0.5 + 0.5 * np.sin(5.0 * yy - 3.0 * xx + 1.3)
    b = 0.5 + 0.5 * np.cos(7.0 * (xx - 0.5) * (yy - 0.5) * 6 + 0.7)
    img = (np.dstack([r, g, b]) * 255).astype(np.uint8)
    # Add numbered-ish landmarks: concentric rings and a grid so pieces are distinguishable.
    c = size // 2
    for i, rad in enumerate(range(size // 10, size // 2, size // 10)):
        cv2.circle(img, (c, c), rad, (255, 255, 255) if i % 2 else (20, 20, 40), 6, cv2.LINE_AA)
    for k in range(1, 6):
        p = k * size // 6
        cv2.line(img, (p, 0), (p, size), (255, 255, 255), 1, cv2.LINE_AA)
        cv2.line(img, (0, p), (size, p), (255, 255, 255), 1, cv2.LINE_AA)
    cv2.putText(img, "GESTURE", (size // 9, int(size * 0.42)), cv2.FONT_HERSHEY_DUPLEX,
                size / 280, (255, 255, 255), max(2, size // 180), cv2.LINE_AA)
    cv2.putText(img, "PUZZLE", (size // 5, int(size * 0.66)), cv2.FONT_HERSHEY_DUPLEX,
                size / 280, (255, 255, 255), max(2, size // 180), cv2.LINE_AA)
    return img
