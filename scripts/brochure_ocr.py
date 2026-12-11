# /// script
# requires-python = ">=3.12,<3.13"
# dependencies = ["pymupdf", "rapidocr>=3", "onnxruntime", "rapidfuzz", "numpy"]
# ///
"""How well can the temple brochure be read: PDF text layer vs OCR.

    uv run --no-project scripts/brochure_ocr.py <brochure.pdf>      -> docs/report/ocr_results.json

The brochure is a born-digital PDF with its own text layer. That text is exact, so it serves as the
reference to score OCR against, block by block (so column order doesn't count as an OCR error).
Text that is drawn as shapes (the map's hall names) has no reference; OCR finds what is missing.
The PDF itself is the temple's and is not in the repository.
"""

import json
import re
import statistics
import sys
import time
import unicodedata
from pathlib import Path

import pymupdf as fitz
import numpy as np
from rapidfuzz import fuzz
from rapidfuzz.distance import Levenshtein

OUT = Path(__file__).resolve().parent.parent / "docs" / "report" / "ocr_results.json"
PANELS = 6  # the sheet folds into 6 equal panels, and no line of text crosses a fold
STRIP_PT, OVERLAP_PT = 220, 40  # each panel is read in strips; the overlap is higher than any line


def clean(s: str, accents: bool = True) -> str:
    """Same text, ignoring layout: one space between words, plain quotes; optionally no accents."""
    s = unicodedata.normalize("NFKC", s)
    for a, b in {"“": '"', "”": '"', "’": "'", "‘": "'", "–": "-", "—": "-", "\xad": ""}.items():
        s = s.replace(a, b)
    if not accents:
        s = "".join(c for c in unicodedata.normalize("NFD", s) if not unicodedata.combining(c))
    return re.sub(r"\s+", " ", s).strip()


def words(s: str) -> list[str]:
    return re.findall(r"[a-z0-9]+(?:'[a-z]+)?", clean(s, accents=False).lower())


def ocr_lines(engine, page, dpi: int) -> list[dict]:
    """OCR a page panel by panel; boxes in PDF points. Lines cut by a strip's edge are read whole in
    the next strip, and lines found twice in the overlap are kept once."""
    k = 72 / dpi
    found = []
    width = page.rect.width / PANELS
    for panel in range(PANELS):
        y = 0.0
        while y < page.rect.height:
            clip = fitz.Rect(panel * width, y, (panel + 1) * width, min(y + STRIP_PT, page.rect.height))
            pix = page.get_pixmap(dpi=dpi, clip=clip)
            img = np.frombuffer(pix.samples, np.uint8).reshape(pix.h, pix.w, pix.n)[:, :, :3][:, :, ::-1]
            res = engine(img)
            for box, txt, score in zip(res.boxes if res.boxes is not None else [], res.txts or [], res.scores or []):
                (x0, y0), (x1, y1) = box.min(axis=0), box.max(axis=0)
                r = fitz.Rect(clip.x0 + x0 * k, clip.y0 + y0 * k, clip.x0 + x1 * k, clip.y0 + y1 * k)
                cut = (r.y0 < clip.y0 + 2 and clip.y0 > 0) or (r.y1 > clip.y1 - 2 and clip.y1 < page.rect.height)
                twice = any((r & f["rect"]).get_area() > 0.5 * min(r.get_area(), f["rect"].get_area()) for f in found)
                if not cut and not twice:
                    found.append({"rect": r, "text": txt, "score": float(score)})
            y += STRIP_PT - OVERLAP_PT
    return found


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    from rapidocr import RapidOCR

    engine = RapidOCR()
    doc = fitz.open(sys.argv[1])
    report = {"pdf": {"pages": len(doc), "creator": doc.metadata.get("creator"), "page_size_pt": [round(doc[0].rect.width), round(doc[0].rect.height)],
                      "text_layer_words": sum(len(words(p.get_text())) for p in doc)}, "ocr": {}}
    # reference blocks: running text only (map labels and numbers are looked at separately)
    blocks = [(i, fitz.Rect(b[:4]), b[4]) for i, p in enumerate(doc) for b in p.get_text("blocks") if b[6] == 0 and len(words(b[4])) >= 12]
    report["pdf"]["reference_blocks"] = len(blocks)
    report["pdf"]["reference_words"] = sum(len(words(b[2])) for b in blocks)
    lines_at = {}
    for dpi in (100, 150, 200, 300):
        t0 = time.perf_counter()
        lines = [ocr_lines(engine, p, dpi) for p in doc]
        seconds = time.perf_counter() - t0
        lines_at[dpi] = lines
        char_err = char_n = word_err = word_n = 0
        worst = []
        for page, rect, ref in blocks:
            inside = [l for l in lines[page] if rect.contains((l["rect"].tl + l["rect"].br) / 2)]
            inside.sort(key=lambda l: (round((l["rect"].y0 + l["rect"].y1) / 2 / 6), l["rect"].x0))
            got = " ".join(l["text"] for l in inside)
            a, b = clean(ref, accents=False).replace(" ", "").lower(), clean(got, accents=False).replace(" ", "").lower()
            e = Levenshtein.distance(a, b)
            we = Levenshtein.distance(words(ref), words(got))
            char_err, char_n, word_err, word_n = char_err + e, char_n + len(a), word_err + we, word_n + len(words(ref))
            worst.append((round(e / len(a), 3), clean(ref)[:70], clean(got)[:70]))
        report["ocr"][dpi] = {"seconds": round(seconds, 1), "lines": sum(map(len, lines)), "cer": round(char_err / char_n, 4), "wer": round(word_err / word_n, 4),
                              "median_confidence": round(statistics.median(l["score"] for p in lines for l in p), 3), "worst_blocks": sorted(worst, reverse=True)[:4]}
        print(dpi, {k: v for k, v in report["ocr"][dpi].items()}, flush=True)
    # what only OCR sees: lines whose words aren't in the text layer at that place
    best = min(report["ocr"], key=lambda d: report["ocr"][d]["cer"])
    report["best_dpi"] = best
    only = []
    for i, p in enumerate(doc):
        for l in lines_at[best][i]:
            near = p.get_text("text", clip=l["rect"] + (-6, -4, 6, 4))
            if len(clean(l["text"])) >= 2 and fuzz.partial_ratio(clean(l["text"], False).lower().replace(" ", ""), clean(near, False).lower().replace(" ", "")) < 60:
                only.append({"page": i + 1, "text": l["text"], "confidence": round(l["score"], 2), "at": [round(v) for v in l["rect"]]})
    report["only_in_ocr"] = only
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(report, indent=1, ensure_ascii=False), encoding="utf-8")
    print("only OCR:", [(o["page"], o["text"], o["confidence"]) for o in only])
    print("saved", OUT)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
