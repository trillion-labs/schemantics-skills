import http.client
import json
import os
import sys
import threading
import time
from pathlib import Path

import pytest

from schemantics.cli import main
from schemantics.model.plant import Plant
from schemantics.serve import serve

REF = Path(__file__).resolve().parents[2] / "examples" / "dexpi-reference-pid.xml"


@pytest.fixture(scope="module")
def plant_template(tmp_path_factory):
    root = tmp_path_factory.mktemp("tpl") / "plant"
    assert main(["init", "Demo", "--root", str(root)]) == 0
    assert main(["import-dexpi", str(REF), "--unit", "area-47", "--root", str(root)]) == 0
    return root


@pytest.fixture
def plant(tmp_path, plant_template):
    import shutil

    root = tmp_path / "plant"
    shutil.copytree(plant_template, root, symlinks=True)
    return root


def fake_agent(tmp_path: Path, body: str) -> list[str]:
    script = tmp_path / "agent.py"
    script.write_text(body)
    return [sys.executable, str(script)]


@pytest.fixture
def server(plant):
    srv = serve(plant, agent_cmd=["true"], poll=0.1)
    yield srv
    srv.close()


def req(srv, method, path, body=None, cookie=True, host=None, origin=None, headers=None):
    c = http.client.HTTPConnection("127.0.0.1", srv.port, timeout=30)
    h = {"Host": host or f"127.0.0.1:{srv.port}"}
    if cookie:
        h["Cookie"] = f"{srv.cookie_name}={srv.token}"
    if origin:
        h["Origin"] = origin
    if body is not None:
        h["Content-Type"] = "application/json"
        body = json.dumps(body)
    h.update(headers or {})
    c.request(method, path, body=body, headers=h)
    return c.getresponse()


def sse(resp) -> list[tuple[str, dict]]:
    events, name = [], None
    for raw in resp.read().decode().splitlines():
        if raw.startswith("event: "):
            name = raw[7:]
        elif raw.startswith("data: "):
            events.append((name, json.loads(raw[6:])))
    return events


def test_no_cookie_403(server):
    assert req(server, "GET", "/api/plant", cookie=False).status == 403


def test_wrong_token_403(server):
    assert req(server, "GET", "/?t=nope", cookie=False).status == 403
    r = req(server, "GET", "/api/plant", cookie=False, headers={"Cookie": f"{server.cookie_name}=nope"})
    assert r.status == 403


def test_foreign_origin_403(server):
    assert req(server, "POST", "/api/undo", body={}, origin="http://evil.example").status == 403


def test_wrong_host_403(server):
    assert req(server, "GET", "/api/plant", host=f"localhost:{server.port}").status == 403
    assert req(server, "GET", "/api/plant", host="evil.example").status == 403


def test_cookie_set_on_root(server):
    r = req(server, "GET", f"/?t={server.token}", cookie=False)
    assert r.status == 200
    cookie = r.getheader("Set-Cookie")
    assert f"{server.cookie_name}={server.token}" in cookie
    assert "HttpOnly" in cookie and "SameSite=Strict" in cookie and "Path=/" in cookie
    assert b"__PLANT_DATA__" not in r.read()


def test_plant_json(server):
    r = req(server, "GET", "/api/plant")
    data = json.loads(r.read())
    (uid,) = data["svg"]
    assert data["svg"][uid].startswith("<svg") and data["name"] == "Demo"
    assert set(data) >= {"index", "sheets", "svg", "diff", "drawings"}


