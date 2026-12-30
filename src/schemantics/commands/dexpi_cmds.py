"""import-dexpi and export subcommands."""

from __future__ import annotations

import re
from pathlib import Path

import yaml

from ..cli import register
from ..model.repo import unsaved_sheets
from ..dexpi.overlay import ExportInvalid, export_sheet
from ..dexpi.project import NotDrawable, WrongDexpiVersion, check_drawable, check_version, project
from ..dexpi.xml import data_str, parse
from ..model.changeset import ChangeSet
from ..model.line_numbers import fill_from_numbers
from ..model.lock import plant_lock
from ..model.paths import inside_plant
from ..model.plant import Plant, UnknownRef, dump_yaml, normalize_tag
from ..model.repo import record_revision, rev_tag, tag_exists
from ..model.sources import check_sources, source_hashes_after
from ..strings import say


def slug(s: str) -> str:
    """File-name part for a drawing or unit; keeps non-Latin letters (e.g. Korean) so names stay distinct."""
    return re.sub(r"[^\w]+|_+", "-", s.lower()).strip("-") or "sheet"


def unit_id(name: str) -> str:
    """Unit folder id: Latin letters, digits and dashes (schema); a name without any gets a stable short id."""
    import hashlib

    base = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")
    return base or "unit-" + hashlib.sha1(name.encode()).hexdigest()[:8]


def import_clash(root: Path, index: dict, rels: list[str], drawings: list[str]) -> str | None:
    """The drawing an import would overwrite or collide with, or None (review C2)."""
    taken = {r for u in index.get("units") or [] for r in u.get("sheets") or []}
    for rel, drawing in zip(rels, drawings):
        if rel in taken or inside_plant(root, rel).exists() or tag_exists(root, rev_tag(drawing, "0")):
            return drawing
    return None


def _cfg_import(p):
    p.add_argument("file")
    p.add_argument("--unit", required=True, help="unit folder name, e.g. area-47")
    p.add_argument("--drawing", help="drawing number (default: from the file)")
    p.add_argument("--root", default=".")


class DrawingExists(Exception):
    def __init__(self, drawing: str):
        super().__init__(drawing)
        self.drawing = drawing


def import_dexpi(root: Path, data: bytes, *, unit: str, drawing: str | None = None, stem: str = "drawing") -> dict:
    """Import one DEXPI 2.0.1 file as Rev 0 of a new drawing. Shared by the CLI and the viewer.
    Raises WrongDexpiVersion, NotDrawable, lxml XMLSyntaxError (not XML) or DrawingExists; writes nothing then."""
    root = Path(root)
    xml = parse(data)
    check_version(xml)
    check_drawable(xml)
    meta = next((o for o in xml.iter("Object") if o.get("type") == "Plant/Diagram.PlantMetaData"), None)
    drawing = (drawing or "").strip() or (data_str(meta, "DrawingNumber") if meta is not None else None) or stem
    uid_unit = unit_id(unit)
    name = slug(drawing)
    rel_sheet, rel_src = f"units/{uid_unit}/{name}.plant.yaml", f"units/{uid_unit}/{name}.dexpi-source.xml"
    sheet = project(data, drawing_number=drawing, source_file=rel_src)
    with plant_lock(root):
        index = yaml.safe_load((root / "plant.yaml").read_text())
        if import_clash(root, index, [rel_sheet], [drawing]):
            raise DrawingExists(drawing)
        fill_from_numbers(sheet, index)
        units = index.setdefault("units", [])
        entry = next((u for u in units if u["id"] == uid_unit), None)
        if entry is None:
            entry = {"id": uid_unit, "name": unit, "sheets": []}
            units.append(entry)
        if rel_sheet not in entry["sheets"]:
            entry["sheets"].append(rel_sheet)
        with ChangeSet(root) as cs:
            cs.write(rel_src, data)
            cs.write(".schemantics/sources.json", source_hashes_after(root, rel_src, data))
            cs.write(rel_sheet, dump_yaml(sheet).encode())
            cs.write("plant.yaml", dump_yaml(index).encode())
        record_revision(root, [rel_sheet], f"Import {drawing} (revision 0)")
    return {"drawing": drawing, "sheet_uid": sheet["sheet"]["uid"], "items": len(sheet["items"])}


@register("import-dexpi", _cfg_import)
def cmd_import(args) -> int:
    src = Path(args.file)
    try:
        done = import_dexpi(Path(args.root), src.read_bytes(), unit=args.unit, drawing=args.drawing, stem=src.stem)
    except (WrongDexpiVersion, NotDrawable) as e:
        print(str(e))
        return 1
    except DrawingExists as e:
        print(say("drawing_exists", sheet=e.drawing))
        return 1
    d = done["drawing"]
    print(say("imported", sheet=d, n=done["items"]) + " " + say("revised", rev="0", sheet=d))
    return 0


