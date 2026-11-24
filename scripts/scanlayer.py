"""Identify image-backed pages whose embedded text is entirely unpainted."""

import pymupdf


def invisible_scan_pages(document):
    pages = set()
    for page in document:
        if page.rotation or page.rect.is_empty:
            continue
        trace = page.get_texttrace()
        if not trace or any(span["type"] != 3 for span in trace):
            continue
        if any((pymupdf.Rect(image["bbox"]) & page.rect).get_area() >= page.rect.get_area() * 0.8
               for image in page.get_image_info()):
            pages.add(page.number + 1)
    return pages