def test_ask_runs_agent_with_allow_list(plant, tmp_path):
    log = tmp_path / "argv.json"
    cmd = fake_agent(
        tmp_path,
        f"import json,sys; json.dump([*sys.argv, sys.stdin.read()], open({str(log)!r}, 'w')); "
        "print(json.dumps({'type': 'assistant', 'message': {'content': "
        "[{'type': 'text', 'text': 'Looking at the drawing'}]}}))",
    )
    srv = serve(plant, agent_cmd=cmd)
    try:
        events = sse(req(srv, "POST", "/api/ask", body={"text": "add a valve", "selection": []}))
    finally:
        srv.close()
    assert events[-1][0] == "done"
    assert ("progress", {"text": "Looking at the drawing"}) in events
    argv = json.loads(log.read_text())
    prompt = argv[-1]  # the prompt arrives on stdin: --allowedTools takes a list and would swallow a trailing prompt
    assert argv[:-1] == cmd[1:]  # sys.argv omits the interpreter
    assert prompt.startswith("Use the plant-moc skill. Plant repo: Demo. Selected: nothing.")
    assert prompt.endswith("add a valve")
    from schemantics.serve import DEFAULT_AGENT

    allowed = DEFAULT_AGENT[DEFAULT_AGENT.index("--allowedTools") + 1]
    assert allowed == "Read,Bash(schemantics:*)" and "Edit" not in allowed and "Write" not in allowed


def test_ask_names_selection_by_tag(plant, tmp_path):
    log = tmp_path / "argv.json"
    cmd = fake_agent(tmp_path, f"import json,sys; json.dump([*sys.argv, sys.stdin.read()], open({str(log)!r}, 'w'))")
    uid = Plant.load(plant).resolve("P4711")
    srv = serve(plant, agent_cmd=cmd)
    try:
        sse(req(srv, "POST", "/api/ask", body={"text": "x", "selection": [uid]}))
    finally:
        srv.close()
    assert "Selected: P4711." in json.loads(log.read_text())[-1]


def test_ask_busy_409(plant, tmp_path):
    cmd = fake_agent(tmp_path, "import time; time.sleep(1.5)")
    srv = serve(plant, agent_cmd=cmd)
    try:
        t = threading.Thread(target=lambda: req(srv, "POST", "/api/ask", body={"text": "a"}).read())
        t.start()
        time.sleep(0.4)
        assert req(srv, "POST", "/api/ask", body={"text": "b"}).status == 409
        assert req(srv, "POST", "/api/undo", body={}).status == 409
        t.join()
    finally:
        srv.close()


def test_ask_agent_missing_error_event(plant):
    before = {p: p.read_bytes() for p in plant.rglob("*.plant.yaml")}
    srv = serve(plant, agent_cmd=["/nonexistent/claude"])
    try:
        events = sse(req(srv, "POST", "/api/ask", body={"text": "a"}))
    finally:
        srv.close()
    assert events[-1][0] == "error" and "Claude Code" in events[-1][1]["message"]
    assert {p: p.read_bytes() for p in plant.rglob("*.plant.yaml")} == before


def test_events_fire_on_change(server, plant):
    c = http.client.HTTPConnection("127.0.0.1", server.port, timeout=10)
    c.request(
        "GET",
        "/api/events",
        headers={"Host": f"127.0.0.1:{server.port}", "Cookie": f"{server.cookie_name}={server.token}"},
    )
    r = c.getresponse()
    assert r.getheader("Content-Type").startswith("text/event-stream")
    time.sleep(0.3)
    sheet = next(plant.rglob("*.plant.yaml"))
    sheet.write_text(sheet.read_text() + "\n")
    os.utime(sheet, (time.time() + 5, time.time() + 5))
    line = b""
    deadline = time.time() + 5
    while b"plant-changed" not in line and time.time() < deadline:
        line = r.fp.readline()
    assert b"plant-changed" in line


