"""Marked areas on a print: the broad coloured strokes a commissioning team draws to show subsystems.

Pillow only (numpy comes with the optional OCR extra). Each area is a box in page coordinates (0..1) with a colour
name; its label starts empty and is filled in when Claude reads a handwritten subsystem name next to it.
"""

from __future__ import annotations

import colorsys

WORK_EDGE = 600  # find areas on a small copy: highlights are broad, so detail is not needed
MIN_CHROMA = 40  # max - min channel; black, grey and white stay below it
MIN_VALUE = 120  # highlighter is light; darker colour is ink
MIN_AREA = 0.001  # of the page; smaller coloured specks are not a marked area
MIN_FILL = 0.5  # share of an area's own pixels that are tinted: a highlight is filled, a stamp is thin ink

# Hue (degrees) -> colour name.
HUES = [(15, "pink"), (40, "orange"), (70, "yellow"), (170, "green"), (260, "blue"), (300, "purple"), (361, "pink")]


def _colour_name(r: int, g: int, b: int) -> str:
    h = colorsys.rgb_to_hsv(r / 255, g / 255, b / 255)[0] * 360
    return next(name for top, name in HUES if h < top)


def _components(mask: list[bool], w: int, h: int) -> list[tuple[int, int, int, int, int]]:
    """Connected areas of a mask: (x0, y0, x1, y1, pixel count) each."""
    seen = [False] * (w * h)
    out = []
    for start in range(w * h):
        if not mask[start] or seen[start]:
            continue
        seen[start] = True
        stack, n = [start], 0
        x0 = y0 = 10**9
        x1 = y1 = -1
        while stack:
            p = stack.pop()
            n += 1
            x, y = p % w, p // w
            x0, y0, x1, y1 = min(x0, x), min(y0, y), max(x1, x), max(y1, y)
            for q in (p - 1 if x else -1, p + 1 if x < w - 1 else -1, p - w, p + w):
                if 0 <= q < w * h and mask[q] and not seen[q]:
                    seen[q] = True
                    stack.append(q)
        out.append((x0, y0, x1 + 1, y1 + 1, n))
    return out


