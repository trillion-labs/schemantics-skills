"""Subsystem markup drawn in a PDF viewer (traced lines, circles, text labels) is read from the PDF itself."""

import copy
import json
from pathlib import Path

import pytest

from schemantics_skills.cli import main
from schemantics_skills.importers.pidkg import from_pidkg
from schemantics_skills.reader.markups import find_annotation_marks

FIX = Path(__file__).resolve().parents[1] / "fixtures" / "pidkg" / "mini_plant"
W, H = 595.0, 842.0
GREEN, PINK = "0 0.8 0", "1 0.4 0.7"


def pdf_with_annotations(path: Path, annots: list[str]) -> Path:
    """A one-page PDF (595 x 842 pt) carrying the given annotation dictionaries."""
    objs = list(annots)
    n = len(objs)
    ink = "".join(f"40 {y} m 555 {y} l S " for y in range(60, 800, 20)).encode()  # linework under the markup
    objs += [
        f"<< /Type /Catalog /Pages {n + 2} 0 R >>",
        f"<< /Type /Pages /Kids [{n + 3} 0 R] /Count 1 >>",
        f"<< /Type /Page /Parent {n + 2} 0 R /MediaBox [0 0 {W:g} {H:g}] /Contents {n + 4} 0 R "
        f"/Annots [{' '.join(f'{i} 0 R' for i in range(1, n + 1))}] >>",
        f"<< /Length {len(ink)} >>\nstream\n{ink.decode()}\nendstream",
    ]
    out, offs = b"%PDF-1.7\n", []
    for k, o in enumerate(objs, 1):
        offs.append(len(out))
        out += f"{k} 0 obj\n{o}\nendobj\n".encode()
    xref = len(out)
    out += f"xref\n0 {len(objs) + 1}\n0000000000 65535 f \n".encode()
    out += b"".join(f"{o:010d} 00000 n \n".encode() for o in offs)
    out += f"trailer\n<< /Size {len(objs) + 1} /Root {n + 1} 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode()
    path.write_bytes(out)
    return path


def pt(nx, ny):  # normalized (y down) -> PDF points (y up)
    return nx * W, (1 - ny) * H


def polyline(points, colour):
    flat = " ".join(f"{v:.2f}" for p in points for v in pt(*p))
    xs, ys = [pt(*p)[0] for p in points], [pt(*p)[1] for p in points]
    return (
        f"<< /Type /Annot /Subtype /PolyLine /Rect [{min(xs) - 2:.2f} {min(ys) - 2:.2f} {max(xs) + 2:.2f} "
        f"{max(ys) + 2:.2f}] /C [{colour}] /Vertices [{flat}] >>"
    )


def shape(kind, box, colour):
    (x0, y1), (x1, y0) = pt(box[0], box[1]), pt(box[2], box[3])
    return f"<< /Type /Annot /Subtype /{kind} /Rect [{x0:.2f} {y0:.2f} {x1:.2f} {y1:.2f}] /C [{colour}] >>"


def free_text(box, text, colour):
    (x0, y1), (x1, y0) = pt(box[0], box[1]), pt(box[2], box[3])
    return (
        f"<< /Type /Annot /Subtype /FreeText /Rect [{x0:.2f} {y0:.2f} {x1:.2f} {y1:.2f}] /Contents ({text}) "
        f"/DA ({colour} rg /Helv 10 Tf) >>"
    )


TRACE = [(0.25, 0.595), (0.40, 0.595)]  # along the pipe through V1 (0.30-0.32, 0.58-0.61)
FT_CIRCLE = [0.61, 0.55, 0.66, 0.63]  # round FT-101


def marked_pdf(tmp_path):
    return pdf_with_annotations(
        tmp_path / "marked.pdf",
        [
            polyline(TRACE, GREEN),
            shape("Circle", FT_CIRCLE, GREEN),
            shape("Square", [0.05, 0.05, 0.2, 0.2], PINK),
            free_text([0.05, 0.9, 0.2, 0.93], "SS-01 Feed", GREEN),
        ],
    )


def test_annotations_become_marks_with_colour_shape_and_label(tmp_path):
    marks = find_annotation_marks(str(marked_pdf(tmp_path)), 1)
    by_shape = {m["shape"]: m for m in marks}
    assert set(by_shape) == {"polyline", "circle", "box"}
    line = by_shape["polyline"]
    assert line["colour"] == "green" and line["label"] == "SS-01 Feed" and line["source"] == "annotation"
    assert [v for p in line["points"] for v in p] == pytest.approx([v for p in TRACE for v in p], abs=0.002)
    assert by_shape["circle"]["bbox"] == pytest.approx(FT_CIRCLE, abs=0.002)
    assert by_shape["box"]["colour"] == "pink" and by_shape["box"]["label"] == ""
    assert len({m["id"] for m in marks}) == 3


def test_a_pdf_without_annotations_has_no_marks(tmp_path):
    assert find_annotation_marks(str(pdf_with_annotations(tmp_path / "plain.pdf", [])), 1) == []


def test_render_writes_annotation_marks(tmp_path):
    work = tmp_path / "work"
    assert main(["read", "probe", str(marked_pdf(tmp_path)), "--work", str(work)]) == 0
    assert main(["read", "render", str(work), "--no-auto-rotate"]) == 0
    areas = json.loads((work / "pages" / "page_01" / "markups.json").read_text())["areas"]
    assert {a["shape"] for a in areas if a.get("source") == "annotation"} == {"polyline", "circle", "box"}


def test_import_puts_traced_and_circled_items_in_the_subsystem(tmp_path):
    page = json.loads((FIX / "extract/page_01.json").read_text())
    marks = find_annotation_marks(str(marked_pdf(tmp_path)), 1)
    sheet = from_pidkg(None, copy.deepcopy(page), drawing_rel="drawings/mini.pdf", markups=marks)
    subs = {i.get("tag") or i["class"]: i.get("subsystem") for i in sheet["items"]}
    assert subs["FT-101"] == {"label": "SS-01 Feed", "colour": "green"}
    assert subs["GateValve"] == {"label": "SS-01 Feed", "colour": "green"}  # V1, on the traced pipe
    assert subs["P-101"] is None and subs["TK-100"] is None


def test_a_bent_trace_takes_only_the_items_it_passes(tmp_path):
    """An L-shaped trace's box covers TK-100's middle, but the line itself never comes near it."""
    page = json.loads((FIX / "extract/page_01.json").read_text())
    bent = [(0.05, 0.2), (0.3, 0.2), (0.3, 0.7)]  # passes V1 (0.30-0.32, 0.58-0.61)
    pdf = pdf_with_annotations(tmp_path / "bent.pdf", [polyline(bent, GREEN)])
    sheet = from_pidkg(None, page, drawing_rel="drawings/mini.pdf", markups=find_annotation_marks(str(pdf), 1))
    subs = {i.get("tag") or i["class"]: i.get("subsystem") for i in sheet["items"]}
    assert subs["GateValve"] == {"colour": "green"}
    assert subs["TK-100"] is None