def test_large_drawing_streams(plant, tmp_path):
    big = plant / "drawings" / "big.png"
    big.parent.mkdir(exist_ok=True)
    with big.open("wb") as f:
        f.truncate(60 * 1024 * 1024)
    sheet_file = next(plant.rglob("*.plant.yaml"))
    import yaml

    s = yaml.safe_load(sheet_file.read_text())
    s["sheet"]["uid"] = s["sheet"]["uid"][:-1] + ("A" if s["sheet"]["uid"][-1] != "A" else "B")
    s["sheet"]["drawing_number"] = "SCAN-1"
    s["sheet"]["source"] = {"kind": "scan", "file": "drawings/big.png"}
    s["items"], s["lines"], s["signals"], s["loops"] = s["items"][:1], [], [], []
    s["connectors"], s["boundaries"] = [], []
    for i in s["items"]:
        i.pop("dexpi_id", None)
        i["uid"] = i["uid"][:-1] + ("Z" if i["uid"][-1] != "Z" else "Y")
    (sheet_file.parent / "scan-1.plant.yaml").write_text(yaml.safe_dump(s))
    idx = yaml.safe_load((plant / "plant.yaml").read_text())
    idx["units"][0]["sheets"].append(str((sheet_file.parent / "scan-1.plant.yaml").relative_to(plant)))
    (plant / "plant.yaml").write_text(yaml.safe_dump(idx))
    srv = serve(plant, agent_cmd=["true"])
    try:
        body = req(srv, "GET", "/api/plant").read()
        assert len(body) < 1024 * 1024
        url = json.loads(body)["drawings"][s["sheet"]["uid"]]
        r = req(srv, "GET", url)
        assert r.status == 200 and r.getheader("Transfer-Encoding") == "chunked"
        etag = r.getheader("ETag")
        assert etag and len(r.read()) == 60 * 1024 * 1024
        assert req(srv, "GET", url, headers={"If-None-Match": etag}).status == 304
    finally:
        srv.close()


def test_undo_endpoint(server, plant):
    from schemantics.change import ops

    ops.set_attribute(plant, ref="P4711", key="tag", value="P4711A")
    r = req(server, "POST", "/api/undo", body={})
    assert r.status == 200
    assert Plant.load(plant).resolve("P4711")
    assert req(server, "POST", "/api/undo", body={}).status == 409


def test_revise_endpoint(server, plant):
    from schemantics.change import ops

    ops.set_attribute(plant, ref="P4711", key="tag", value="P4711A")
    r = req(server, "POST", "/api/revise", body={"description": "Add spare pump"})
    assert r.status == 200 and json.loads(r.read())["revisions"] == {"123/A93": "1"}


def test_revise_endpoint_lists_new_errors_and_takes_a_reason(server, plant):
    from schemantics.change import ops

    ops.add_signal(plant, frm="P4711", to="HV4750.01", type="electrical", purpose="trip")
    assert req(server, "POST", "/api/revise", body={"description": "Add the trip"}).status == 200
    ops.remove(plant, ref="HV4750.01")
    r = req(server, "POST", "/api/revise", body={"description": "Remove the valve"})
    data = json.loads(r.read())
    assert r.status == 409 and {e["rule"] for e in data["new_errors"]} == {"interlock_broken", "loop_broken"}
    assert "--accept" not in data["message"]  # a person in the viewer has no command line
    r = req(server, "POST", "/api/revise", body={"description": "Remove the valve", "accept": "Moves next week"})
    assert r.status == 200
    (sheet,) = Plant.load(plant).sheets.values()
    assert sheet["sheet"]["revisions"][-1]["accepted_errors"]["reason"] == "Moves next week"


def test_set_status_endpoint(server, plant):
    """R7: the viewer records a revision's next step with a person's name."""
    from schemantics.change import ops

    ops.set_attribute(plant, ref="P4711", key="tag", value="P4711A")
    assert req(server, "POST", "/api/revise", body={"description": "Spare pump"}).status == 200
    body = {"sheet": "123/A93", "rev": "1", "status": "approved", "by": "J. Kim"}
    r = req(server, "POST", "/api/set-status", body=body)
    assert r.status == 200
    rev1 = next(iter(Plant.load(plant).sheets.values()))["sheet"]["revisions"][-1]
    assert rev1["status"] == "approved" and rev1["approvals"][0]["by"] == "J. Kim"
    r = req(server, "POST", "/api/set-status", body={**body, "status": "as-built"})  # no date
    assert r.status == 409 and "date" in json.loads(r.read())["message"]


def test_export_endpoint(server, plant):
    uid = next(iter(Plant.load(plant).sheets.values()))["sheet"]["uid"]
    r = req(server, "GET", f"/api/export/{uid}")
    assert r.status == 200 and "attachment" in r.getheader("Content-Disposition")
    assert r.read() == (plant / "units/area-47/123-a93.dexpi-source.xml").read_bytes()


