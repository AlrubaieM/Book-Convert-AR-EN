"""Learn per-font glyph readings from OCR votes, and apply them to native lines.

A PDF font sometimes maps a glyph to the wrong character (or to U+FFFD). The glyph id
is still the same shape everywhere in the book, so one correct reading fixes every
occurrence. Native words are matched with OCR words by position; when they differ and a
single glyph (or an unreadable glyph together with its neighbour) explains the
difference, that glyph id receives a vote. A reading is adopted only when it wins a
clear majority of all observations of that glyph id, so OCR noise on one word cannot
change the text. Diacritics are compared out and are never altered.
"""

from __future__ import annotations

from collections import Counter, defaultdict
from copy import deepcopy
import re
import unicodedata as ud

UNREADABLE = re.compile(r"�|\(cid:\d+\)|[-]")
DIGITS = str.maketrans("\u0660\u0661\u0662\u0663\u0664\u0665\u0666\u0667\u0668\u0669\u06f0\u06f1\u06f2\u06f3\u06f4\u06f5\u06f6\u06f7\u06f8\u06f9", "01234567890123456789")
CONTROLS = re.compile("[­؜​-‏‪-‮⁠⁦-⁩﻿]")
# Short vowels, tanween, shadda, sukun and Quranic marks; hamza and madda stay (they are letters' parts).
HARAKAT = re.compile("[\u064b-\u0652\u0656-\u065f\u0670\u06d6-\u06ed\u08d3-\u08ff]")
ALLOWED = re.compile(r"[ء-غف-يٱ-ۓ٠-٩۰-۹0-9A-Za-z.,،؛:؟!()\[\]«»\"'/\-–]{0,3}")


def presentation(text: str) -> str:
    return "".join(ud.normalize("NFKC", c) if (0xFB50 <= ord(c) <= 0xFDFF or 0xFE70 <= ord(c) <= 0xFEFC)
                   and not (0xFDF0 <= ord(c) <= 0xFDFD and ord(c) != 0xFDF2) else c for c in text)


def key(text: str) -> str:
    """Comparison form: no marks, no tatweel, Western digits, same quotes and commas."""
    text = presentation(CONTROLS.sub("", text)).translate(DIGITS)
    text = HARAKAT.sub("", ud.normalize("NFC", text))
    text = text.replace("ـ", "").replace("ک", "ك").replace("ی", "ي").replace("ھ", "ه")
    return ud.normalize("NFC", text.replace("“", '"').replace("”", '"').replace("«", '"').replace("»", '"'))


