"""Markdown text helpers: minimal escaping, v17 normalisations and anchors."""

from __future__ import annotations

import json
import re
import unicodedata as ud

FOOTNOTE_REF = re.compile(r"\[\^[A-Za-z0-9_.-]+\]")
CONTROLS = re.compile("[­؜​-‏‪-‮⁠⁦-⁩﻿]")
TATWEEL = re.compile("(?<=[ء-غف-يً-ْ])ـ+(?=[ء-غف-ي])")
DIGITS = str.maketrans("٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹", "01234567890123456789")
OCR_OPEN, OCR_CLOSE, GAP = "⟦OCR⟧", "⟦/OCR⟧", "⟦?⟧"
TR_OPEN, TR_CLOSE = "⟦TRANSCRIBED⟧", "⟦/TRANSCRIBED⟧"


def _normalize_base(text: str) -> str:
    """NFC, no bidi controls, Western digits, no decorative tatweel, single spaces."""
    text = CONTROLS.sub("", text).translate(DIGITS)
    text = TATWEEL.sub("", ud.normalize("NFC", text))
    text = re.sub("ـ{2,}", "ـ", text)  # a stretched abbreviation kashida («بـــ») keeps one tatweel
    return re.sub(r"[ \t ]+", " ", text).strip()


# Justified text sometimes leaves a word's last letter a space away («القانو ن», «تكو ن», «العقو د»). A one-letter
# word that can only end a word (ن ة د ر ز ذ ى ي ء ئ ؤ) is never a word of its own, so the letter is put back.
# A list marker («ي)», «ن-», «د.» for «دكتور») is followed by punctuation and is left alone.
DETACHED_FINAL = re.compile("(?<=[ء-ي][ء-ي]) ([ندرزذةىيءئؤ])(?![ء-يً-ْ.\\-)\\]:/\\d])")


def normalize(text: str) -> str:
    """The v17 normalisations (see _normalize_base) and a word's detached last letter put back."""
    return DETACHED_FINAL.sub(r"\1", _normalize_base(text))


def _escape_plain(text: str) -> str:
    text = text.replace("\\", "\\\\")
    text = re.sub(r"([*_`~])", r"\\\1", text)
    text = re.sub(r"<(?=[A-Za-z/!?])", r"\\<", text)
    text = re.sub(r"&(?=#?\w+;)", r"\\&", text)
    # brackets only where they could start a link, image, reference or footnote
    text = re.sub(r"\[(?=[^\]]*\](?:\(|\[|:))", r"\\[", text)
    text = re.sub(r"!\[", r"!\\[", text)
    return text


def escape(text: str) -> str:
    """Escape only what would change the Markdown's meaning; keep footnote references."""
    parts, last = [], 0
    for match in FOOTNOTE_REF.finditer(text):
        parts.append(_escape_plain(text[last:match.start()]))
        parts.append(match.group(0))
        last = match.end()
    parts.append(_escape_plain(text[last:]))
    return "".join(parts)


def block_start(text: str) -> str:
    """Neutralise Markdown block syntax at the start of a paragraph line."""
    text = text.lstrip()
    if re.match(r"(#{1,6}|>|[-+=]|\d{1,9}[.)])(\s|$)", text) or re.fullmatch(r"[-=_*\s]{3,}", text):
        match = re.match(r"(\d{1,9})([.)])", text)
        if match:
            return match.group(1) + "\\" + text[len(match.group(1)):]
        return "\\" + text
    return text


def plain_title(text: str) -> str:
    """Title for the index: no footnote references, no OCR markers, single spaces."""
    text = re.sub(r"\[\^[^\]\s]+\]", "", text)
    for marker in (OCR_OPEN, OCR_CLOSE, TR_OPEN, TR_CLOSE):
        text = text.replace(marker, "")
    return re.sub(r"\s+", " ", text).strip(" :–-")


def yaml_value(value) -> str:
    """A YAML flow value (JSON is valid YAML), on one line."""
    return json.dumps(value, ensure_ascii=False)