def test_progress_hides_non_schemantics_commands():
    from schemantics.serve import _progress_text

    def tool(cmd):
        return {"type": "assistant", "message": {"content": [{"type": "tool_use", "input": {"command": cmd}}]}}

    assert _progress_text(tool("schemantics diff --json")) == "schemantics diff --json"
    assert _progress_text(tool("grep -n uid units/a/x.plant.yaml")) is None
    assert (
        _progress_text(
            {
                "type": "assistant",
                "message": {"content": [{"type": "tool_use", "name": "Read", "input": {"file_path": "/x"}}]},
            }
        )
        is None
    )


def test_default_agent_loads_plugin_and_blocks_file_edits():
    from schemantics.serve import DEFAULT_AGENT, PLUGIN_ROOT

    assert DEFAULT_AGENT[DEFAULT_AGENT.index("--plugin-dir") + 1] == str(PLUGIN_ROOT)
    blocked = DEFAULT_AGENT[DEFAULT_AGENT.index("--disallowedTools") + 1].split(",")
    assert {"Edit", "Write", "NotebookEdit"} <= set(blocked)
    rule = DEFAULT_AGENT[DEFAULT_AGENT.index("--append-system-prompt") + 1]
    assert "drawing" in rule


def test_agent_runs_fenced():
    """acceptEdits auto-approves rm/mv/sed; dontAsk refuses everything not on the allow list (review C1)."""
    from schemantics.serve import DEFAULT_AGENT

    assert DEFAULT_AGENT[DEFAULT_AGENT.index("--permission-mode") + 1] == "dontAsk"
    assert "acceptEdits" not in DEFAULT_AGENT and "bypassPermissions" not in DEFAULT_AGENT
    # no settings files: a shared plant folder's .claude/settings.json must not widen the allow list
    assert DEFAULT_AGENT[DEFAULT_AGENT.index("--setting-sources") + 1] == ""


def test_two_viewers_keep_their_own_cookies(plant, tmp_path):
    """Review I3: browsers share cookies across ports, so each viewer needs its own cookie name."""
    a, b = serve(plant, agent_cmd=["true"]), serve(plant, agent_cmd=["true"])
    try:
        assert a.cookie_name != b.cookie_name and str(a.port) in a.cookie_name
        both = f"{a.cookie_name}={a.token}; {b.cookie_name}={b.token}"
        for srv in (a, b):
            assert req(srv, "GET", "/api/plant", cookie=False, headers={"Cookie": both}).status == 200
    finally:
        a.close()
        b.close()


def _alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    return True


def test_closing_the_tab_stops_claude(plant, tmp_path):
    """Review I4: a closed tab must stop the agent before the plant is free for the next change."""
    pid_file = tmp_path / "pid"
    cmd = fake_agent(
        tmp_path,
        f"import json,os,sys,time; open({str(pid_file)!r},'w').write(str(os.getpid()))\n"
        "for i in range(300):\n"
        "    print(json.dumps({'type':'assistant','message':{'content':[{'type':'text','text':f'step {i}'}]}}), flush=True)\n"
        "    time.sleep(0.1)",
    )
    srv = serve(plant, agent_cmd=cmd)
    try:
        c = http.client.HTTPConnection("127.0.0.1", srv.port, timeout=10)
        c.request(
            "POST",
            "/api/ask",
            body=json.dumps({"text": "a"}),
            headers={
                "Host": f"127.0.0.1:{srv.port}",
                "Cookie": f"{srv.cookie_name}={srv.token}",
                "Content-Type": "application/json",
            },
        )
        r = c.getresponse()
        r.fp.readline()
        r.close()  # like closing the tab: drop the stream and the socket
        c.close()
        deadline = time.time() + 8
        while time.time() < deadline and (not pid_file.exists() or _alive(int(pid_file.read_text()))):
            time.sleep(0.2)
        assert not _alive(int(pid_file.read_text()))
        assert not srv.busy.locked()
    finally:
        srv.close()