def find_sheet(plant: Plant, ref: str) -> str:
    if ref in plant.sheets:
        return ref
    want = normalize_tag(ref)
    for rel, s in plant.sheets.items():
        if normalize_tag(s["sheet"]["drawing_number"]) == want:
            return rel
    raise UnknownRef(ref)


def _cfg_export(p):
    p.add_argument("sheet", help="drawing number or sheet file")
    p.add_argument("-o", "--output", required=True)
    p.add_argument(
        "--format",
        choices=["dexpi", "plantfile", "dxf"],
        default="dexpi",
        help="dexpi: DEXPI 2.0.1 XML; plantfile: Schemantics plant.yaml (plantfile/0.1); "
        "dxf: editable CAD drawing, with a check list beside it",
    )
    p.add_argument("--as-built", action="store_true", help="export the as-built revision (installed and verified)")
    p.add_argument("--root", default=".")


RECORDED = ("status", "approvals", "installed_date", "installed_by", "verified_by")


def _plantfile_header(plant: Plant, sheet: dict, record: dict, unsaved: bool) -> tuple[dict, dict]:
    """The plant and revision blocks. `record` is the revision as it stands now: its status, approver and verifier are
    recorded after it was saved, so the saved sheet doesn't hold them. Unsaved changes were approved by no one."""
    revs = sheet["sheet"].get("revisions") or [{"rev": "0", "date": ""}]
    last = revs[-1]
    number = int(last["rev"]) if str(last["rev"]).isdigit() else len(revs) - 1
    info = plant.index.get("plant") or {}
    return (
        {"id": info.get("uid", ""), "name": info.get("name", "")},
        {
            "number": number,
            "label": last.get("description") or "",
            "parent": number - 1 if number > 0 else None,
            "mode": "replace",
            "created_at": f"{last['date']}T00:00:00+00:00" if last.get("date") else None,
            **({"status": "unsaved"} if unsaved else {k: record[k] for k in RECORDED if record.get(k)}),
        },
    )


def revision_line(rev: dict, unsaved: bool = False) -> str:
    """One line for the export report: which revision, its status, and who approved, installed and verified it."""
    if unsaved:
        return say("revision_unsaved", rev=rev["rev"])
    parts = [f"revision {rev['rev']}: {rev.get('status', '')}"]
    for a in rev.get("approvals") or []:
        parts.append(f"approved by {a['by']} on {a['date']}")
    if rev.get("installed_date"):
        who = f" by {rev['installed_by']}" if rev.get("installed_by") else ""
        parts.append(f"installed {rev['installed_date']}{who}")
    if rev.get("verified_by"):
        parts.append(f"verified by {rev['verified_by']}")
    if accepted := rev.get("accepted_errors"):
        n = len(accepted["errors"])
        parts.append(say("accepted_errors", n=n, errors="error" if n == 1 else "errors", reason=accepted["reason"]))
    return "; ".join(parts)


def _statuses(sheet: dict) -> dict[str, str]:
    """Items Claude read from a scan are proposals until an engineer confirms them in Schemantics."""
    from ..dexpi.graphics.fresh import _ident
    from ..dexpi.ids import mint_dexpi_id

    out = {}
    for i in sheet.get("items") or []:
        prov = i.get("provenance") or {}
        status = prov.get("review") or ("proposed" if prov.get("source") == "claude-vision" else None)
        if status:
            out[_ident(i.get("dexpi_id") or mint_dexpi_id(i["class"], i["uid"]))] = status
    return out


def dxf_files(out: Path) -> dict[str, Path]:
    """Every file a DXF export may write: the drawing, the list of what to check, and the scan underneath."""
    return {"drawing": out, "check": out.with_suffix(".check.csv"), "scan": out.with_suffix(".scan.png")}


def _scan_png(root: Path, sheet: dict, out: Path) -> Path | None:
    """The sheet's scan as a PNG beside the DXF, to lay underneath it. None if it can't be rendered."""
    src = sheet["sheet"]["source"]
    if src["kind"] == "dexpi":
        return None
    path, png = root / src["file"], dxf_files(out)["scan"]
    try:
        if path.suffix.lower() == ".pdf":
            import pypdfium2 as pdfium

            pdf = pdfium.PdfDocument(str(path))
            try:
                page = pdf[(src.get("page") or 1) - 1]
                img = page.render(scale=3000 / max(page.get_size())).to_pil()
            finally:
                pdf.close()
        else:
            from PIL import Image

            img = Image.open(path)
        img.convert("RGB").save(png)
        return png
    except Exception:  # a scan we can't render only loses the underlay
        return None


