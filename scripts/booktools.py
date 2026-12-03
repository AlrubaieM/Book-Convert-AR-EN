"""Find the local programs the converter uses: Poppler, Tesseract (with its Arabic models), Pandoc,
ABBYY FineReader (OCR of scanned pages) and Foxit PDF Editor (reported only; it cannot be scripted).

Every candidate on PATH and in the usual Windows install folders is checked, so a
non-Poppler ``pdftotext`` (for example Xpdf shipped with Git) earlier on PATH is skipped
instead of being trusted.
"""

from __future__ import annotations

from functools import cache
import importlib.metadata
import os
from pathlib import Path
import shutil
import subprocess
import sys

ARABIC_MODELS = ("ara", "script/Arabic")
PACKAGES = ("pymupdf", "pdfplumber", "fonttools", "python-bidi", "pillow", "pyyaml",
            "regex", "markdown-it-py", "jsonschema", "pypandoc-binary")
_EXE = ".exe" if os.name == "nt" else ""


def _search_roots() -> list[Path]:
    roots = [Path(os.environ.get("LOCALAPPDATA", Path.home() / "AppData" / "Local"))]
    for name in ("ProgramFiles", "ProgramFiles(x86)", "ProgramW6432"):
        if os.environ.get(name):
            roots.append(Path(os.environ[name]))
    roots += [Path("C:/Program Files"), Path("C:/Program Files (x86)"), Path("/usr/bin"), Path("/usr/local/bin"),
              Path("/opt/homebrew/bin")]
    return list(dict.fromkeys(root for root in roots if root.is_dir()))


def candidates(name: str) -> list[Path]:
    """All executables called ``name``: override variable, PATH order, then install folders."""
    found: list[Path] = []
    override = os.environ.get(f"BOOK_{name.upper()}")
    if override:
        found.append(Path(override))
    for folder in os.environ.get("PATH", "").split(os.pathsep):
        if folder:
            path = Path(folder) / (name + _EXE)
            if path.is_file():
                found.append(path)
    patterns = {
        "tesseract": ["Tesseract-OCR/tesseract.exe", "Programs/Tesseract-OCR/tesseract.exe"],
        "pandoc": ["Pandoc/pandoc.exe", "Programs/Pandoc/pandoc.exe"],
    }.get(name, [f"Poppler/Library/bin/{name}.exe", f"poppler*/Library/bin/{name}.exe",
                 f"Microsoft/WinGet/Packages/*/*/Library/bin/{name}.exe",
                 f"Microsoft/WinGet/Packages/*/Library/bin/{name}.exe"])
    for root in _search_roots():
        for pattern in patterns:
            found.extend(sorted(root.glob(pattern)))
        if root.name == "bin" and (root / name).is_file():
            found.append(root / name)
    unique: dict[str, Path] = {}
    for path in found:
        try:
            unique.setdefault(os.path.normcase(str(path.resolve())), path.resolve())
        except OSError:
            continue
    return list(unique.values())


def _version(path: Path, flag: str) -> str:
    try:
        result = subprocess.run([str(path), flag], capture_output=True, encoding="utf-8",
                                errors="replace", timeout=30, check=False)
    except (OSError, subprocess.TimeoutExpired) as exc:
        return f"error: {exc}"
    return (result.stdout + result.stderr).strip()


@cache
def poppler(name: str = "pdftotext") -> dict | None:
    """First candidate whose version banner names Poppler (Xpdf prints 'XpdfReader')."""
    for path in candidates(name):
        banner = _version(path, "-v")
        if "poppler" in banner.lower():
            return {"path": str(path), "version": banner.splitlines()[0] if banner else ""}
    return None


@cache
def tesseract() -> dict | None:
    for path in candidates("tesseract"):
        banner = _version(path, "--version")
        if not banner.lower().startswith("tesseract"):
            continue
        roots = []
        if os.environ.get("TESSDATA_PREFIX"):
            roots.append(Path(os.environ["TESSDATA_PREFIX"]))
        roots += [path.parent / "tessdata", path.parent.parent / "share" / "tessdata",
                  Path("/usr/share/tesseract-ocr/5/tessdata"), Path("/usr/share/tessdata")]
        models: dict[str, dict] = {}
        for root in roots:
            for variant in ("", "best/", "tessdata_best/"):
                for model in ARABIC_MODELS:
                    file = root / f"{variant}{model}.traineddata"
                    key = (variant.strip("/") or "default") + ":" + model
                    if file.is_file() and key not in models:
                        models[key] = {"tessdata": str(file.parent.parent if "/" in model else file.parent),
                                       "path": str(file), "bytes": file.stat().st_size}
        default = [models.get("default:" + m) for m in ARABIC_MODELS]
        best = [models.get("best:" + m) or models.get("tessdata_best:" + m) for m in ARABIC_MODELS]
        chosen = best if all(best) else default if all(default) else None
        return {"path": str(path), "version": banner.splitlines()[0], "models": models,
                "tessdata": chosen[0]["tessdata"] if chosen else None,
                "model_set": "best" if chosen is best and all(best) else "default" if chosen else None}
    return None