def test_agent_time_limit(plant, tmp_path):
    srv = serve(plant, agent_cmd=fake_agent(tmp_path, "import time; time.sleep(30)"), agent_timeout=1)
    try:
        events = sse(req(srv, "POST", "/api/ask", body={"text": "a"}))
    finally:
        srv.close()
    assert events[-1][0] == "error" and "too long" in events[-1][1]["message"]


def test_agent_that_writes_lots_of_errors_does_not_hang(plant, tmp_path):
    cmd = fake_agent(
        tmp_path,
        "import json,sys; sys.stderr.write('x' * 300000); sys.stderr.flush(); "
        "print(json.dumps({'type':'result','result':'ok'}))",
    )
    srv = serve(plant, agent_cmd=cmd, agent_timeout=20)
    try:
        events = sse(req(srv, "POST", "/api/ask", body={"text": "a"}))
    finally:
        srv.close()
    assert events[-1] == ("done", {"text": "ok"})


def test_export_warns_about_changes_left_out(server, plant):
    """Review I7: the viewer download must say when DEXPI could not carry a change."""
    from schemantics.change import ops

    ops.add_signal(plant, frm="P4711", to="HV4750.01", type="electrical", purpose="trip")
    uid = next(iter(Plant.load(plant).sheets.values()))["sheet"]["uid"]
    r = req(server, "GET", f"/api/export/{uid}")
    r.read()
    assert r.status == 200 and r.getheader("X-Schemantics-Notes")


def test_revise_errors_come_back_as_messages(server, plant):
    """Review I8/I9: Save as revision with an altered original DEXPI file answers with a message."""
    from schemantics.change import ops

    ops.set_attribute(plant, ref="P4711", key="name", value="Feed")
    src = plant / "units/area-47/123-a93.dexpi-source.xml"
    src.write_bytes(src.read_bytes() + b" ")
    r = req(server, "POST", "/api/revise", body={"description": "x"})
    assert r.status == 409 and "original DEXPI file" in json.loads(r.read())["message"]


def test_page_is_protected_against_injected_markup(server, plant):
    """Review minor 1: text from a plant file cannot open a script in the viewer."""
    import yaml as _yaml

    sheet_file = plant / "units/area-47/123-a93.plant.yaml"
    s = _yaml.safe_load(sheet_file.read_text())
    s["sheet"]["title"] = "<!--<script>alert(1)</script>"
    sheet_file.write_text(_yaml.safe_dump(s))
    r = req(server, "GET", f"/?t={server.token}", cookie=False)
    page = r.read().decode()
    assert "<!--<script>" not in page
    assert "script-src" in (r.getheader("Content-Security-Policy") or "")


def test_revision_shows_what_it_changed(server, plant):
    """Click a revision: its drawing, and what changed since the revision before it."""
    from schemantics.change import ops
    from schemantics.model.repo import revise, unsaved_sheets

    ops.insert_in_line(plant, line="HV4750.01", after="HV4750.01", cls="BallValve", tag="V-120")
    revise(plant, unsaved_sheets(plant), "Add V-120")
    p = Plant.load(plant)
    uid = next(iter(p.sheets.values()))["sheet"]["uid"]
    v120 = p.resolve("V-120")

    one = json.loads(req(server, "GET", f"/api/revision/{uid}/1").read())
    assert one["rev"] == "1" and one["previous"] == "0" and one["description"] == "Add V-120"
    assert [a["uid"] for a in one["diff"]["added"]["items"]] == [v120]
    assert f'data-uid="{v120}"' in one["svg"]
    assert any(i["uid"] == v120 for i in one["sheet"]["items"])  # 3D views draw the revision's own plant data

    zero = json.loads(req(server, "GET", f"/api/revision/{uid}/0").read())
    assert zero["previous"] is None and not any(zero["diff"]["added"].values())
    assert f'data-uid="{v120}"' not in zero["svg"]

    assert req(server, "GET", f"/api/revision/{uid}/9").status == 404