def _export_dxf(root: Path, sheet: dict, xml: bytes, out: Path) -> None:
    import csv

    from ..dexpi.graphics.dxf import FIELDS, to_dxf

    scan = _scan_png(root, sheet, out)
    doc, rows = to_dxf(sheet, xml, scan_image=scan)
    doc.saveas(out)
    check = dxf_files(out)["check"]
    with check.open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=FIELDS)
        w.writeheader()
        w.writerows(rows)
    drawing = sheet["sheet"]["drawing_number"]
    unsure = sum(r["layer"] == "CHECK-UNSURE" for r in rows)
    print(say("exported_dxf", sheet=drawing, file=out, check=check.name))
    print(
        say(
            "dxf_summary",
            sheet=drawing,
            items=len(sheet.get("items") or []),
            unsure=unsure,
            areas=len(rows) - unsure,
            scan="the scan is on layer SCAN (switched off)" if scan else "no scan underneath",
        )
    )


PROTECTED = ("units", "drawings", ".schemantics", ".git")


def protected_output(root: Path, out: Path) -> bool:
    """True if writing `out` would replace one of the plant's own files (review C3)."""
    root, out = root.resolve(), out.resolve()
    if root not in out.parents:
        return False
    first = out.relative_to(root).parts[0]
    return first in PROTECTED or out == root / "plant.yaml" or out.name == ".schemantics.lock"


@register("export", _cfg_export)
def cmd_export(args) -> int:
    root = Path(args.root)
    out = Path(args.output)
    for path in dxf_files(out).values() if args.format == "dxf" else [out]:  # all of them, before writing any
        if protected_output(root, path):
            print(say("export_protected", file=path))
            return 1
    check_sources(root)
    plant = Plant.load(root)
    rel = find_sheet(plant, args.sheet)
    sheet = plant.sheets[rel]
    record = (sheet["sheet"].get("revisions") or [{}])[-1]
    unsaved = rel in unsaved_sheets(root)
    if args.as_built:
        built = [r for r in sheet["sheet"].get("revisions") or [] if r.get("status") == "as-built"]
        if not built:
            print(say("no_as_built", sheet=sheet["sheet"]["drawing_number"]))
            return 1
        record = built[-1]
        if record is not sheet["sheet"]["revisions"][-1] or unsaved:
            from ..model.diff import load_at_ref
            from ..model.repo import rev_tag

            sheet = load_at_ref(root, rev_tag(sheet["sheet"]["drawing_number"], record["rev"])).sheets[rel]
            unsaved = False
    src_rel = sheet["sheet"]["source"].get("file") if sheet["sheet"]["source"]["kind"] == "dexpi" else None
    source = (root / src_rel).read_bytes() if src_rel else None
    try:
        result = export_sheet(sheet, source)
    except ExportInvalid as e:
        print(say("export_invalid", reason=str(e)))
        return 1
    Path(args.output).parent.mkdir(parents=True, exist_ok=True)
    drawing = sheet["sheet"]["drawing_number"]
    if args.format == "plantfile":
        from ..plantfile import drop_rejected, dump_plantfile, to_plantfile

        plant_info, revision = _plantfile_header(plant, sheet, record, unsaved)
        pf = to_plantfile(
            result.xml,
            doc_name=f"{slug(drawing).upper()}.dexpi.xml",
            plant=plant_info,
            revision=revision,
            statuses=_statuses(sheet),
        )
        left_out, connections = drop_rejected(pf)
        if left_out:
            note = say(
                "rejected_left_out",
                n=len(left_out),
                items=", ".join(map(normalize_tag, left_out)),
                connections=connections,
            )
            result.report.append(note)
        Path(args.output).write_text(dump_plantfile(pf))
        print(say("exported_plantfile", sheet=drawing, file=args.output))
    elif args.format == "dxf":
        _export_dxf(root, sheet, result.xml, Path(args.output))
    else:
        Path(args.output).write_bytes(result.xml)
        print(say("exported", sheet=drawing, file=args.output))
    if record.get("rev") is not None:  # which revision this is, and who approved and verified it (not a warning)
        line = revision_line(record, unsaved)
        print("  " + line[:1].upper() + line[1:])
    for line in result.report:
        print("  note:", line)
    return 0
