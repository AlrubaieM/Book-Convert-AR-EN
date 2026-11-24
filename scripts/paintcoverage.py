"""Conservative paint bounds for PDF text visibility checks."""

import math

import pymupdf


def disconnected_stroke_boxes(drawing):
    """Return local bounds when a path consists of separate straight strokes."""
    items = drawing.get("items", [])
    width = drawing.get("width")
    if len(items) < 2 or not isinstance(width, (int, float)) or not math.isfinite(width):
        return None
    if any(item[0] != "l" for item in items):
        return None
    if any(first[2].distance_to(second[1]) <= 0.001 for first, second in zip(items, items[1:])):
        return None
    if any(a.x != b.x and a.y != b.y for _, a, b in items):
        return None
    # Each disconnected single-line subpath has zero fill area. Enlarge the
    # actual strokes for caps, hairlines and rasterization before ruling out an overlap.
    pad = max(2 * width, 1)
    return [pymupdf.Rect(min(a.x, b.x) - pad, min(a.y, b.y) - pad,
                         max(a.x, b.x) + pad, max(a.y, b.y) + pad)
            for _, a, b in items]
