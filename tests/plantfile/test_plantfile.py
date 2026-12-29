from pathlib import Path

import yaml

from schemantics_skills.plantfile import dump_plantfile, to_plantfile

FIX = Path(__file__).resolve().parents[1] / "fixtures" / "plantfile"
SAMPLE_TEXT = (FIX / "pid100.schemantics.plant.yaml").read_text()
SAMPLE = yaml.safe_load(SAMPLE_TEXT)
XML = (FIX / "PID-100.dexpi.xml").read_bytes()


def write_sample(**kw):
    return to_plantfile(XML, doc_name="PID-100.dexpi.xml", plant=SAMPLE["plant"], revision=SAMPLE["revision"], **kw)


def test_objects_match_schemantics():
    got = write_sample()
    assert [o["id"] for o in got["objects"]] == [o["id"] for o in SAMPLE["objects"]]
    for mine, theirs in zip(got["objects"], SAMPLE["objects"]):
        assert mine == theirs, theirs["id"]


def test_connections_documents_and_header_match_schemantics():
    got = write_sample()
    assert got["connections"] == SAMPLE["connections"]
    assert got["documents"] == SAMPLE["documents"]
    assert got["dexpi"] == SAMPLE["dexpi"]
    assert got["schema"] == "plantfile/0.1"


def test_text_is_byte_identical_to_schemantics():
    assert dump_plantfile(write_sample()) == SAMPLE_TEXT


def test_scan_read_items_are_proposed():
    got = write_sample(statuses={"Tank_K8AF89P5F1": "proposed"})
    tank = next(o for o in got["objects"] if o["id"] == "eq-TK-100")
    assert tank["status"] == "proposed"
    assert next(o for o in got["objects"] if o["id"] == "eq-P-101")["status"] == "confirmed"


def test_tags_with_quotes_and_unicode_round_trip():
    text = dump_plantfile({"schema": "plantfile/0.1", "objects": [{"id": "x", "tag": '4"-PW-001 Ø'}]})
    assert yaml.safe_load(text)["objects"][0]["tag"] == '4"-PW-001 Ø'


def test_reference_pid_ids_unique_and_references_resolve():
    ref = (Path(__file__).resolve().parents[2] / "examples" / "dexpi-reference-pid.xml").read_bytes()
    got = to_plantfile(ref, doc_name="ref.xml", plant={"id": "p", "name": "p"}, revision={"number": 1})
    ids = [o["id"] for o in got["objects"]] + [c["id"] for c in got["connections"]]
    assert len(ids) == len(set(ids)), sorted({i for i in ids if ids.count(i) > 1})[:5]
    known = set(ids)
    for o in got["objects"]:
        assert o["parent"] is None or o["parent"] in known
        for targets in (o.get("references") or {}).values():
            for t in targets:
                assert t.split("#")[0] in known, (o["id"], t)
    for c in got["connections"]:
        for e in (c["from"], c["to"]):
            assert e is None or e["object"] in known, (c["id"], e)


def test_duplicate_line_numbers_get_unique_ids():
    xml = XML.replace(b"<String>3&quot;-PW-002</String>", b"<String>4&quot;-PW-001</String>")
    if xml == XML:
        xml = XML.replace(b'3"-PW-002', b'4"-PW-001')
    got = to_plantfile(xml, doc_name="x", plant={}, revision={})
    lines = [o["id"] for o in got["objects"] if o["category"] == "line"]
    assert len(lines) == len(set(lines)) == 3


def test_cli_export_plantfile_marks_scan_items_proposed(tmp_path, capsys):
    import shutil

    from schemantics_skills.cli import main

    root = tmp_path / "plant"
    main(["init", "Mini", "--root", str(root)])
    work = tmp_path / "work"
    shutil.copytree(FIX.parent / "pidkg" / "mini_plant", work)
    (tmp_path / "mini.pdf").write_bytes(b"%PDF-1.4 x")
    main(["import-pidkg", str(work), "--unit", "feed", "--drawing", str(tmp_path / "mini.pdf"), "--root", str(root)])
    out = tmp_path / "PID-100.plant.yaml"
    assert main(["export", "PID-100", "-o", str(out), "--format", "plantfile", "--root", str(root)]) == 0
    pf = yaml.safe_load(out.read_text())
    assert pf["schema"] == "plantfile/0.1" and pf["plant"]["name"] == "Mini"
    tank = next(o for o in pf["objects"] if o["tag"] == "TK-100")
    assert tank["status"] == "proposed"
    assert pf["revision"]["number"] == 0 and pf["documents"][0]["name"] == "PID-100.dexpi.xml"