def _fill(rgb, box: list[float]) -> float:
    """Share of tinted pixels in a box of the full-size page, sampled pixel by pixel (no blending)."""
    from PIL import Image

    W, H = rgb.size
    crop = rgb.crop((round(box[0] * W), round(box[1] * H), round(box[2] * W), round(box[3] * H)))
    k = max(1, max(crop.size) // 200)
    crop = crop.resize((max(1, crop.width // k), max(1, crop.height // k)), Image.NEAREST)
    px = crop.get_flattened_data()
    return sum(max(p) - min(p) > MIN_CHROMA for p in px) / max(1, len(px))


def find_marker_areas(img) -> list[dict]:
    """Broad coloured areas on a page, largest first: [{id, colour, bbox, label}]."""
    from PIL import Image, ImageFilter

    rgb = img.convert("RGB")
    scale = WORK_EDGE / max(rgb.size)
    w, h = max(1, round(rgb.width * scale)), max(1, round(rgb.height * scale))
    small = rgb.resize((w, h), Image.BOX)
    names: dict[str, list[bool]] = {}
    for i, (r, g, b) in enumerate(small.get_flattened_data()):
        hi, lo = max(r, g, b), min(r, g, b)
        if hi - lo > MIN_CHROMA and hi > MIN_VALUE:
            name = _colour_name(r, g, b)
            if name not in names:
                names[name] = [False] * (w * h)
            names[name][i] = True
    areas = []
    for colour, bits in names.items():
        mask = Image.new("L", (w, h))
        mask.putdata([255 if v else 0 for v in bits])
        # Close the gaps the drawing leaves in a stroke, then drop thin coloured lines and text.
        mask = mask.filter(ImageFilter.MaxFilter(3)).filter(ImageFilter.MinFilter(3))
        mask = mask.filter(ImageFilter.MinFilter(3)).filter(ImageFilter.MaxFilter(3))
        for x0, y0, x1, y1, n in _components([v > 0 for v in mask.get_flattened_data()], w, h):
            box = [round(x0 / w, 4), round(y0 / h, 4), round(x1 / w, 4), round(y1 / h, 4)]
            if n >= MIN_AREA * w * h and _fill(rgb, box) >= MIN_FILL:
                areas.append({"colour": colour, "bbox": box, "label": "", "_n": n})
    areas.sort(key=lambda a: -a.pop("_n"))
    for k, a in enumerate(areas, 1):
        a["id"] = f"M{k}"
    return [{"id": a["id"], "colour": a["colour"], "bbox": a["bbox"], "label": a["label"]} for a in areas]


ANNOT_SHAPES = {
    "PolyLine": "polyline",
    "Line": "polyline",
    "Polygon": "polyline",
    "Ink": "polyline",
    "Circle": "circle",
    "Square": "box",
    "Highlight": "box",
}


def _rotate(x: float, y: float, rotation: int) -> tuple[float, float]:
    """A normalized point on the unrotated page onto the page rotated clockwise (as reader.pdf.rotate_norm_bbox)."""
    return {90: (1 - y, x), 180: (1 - x, 1 - y), 270: (y, 1 - x)}.get(rotation, (x, y))


def find_annotation_marks(pdf_path: str, page_no: int, rotation: int = 0) -> list[dict]:
    """Subsystem markup drawn in a PDF viewer: traced lines, circles and boxes from the page's annotations, each with
    its colour name, and the text of a FreeText annotation of the same colour as its label.
    Coordinates are normalized on the page as rendered (rotated clockwise by `rotation`), y down."""
    import ctypes

    import pypdfium2 as pdfium
    import pypdfium2.raw as raw

    names = {getattr(raw, f"FPDF_ANNOT_{k.upper()}"): k for k in [*ANNOT_SHAPES, "FreeText"]}
    pdf = pdfium.PdfDocument(pdf_path)
    try:
        page = pdf[page_no - 1]
        w, h = page.get_size()
        found, labels = [], {}
        for i in range(raw.FPDFPage_GetAnnotCount(page.raw)):
            a = raw.FPDFPage_GetAnnot(page.raw, i)
            try:
                kind = names.get(raw.FPDFAnnot_GetSubtype(a))
                if kind is None:
                    continue
                rgb = _annot_colour(a, raw, ctypes, text_first=kind == "FreeText")
                if rgb is None or max(rgb) - min(rgb) < MIN_CHROMA:
                    continue
                colour = _colour_name(*rgb)
                if kind == "FreeText":
                    text = _annot_string(a, b"Contents", raw, ctypes).strip()
                    if text:
                        labels.setdefault(colour, text)
                    continue
                rect = raw.FS_RECTF()
                raw.FPDFAnnot_GetRect(a, ctypes.byref(rect))
                pts = _annot_points(a, kind, raw, ctypes)
                norm = lambda x, y: _rotate(x / w, 1 - y / h, rotation)  # noqa: E731
                corners = [norm(rect.left, rect.top), norm(rect.right, rect.bottom)]
                xs, ys = [p[0] for p in corners], [p[1] for p in corners]
                mark = {
                    "shape": ANNOT_SHAPES[kind],
                    "colour": colour,
                    "bbox": [round(min(xs), 4), round(min(ys), 4), round(max(xs), 4), round(max(ys), 4)],
                }
                if mark["shape"] == "polyline" and len(pts) >= 2:
                    mark["points"] = [[round(v, 4) for v in norm(x, y)] for x, y in pts]
                found.append(mark)
            finally:
                raw.FPDFPage_CloseAnnot(a)
    finally:
        pdf.close()
    return [
        {"id": f"A{k}", **m, "label": labels.get(m["colour"], ""), "source": "annotation"}
        for k, m in enumerate(found, start=1)
    ]


def _annot_colour(a, raw, ctypes, text_first: bool = False) -> tuple[int, int, int] | None:
    """The annotation's colour; for FreeText the text colour from its appearance string (/DA) comes first."""
    da = _annot_string(a, b"DA", raw, ctypes).split()
    text = None
    if "rg" in da:
        k = da.index("rg")
        try:
            text = tuple(round(float(v) * 255) for v in da[k - 3 : k])
        except ValueError:
            text = None
    if text_first and text:
        return text
    r, g, b, al = (ctypes.c_uint() for _ in range(4))
    if raw.FPDFAnnot_GetColor(a, raw.FPDFANNOT_COLORTYPE_Color, *(ctypes.byref(v) for v in (r, g, b, al))):
        return r.value, g.value, b.value
    return text


def _annot_string(a, key: bytes, raw, ctypes) -> str:
    n = raw.FPDFAnnot_GetStringValue(a, key, None, 0)
    if n <= 2:
        return ""
    buf = (ctypes.c_ushort * (n // 2))()
    raw.FPDFAnnot_GetStringValue(a, key, buf, n)
    return bytes(buf).decode("utf-16-le").rstrip("\x00")


def _annot_points(a, kind: str, raw, ctypes) -> list[tuple[float, float]]:
    if kind == "Ink":
        if raw.FPDFAnnot_GetInkListCount(a) < 1:
            return []
        n = raw.FPDFAnnot_GetInkListPath(a, 0, None, 0)
        pts = (raw.FS_POINTF * n)()
        raw.FPDFAnnot_GetInkListPath(a, 0, pts, n)
        return [(p.x, p.y) for p in pts]
    if kind == "Line":
        start, end = raw.FS_POINTF(), raw.FS_POINTF()
        if raw.FPDFAnnot_GetLine(a, ctypes.byref(start), ctypes.byref(end)):
            return [(start.x, start.y), (end.x, end.y)]
        return []
    n = raw.FPDFAnnot_GetVertices(a, None, 0)
    if not n:
        return []
    pts = (raw.FS_POINTF * n)()
    raw.FPDFAnnot_GetVertices(a, pts, n)
    return [(p.x, p.y) for p in pts]