@cache
def pandoc() -> dict | None:
    for path in candidates("pandoc"):
        banner = _version(path, "--version")
        if banner.lower().startswith("pandoc"):
            return {"path": str(path), "version": banner.splitlines()[0], "source": "system"}
    try:
        import pypandoc

        path = pypandoc.get_pandoc_path()
        return {"path": str(path), "version": "pandoc " + pypandoc.get_pandoc_version(), "source": "pypandoc-binary"}
    except (ImportError, OSError, RuntimeError):
        return None


def _program_files_glob(patterns: list[str], override: str) -> Path | None:
    if os.environ.get(override) and Path(os.environ[override]).is_file():
        return Path(os.environ[override])
    for root in _search_roots():
        for pattern in patterns:
            for path in sorted(root.glob(pattern), reverse=True):  # the newest version first
                if path.is_file():
                    return path
    return None


@cache
def abbyy() -> dict | None:
    """ABBYY FineReader's OCR command line (FineReaderOCR.exe), the OCR engine for scanned pages.
    BOOK_FINEREADEROCR overrides the path; BOOK_OCR_ENGINE=tesseract turns it off."""
    if os.environ.get("BOOK_OCR_ENGINE", "").lower() == "tesseract":
        return None
    path = _program_files_glob(["ABBYY FineReader*/FineReaderOCR.exe", "ABBYY FineReader*/finereaderocr.exe"],
                               "BOOK_FINEREADEROCR")
    if not path:
        return None
    return {"path": str(path), "version": path.parent.name}


@cache
def foxit() -> dict | None:
    """Foxit PDF Editor: found and reported only. It has no command line for OCR or export, so the
    converter cannot drive it; use it by hand to look at or fix a PDF."""
    path = _program_files_glob(["Foxit Software/Foxit PDF Editor/FoxitPDFEditor.exe",
                                "Foxit Software/Foxit PDF Reader/FoxitPDFReader.exe"], "BOOK_FOXIT")
    return {"path": str(path), "version": path.parent.name} if path else None


def ocr_ready() -> dict | None:
    """Tesseract settings in the shape ``ocr.ocr_page`` expects, or None."""
    info = tesseract()
    if not info or not info["tessdata"]:
        return None
    fine = abbyy()
    return {"tools": {"tesseract": {"path": info["path"]}}, "tessdata": info["tessdata"],
            "model_set": info["model_set"], "abbyy": fine["path"] if fine else None}


def packages() -> dict[str, str | None]:
    result = {}
    for name in PACKAGES:
        try:
            result[name] = importlib.metadata.version(name)
        except importlib.metadata.PackageNotFoundError:
            result[name] = None
    return result


def report() -> dict:
    tools = {name: poppler(name) for name in ("pdftotext", "pdfinfo", "pdffonts", "pdftoppm")}
    tools["tesseract"] = tesseract()
    tools["pandoc"] = pandoc()
    tools["abbyy_finereader"] = abbyy()
    tools["foxit"] = foxit()
    skipped = [str(p) for p in candidates("pdftotext") if not tools["pdftotext"] or str(p) != tools["pdftotext"]["path"]]
    problems = []
    if tools["tesseract"] is None or not tools["tesseract"]["tessdata"]:
        problems.append("Tesseract with the ara and script/Arabic models was not found: scanned pages cannot be read "
                        "and garbled glyphs cannot be repaired.")
    elif tools["tesseract"]["model_set"] != "best":
        problems.append("Only the fast Tesseract models are installed; tessdata_best ara + script/Arabic give better OCR "
                        "(put them in <tessdata>/best/ or set TESSDATA_PREFIX).")
    if tools["pdftotext"] is None:
        problems.append("Poppler was not found (optional: used only by the strict v17 route).")
    if tools["pandoc"] is None:
        problems.append("Pandoc was not found: DOCX input cannot be converted.")
    if tools["abbyy_finereader"] is None:
        problems.append("ABBYY FineReader (FineReaderOCR.exe) was not found (optional): scanned pages are read "
                        "with Tesseract, which is much weaker on Arabic.")
    return {"python": sys.version.split()[0], "executable": sys.executable, "packages": packages(),
            "tools": tools, "other_pdftotext_skipped": skipped, "problems": problems}