def test_revision_lists_removed_items_with_their_place(server, plant):
    from schemantics.change import ops
    from schemantics.model.repo import revise, unsaved_sheets

    ops.insert_in_line(plant, line="HV4750.01", after="HV4750.01", cls="BallValve", tag="V-120")
    revise(plant, unsaved_sheets(plant), "Add V-120")
    ops.remove(plant, ref="V-120")
    revise(plant, unsaved_sheets(plant), "Remove V-120")
    uid = next(iter(Plant.load(plant).sheets.values()))["sheet"]["uid"]
    two = json.loads(req(server, "GET", f"/api/revision/{uid}/2").read())
    (gone,) = two["removed"]
    assert gone["name"] == "V-120" and len(gone["bbox"]) == 4
    assert gone["kind"] == "piping_component" and gone["class"] == "BallValve"  # so the lists can file it


def upload(srv, path, body: bytes, headers: dict, cookie=True):
    c = http.client.HTTPConnection("127.0.0.1", srv.port, timeout=60)
    h = {"Host": f"127.0.0.1:{srv.port}", "Content-Type": "application/octet-stream", **headers}
    if cookie:
        h["Cookie"] = f"{srv.cookie_name}={srv.token}"
    c.request("POST", path, body=body, headers=h)
    return c.getresponse()


def test_import_button_imports_a_dexpi_file(tmp_path):
    from urllib.parse import quote

    root = tmp_path / "empty"
    main(["init", "Empty", "--root", str(root)])
    srv = serve(root, agent_cmd=["true"])
    try:
        r = upload(
            srv,
            "/api/import",
            REF.read_bytes(),
            {"X-Filename": "ref.xml", "X-Unit": quote("냉각 area"), "X-Drawing": quote("P-200 냉각")},
        )
        body = json.loads(r.read())
        assert r.status == 200 and body["drawing"] == "P-200 냉각" and body["items"] > 20
        (sheet,) = Plant.load(root).sheets.values()
        assert sheet["sheet"]["revisions"][-1]["rev"] == "0"
        again = upload(
            srv,
            "/api/import",
            REF.read_bytes(),
            {"X-Filename": "ref.xml", "X-Unit": "u", "X-Drawing": quote("P-200 냉각")},
        )
        assert again.status == 409 and "already in this plant" in json.loads(again.read())["message"]
        bad = upload(srv, "/api/import", b"not xml at all", {"X-Filename": "x.xml", "X-Unit": "u"})
        assert bad.status == 422 and "not a DEXPI file" in json.loads(bad.read())["message"]
        no_drawing = REF.read_bytes().replace(b'"Core/Diagram.Diagram"', b'"Core/Diagram.Other"')
        bad = upload(srv, "/api/import", no_drawing, {"X-Filename": "x.xml", "X-Unit": "u"})
        assert bad.status == 422 and "has no drawing in it" in json.loads(bad.read())["message"]
        assert len(Plant.load(root).sheets) == 1
        assert upload(srv, "/api/import", REF.read_bytes(), {"X-Unit": "u"}, cookie=False).status == 403
    finally:
        srv.close()


def test_scans_are_saved_to_the_inbox_for_claude(server, plant):
    r = upload(server, "/api/inbox", b"%PDF-1.4 scan", {"X-Filename": "../../evil/P&ID sheet 3.pdf"})
    body = json.loads(r.read())
    assert r.status == 200 and body["path"] == "inbox/P&ID sheet 3.pdf"
    assert (plant / "inbox" / "P&ID sheet 3.pdf").read_bytes() == b"%PDF-1.4 scan"
    second = json.loads(upload(server, "/api/inbox", b"other", {"X-Filename": "P&ID sheet 3.pdf"}).read())
    assert second["path"] != body["path"]  # never overwrites


def test_check_endpoint_marks_new_problems(server, plant):
    from schemantics.change import ops

    ops.add_item(plant, cls="Tank", kind="equipment", tag=None, near="T4750")
    data = json.loads(req(server, "GET", "/api/check").read())
    assert data["counts"]["error"] == 0
    assert any(p["rule"] == "missing_tag" and p["new"] for p in data["problems"])