def test_cli_export_plantfile_from_dexpi_is_confirmed(tmp_path, capsys):
    from schemantics_skills.cli import main

    root = tmp_path / "plant"
    main(["init", "Demo", "--root", str(root)])
    main(
        [
            "import-dexpi",
            str(FIX.parents[2] / "examples" / "dexpi-reference-pid.xml"),
            "--unit",
            "a",
            "--root",
            str(root),
        ]
    )
    out = tmp_path / "x.plant.yaml"
    assert main(["export", "123/A93", "-o", str(out), "--format", "plantfile", "--root", str(root)]) == 0
    pf = yaml.safe_load(out.read_text())
    assert {o["status"] for o in pf["objects"]} == {"confirmed"}
    assert "plantfile" in capsys.readouterr().out


def _approved_plant(tmp_path):
    """Rev 0 as imported (as-built); Rev 1 adds V-120 and is approved, not yet installed."""
    from schemantics_skills.change import ops
    from schemantics_skills.cli import main
    from schemantics_skills.model.repo import revise, set_status, unsaved_sheets

    root = tmp_path / "plant"
    main(["init", "Demo", "--root", str(root)])
    ref = FIX.parents[2] / "examples" / "dexpi-reference-pid.xml"
    main(["import-dexpi", str(ref), "--unit", "a", "--root", str(root)])
    ops.insert_in_line(root, line="HV4750.01", after="HV4750.01", cls="BallValve", tag="V-120")
    revise(root, unsaved_sheets(root), "Add V-120")
    set_status(root, "123/A93", "1", "approved", by="J. Lee", date="2026-12-10")
    return root


def _export_revision(root, out, *extra):
    from schemantics_skills.cli import main

    assert main(["export", "123/A93", "-o", str(out), "--format", "plantfile", "--root", str(root), *extra]) == 0
    return yaml.safe_load(out.read_text())["revision"]


def test_plantfile_says_who_approved_and_verified_the_revision(tmp_path):
    from schemantics_skills.model.repo import set_status

    root, out = _approved_plant(tmp_path), tmp_path / "x.plant.yaml"
    rev = _export_revision(root, out)
    assert rev["number"] == 1 and rev["status"] == "approved"
    assert rev["approvals"] == [{"by": "J. Lee", "date": "2026-12-10"}]
    assert not {"installed_date", "installed_by", "verified_by"} & set(rev)  # not installed yet: say nothing

    set_status(root, "123/A93", "1", "as-built", by="S. Park", date="2026-12-20", installed_by="Crew B")
    rev = _export_revision(root, out)
    assert rev["status"] == "as-built" and rev["approvals"][0]["by"] == "J. Lee"
    assert (rev["installed_date"], rev["installed_by"], rev["verified_by"]) == ("2026-12-20", "Crew B", "S. Park")


def test_as_built_plantfile_carries_what_was_recorded_after_the_revision_was_saved(tmp_path):
    """The status is set after saving, and Rev 2 is newer: the as-built file still names Rev 1's verifier."""
    from schemantics_skills.change import ops
    from schemantics_skills.model.repo import revise, set_status, unsaved_sheets

    root, out = _approved_plant(tmp_path), tmp_path / "x.plant.yaml"
    set_status(root, "123/A93", "1", "as-built", by="S. Park", date="2026-12-20")
    ops.remove(root, ref="V-120")
    revise(root, unsaved_sheets(root), "Remove V-120")
    rev = _export_revision(root, out, "--as-built")
    assert (rev["number"], rev["status"], rev["verified_by"]) == (1, "as-built", "S. Park")
    assert "V-120" in out.read_text()


def test_unsaved_changes_are_not_exported_as_approved(tmp_path, capsys):
    from schemantics_skills.change import ops

    root, out = _approved_plant(tmp_path), tmp_path / "x.plant.yaml"
    ops.remove(root, ref="V-120")
    capsys.readouterr()
    rev = _export_revision(root, out)
    assert rev["status"] == "unsaved" and "J. Lee" not in out.read_text()
    printed = capsys.readouterr().out
    assert "unsaved changes" in printed and "J. Lee" not in printed
