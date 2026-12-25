"""Keep only the shared screen: drop meeting-app chrome, chat, webcam tiles and taskbar."""
import numpy as np
from PIL import Image


def _longest_run(flags, max_gap):
    best, start, last = (0, 0), None, None
    for i in np.flatnonzero(flags):
        if start is None or i - last > max_gap:
            start = i
        last = i
        if last + 1 - start > best[1] - best[0]:
            best = (start, last + 1)
    return best


def shared_screen(image):
    """Box of the large light area (slide or chart), or None when there is no clear one."""
    light = np.asarray(image.convert("L")) > 200
    height, width = light.shape
    top, bottom = _longest_run(light.mean(axis=1) > 0.35, max_gap=height // 40)
    if bottom - top < height * 0.3:
        return None
    left, right = _longest_run(light[top:bottom].mean(axis=0) > 0.5, max_gap=width // 40)
    if right - left < width * 0.4 or (right - left) * (bottom - top) > 0.9 * width * height:
        return None
    return int(left), int(top), int(right), int(bottom)


def crop_to_shared_screen(path):
    """Crop the frame file in place. Frames without a clear light area stay whole."""
    with Image.open(path) as image:
        box = shared_screen(image)
        if box:
            image.crop(box).save(path, quality=92)
    return box
