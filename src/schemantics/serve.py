"""Local plant viewer server (spec §4/§5, plan Task 8).

Binds 127.0.0.1 only. A random token is handed out once in the printed URL (`/?t=<token>`); the first visit
turns it into an HttpOnly, SameSite=Strict cookie. Every request must carry that cookie, the exact Host, and
(when present) the exact Origin, or it gets 403. The chat box runs the user's own Claude Code with an allow
list of `Read` and `schemantics` commands only, so every plant change goes through the safe change commands.
"""

from __future__ import annotations

import hashlib
import json
import os
import queue
import secrets
import signal
import subprocess
import threading
import time
from dataclasses import dataclass, field
from http import HTTPStatus
from http.cookies import SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, quote, unquote, urlparse

from .dexpi.graphics.svg import render_svg
from .dexpi.overlay import ExportInvalid, export_sheet
from .errors import plain_message
from .model.diff import diff_worktree, load_at_ref
from .model.names import labels
from .model.plant import Plant
from .model.repo import NewErrors, NothingToUndo, revise, undo, unsaved_sheets
from .strings import say


PLUGIN_ROOT = Path(__file__).resolve().parents[2]
REPLY_RULE = (
    "You are helping a process engineer change P&IDs. Change the plant only with `schemantics change` commands. "
    "Reply in one or two plain sentences in drawing terms: drawing numbers, tags, revisions, saved or unsaved. "
    "Never mention files, folders or version control."
)
DEFAULT_AGENT = [
    "claude",
    "-p",
    "--verbose",
    "--output-format",
    "stream-json",
    "--permission-mode",
    "dontAsk",  # refuse anything not allowed below; acceptEdits would auto-approve rm/mv/sed on plant files
    "--setting-sources",
    "",  # ignore settings files, including a .claude/settings.json inside a shared plant folder
    "--plugin-dir",
    str(PLUGIN_ROOT),
    "--append-system-prompt",
    REPLY_RULE,
    "--disallowedTools",
    "Edit,Write,NotebookEdit,MultiEdit",
    "--allowedTools",
    "Read,Bash(schemantics:*)",
]
VIEWER = PLUGIN_ROOT / "viewer" / "dist" / "index.html"
FALLBACK_PAGE = "<!doctype html><meta charset=utf-8><title>Schemantics</title><pre id=d></pre><script>const D=/*__PLANT_DATA__*/null;document.getElementById('d').textContent=JSON.stringify(D&&D.index,null,2)</script>"
CHUNK = 256 * 1024
AGENT_TIMEOUT = 15 * 60  # seconds
MAX_UPLOAD = 200 * 2**20  # bytes
CSP = (
    "default-src 'self'; script-src 'self' 'unsafe-inline'; style-src 'self' 'unsafe-inline'; "
    "img-src 'self' data: blob:; font-src 'self' data:; connect-src 'self'; object-src 'none'; "
    "base-uri 'none'; form-action 'none'; frame-ancestors 'none'"
)


@dataclass
class Server:
    root: Path
    port: int
    token: str
    httpd: ThreadingHTTPServer
    thread: threading.Thread
    agent_cmd: list[str]
    poll: float
    agent_timeout: float = AGENT_TIMEOUT
    busy: threading.Lock = field(default_factory=threading.Lock)
    stopping: threading.Event = field(default_factory=threading.Event)
    page_cache: dict = field(default_factory=dict)  # (pdf path, mtime, page) -> PNG bytes

    @property
    def cookie_name(self) -> str:
        """Per port: browsers share cookies across ports on one host, so two viewers would log each other out."""
        return f"schemantics_token_{self.port}"

    @property
    def url(self) -> str:
        return f"http://127.0.0.1:{self.port}/?t={self.token}"

    def close(self) -> None:
        self.stopping.set()
        self.httpd.shutdown()
        self.httpd.server_close()
        self.thread.join(timeout=5)


# ---------- plant data ----------


def render_pdf_page_png(path: Path, page: int, width: int = 3000) -> bytes:
    """Render one page (1-based) of a PDF as PNG, about `width` pixels wide."""
    import io

    import pypdfium2 as pdfium

    pdf = pdfium.PdfDocument(str(path))
    try:
        pg = pdf[max(0, min(page, len(pdf)) - 1)]
        img = pg.render(scale=width / pg.get_width()).to_pil()
    finally:
        pdf.close()
    buf = io.BytesIO()
    img.save(buf, "PNG", optimize=True)
    return buf.getvalue()


def _source_bytes(root: Path, sheet: dict) -> bytes | None:
    src = sheet["sheet"]["source"]
    return (root / src["file"]).read_bytes() if src.get("kind") == "dexpi" and src.get("file") else None


def _sheet_svg(root: Path, sheet: dict) -> str:
    source = _source_bytes(root, sheet)
    try:
        xml = export_sheet(sheet, source).xml
    except Exception:  # an unexportable draft still shows: draw the source plus generated symbols
        xml = source
    return render_svg(xml, sheet)


def plant_data(root: Path) -> dict:
    plant = Plant.load(root)
    sheets = {s["sheet"]["uid"]: {"file": rel, **s} for rel, s in plant.sheets.items()}
    drawings = {}
    for uid, s in sheets.items():
        f = s["sheet"]["source"].get("file")
        if s["sheet"]["source"].get("kind") != "dexpi" and f:
            suffix = Path(f).suffix.lower()
            drawings[uid] = f"/drawings/{uid}{'.png' if suffix == '.pdf' else suffix}"  # a PDF page is sent as PNG
    try:
        diff = diff_worktree(root)
    except Exception:
        diff = {"added": {}, "removed": {}, "changed": []}
    names, removed, removed_from = labels(plant), [], {}
    if any(diff["removed"].values()):
        last = load_at_ref(root, "HEAD")
        old, names = last.by_uid(), {**labels(last), **names}
        sheet_of_file = {s["file"]: uid for uid, s in sheets.items()}
        for lst in diff["removed"].values():
            for o in lst:
                rel, _, obj = old.get(o["uid"], (None, None, {}))
                removed_from[o["uid"]] = sheet_of_file.get(rel)
                if obj.get("kind"):
                    removed.append(
                        {
                            "uid": o["uid"],
                            "name": names[o["uid"]],
                            "kind": obj["kind"],
                            "class": obj["class"],
                            "sheet": sheet_of_file.get(rel),
                        }
                    )
    return {
        "name": (plant.index.get("plant") or {}).get("name", ""),
        "index": plant.index,
        "sheets": sheets,
        "svg": {uid: _sheet_svg(root, s) for uid, s in sheets.items()},
        "diff": diff,
        "drawings": drawings,
        "names": names,
        "removed": removed,  # items only: the views draw these
        "removed_from": removed_from,  # everything removed -> the sheet it was on
        "unsaved": [
            plant.sheets[rel]["sheet"]["drawing_number"] for rel in unsaved_sheets(root) if rel in plant.sheets
        ],
    }


def revision_data(root: Path, sheet_uid: str, rev: str) -> dict | None:
    """One drawing as saved at revision `rev`, and what that revision changed since the one before it."""
    from .model.diff import _git_show, diff_plants, load_at_ref
    from .model.repo import rev_tag, tag_exists

    current = Plant.load(root)
    rel = next((r for r, s in current.sheets.items() if s["sheet"]["uid"] == sheet_uid), None)
    if rel is None:
        return None
    sheet_now = current.sheets[rel]["sheet"]
    revs = [str(r["rev"]) for r in sheet_now.get("revisions") or []]
    tag = rev_tag(sheet_now["drawing_number"], rev)
    if rev not in revs or not tag_exists(root, tag):
        return None

    def at(t: str) -> tuple[dict, bytes | None] | None:
        sheet = load_at_ref(root, t).sheets.get(rel)
        if sheet is None:
            return None
        src = sheet["sheet"].get("source") or {}
        data = _git_show(root, t, src["file"]) if src.get("kind") == "dexpi" and src.get("file") else None
        return sheet, data

    sheet, source = at(tag)
    i = revs.index(rev)
    previous = revs[i - 1] if i > 0 else None
    before = at(rev_tag(sheet_now["drawing_number"], previous)) if previous else None
    old_plant, new_plant = Plant(index={}, sheets={rel: (before or (sheet,))[0]}), Plant(index={}, sheets={rel: sheet})
    diff = diff_plants(old_plant, new_plant)
    removed = []
    if before:
        old = {o["uid"]: o for o in before[0].get("items") or []}
        for o in diff["removed"].get("items") or []:
            item = old.get(o["uid"])
            if item:
                removed.append(
                    {
                        "uid": item["uid"],
                        "name": item.get("tag") or item["class"],
                        "bbox": item["position"]["bbox"],
                        "kind": item["kind"],
                        "class": item["class"],
                    }
                )
    try:
        xml = export_sheet(sheet, source).xml
    except Exception:
        xml = source
    entry = next(r for r in sheet["sheet"]["revisions"] if str(r["rev"]) == rev)
    return {
        "rev": rev,
        "previous": previous,
        "description": entry.get("description", ""),
        "date": entry.get("date"),
        "status": entry.get("status"),
        "svg": render_svg(xml, sheet),
        "diff": diff,
        "names": {**labels(old_plant), **labels(new_plant)},
        "removed": removed,
        "sheet": sheet,  # the 3D views draw the revision's own plant data
    }


def review_change(root: Path, body: dict) -> str:
    """Run one review operation sent by the viewer: confirm, fix, mark-area, unmark-area, add-item, insert-in-line."""
    from .change import ops

    op = body.get("op")
    by = str(body.get("by") or "").strip()

    def drawing() -> str | None:
        uid = body.get("sheet")
        if not uid:
            return None
        for s in Plant.load(root).sheets.values():
            if s["sheet"]["uid"] == uid:
                return s["sheet"]["drawing_number"]
        raise ops.ChangeRefused("that drawing is no longer in this plant")

    def box() -> str:
        b = body.get("bbox")
        if not (isinstance(b, list) and len(b) == 4 and all(isinstance(v, (int, float)) for v in b)):
            raise ops.ChangeRefused("draw a box on the drawing first")
        return ",".join(str(v) for v in b)

    if op == "confirm":
        return ops.confirm(root, refs=[str(r) for r in body.get("refs") or []], by=by)
    if op == "fix":
        if not by:
            raise ops.ChangeRefused("say who confirms it: enter your name")
        ref = str(body.get("ref") or "")
        ops.set_attribute(root, ref=ref, key="tag", value=str(body.get("tag") or "").strip())
        return ops.confirm(root, refs=[ref], by=by)
    if op == "mark-area":
        state = body.get("state")
        if state not in ("reviewed", "unreadable"):
            raise ops.ChangeRefused("mark the area reviewed or unreadable")
        return ops.mark_area(root, bbox=box(), state=state, by=by, note=body.get("note") or None, sheet=drawing())
    if op == "unmark-area":
        return ops.unmark_area(root, uid=str(body.get("uid") or ""))
    if op == "add-item":
        kind = body.get("kind")
        if kind not in ("instrument", "equipment"):
            raise ops.ChangeRefused("add an instrument or equipment here; a valve goes on its pipe")
        ops.add_item(
            root, cls=str(body.get("cls") or ""), kind=kind, tag=body.get("tag") or None, bbox=box(), sheet=drawing()
        )
        return f"added {body.get('tag') or 'the item'}"
    if op == "insert-in-line":
        ops.insert_in_line(
            root, line=str(body.get("line") or ""), after=None, cls=str(body.get("cls") or ""),
            tag=body.get("tag") or None, bbox=box(),
        )  # fmt: skip
        return f"added {body.get('tag') or 'the valve'}"
    raise ops.ChangeRefused("the viewer can't make that change")


def _plant_mtimes(root: Path) -> tuple:
    files = [root / "plant.yaml", *sorted((root / "units").rglob("*.plant.yaml"))]
    return tuple((str(p), p.stat().st_mtime_ns, p.stat().st_size) for p in files if p.exists())


def _prompt(root: Path, text: str, selection: list[str]) -> str:
    plant = Plant.load(root)
    idx = plant.by_uid()
    names = []
    for uid in selection or []:
        obj = idx.get(uid, (None, None, {}))[2]
        names.append(obj.get("tag") or obj.get("line_number") or uid)
    name = (plant.index.get("plant") or {}).get("name", root.name)
    return f"Use the plant-moc skill. Plant repo: {name}. Selected: {', '.join(names) or 'nothing'}.\n\n{text}"


def _progress_text(event: dict) -> str | None:
    """One short line per stream-json event worth showing (assistant text, or the command it runs)."""
    if event.get("type") != "assistant":
        return None
    for part in (event.get("message") or {}).get("content") or []:
        if part.get("type") == "text" and part.get("text", "").strip():
            return part["text"].strip().splitlines()[0][:200]
        if part.get("type") == "tool_use":
            cmd = (part.get("input") or {}).get("command") or ""
            if cmd.strip().startswith(
                "schemantics "
            ):  # other steps are internal (and mostly refused by the allow list)
                return cmd.strip()[:200]
    return None


# ---------- HTTP ----------


def _handler(srv_ref: list[Server]):
    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"
        server_version = "schemantics"

        def log_message(self, *a):  # quiet
            pass

        @property
        def srv(self) -> Server:
            return srv_ref[0]

        # ----- guards -----
        def _origin_ok(self) -> bool:
            want = f"127.0.0.1:{self.srv.port}"
            if self.headers.get("Host") != want:
                return False
            origin = self.headers.get("Origin")
            return origin is None or origin == f"http://{want}"

        def _cookie_ok(self) -> bool:
            c = SimpleCookie(self.headers.get("Cookie") or "")
            name = self.srv.cookie_name
            return name in c and secrets.compare_digest(c[name].value, self.srv.token)

        def _deny(self) -> None:
            if self.command == "POST":
                self.rfile.read(int(self.headers.get("Content-Length") or 0))
            self._send(HTTPStatus.FORBIDDEN, b"Forbidden", "text/plain")

        def _send(self, status, body: bytes, ctype: str, headers: dict | None = None) -> None:
            self.send_response(status)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            for k, v in (headers or {}).items():
                self.send_header(k, v)
            self.end_headers()
            self.wfile.write(body)

        def _json(self, obj, status=HTTPStatus.OK) -> None:
            self._send(status, json.dumps(obj).encode(), "application/json")

        def _body(self) -> dict:
            n = int(self.headers.get("Content-Length") or 0)
            if not n:
                return {}
            try:
                return json.loads(self.rfile.read(n) or b"{}")
            except json.JSONDecodeError:
                return {}

        def _sse_start(self) -> None:
            self.send_response(HTTPStatus.OK)
            self.send_header("Content-Type", "text/event-stream")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Connection", "close")
            self.end_headers()
            self.close_connection = True

        def _sse(self, event: str, data: dict) -> None:
            self.wfile.write(f"event: {event}\ndata: {json.dumps(data)}\n\n".encode())
            self.wfile.flush()

        # ----- routes -----
        def do_GET(self):
            if not self._origin_ok():
                return self._deny()
            url = urlparse(self.path)
            if url.path == "/":
                t = (parse_qs(url.query).get("t") or [""])[0]
                if t and secrets.compare_digest(t, self.srv.token):
                    cookie = f"{self.srv.cookie_name}={self.srv.token}; HttpOnly; SameSite=Strict; Path=/"
                    return self._index({"Set-Cookie": cookie})
                return self._index() if self._cookie_ok() else self._deny()
            if not self._cookie_ok():
                return self._deny()
            if url.path == "/api/plant":
                return self._json(plant_data(self.srv.root))
            if url.path == "/api/events":
                return self._events()
            if url.path.startswith("/drawings/"):
                return self._drawing(url.path.rsplit("/", 1)[1])
            if url.path.startswith("/api/export/"):
                return self._export(url.path.rsplit("/", 1)[1])
            if url.path == "/api/check":
                from .commands.check_cmds import run_check

                problems = run_check(self.srv.root)
                counts = {k: sum(p["severity"] == k for p in problems) for k in ("error", "warning", "info")}
                return self._json({"counts": counts, "problems": problems})
            if url.path.startswith("/api/revision/"):
                parts = url.path.split("/")[3:]
                data = revision_data(self.srv.root, *parts) if len(parts) == 2 else None
                if data is None:
                    return self._send(HTTPStatus.NOT_FOUND, b"Not found", "text/plain")
                return self._json(data)
            return self._send(HTTPStatus.NOT_FOUND, b"Not found", "text/plain")

        def do_POST(self):
            if not (self._origin_ok() and self._cookie_ok()):
                return self._deny()
            path = urlparse(self.path).path
            if path in ("/api/import", "/api/inbox"):  # raw file bodies, not JSON
                return self._upload(path)
            body = self._body()
            if path == "/api/ask":
                return self._ask(body)
            if path == "/api/set-status":
                if not self.srv.busy.acquire(blocking=False):
                    return self._json({"message": say("busy")}, HTTPStatus.CONFLICT)
                try:
                    return self._set_status(body)
                finally:
                    self.srv.busy.release()
            if path == "/api/change":
                if not self.srv.busy.acquire(blocking=False):
                    return self._json({"message": say("busy")}, HTTPStatus.CONFLICT)
                try:
                    return self._change(body)
                finally:
                    self.srv.busy.release()
            if path in ("/api/undo", "/api/revise"):
                if not self.srv.busy.acquire(blocking=False):
                    return self._json({"message": say("busy")}, HTTPStatus.CONFLICT)
                try:
                    return self._undo() if path == "/api/undo" else self._revise(body)
                finally:
                    self.srv.busy.release()
            return self._send(HTTPStatus.NOT_FOUND, b"Not found", "text/plain")

        def _upload(self, path: str) -> None:
            n = int(self.headers.get("Content-Length") or 0)
            if n <= 0 or n > MAX_UPLOAD:
                self.rfile.read(max(n, 0))
                return self._json(
                    {"message": say("upload_size", mb=MAX_UPLOAD // 2**20)}, HTTPStatus.REQUEST_ENTITY_TOO_LARGE
                )
            data = self.rfile.read(n)
            filename = Path(unquote(self.headers.get("X-Filename") or "drawing")).name or "drawing"
            if path == "/api/inbox":
                return self._inbox(filename, data)
            if not self.srv.busy.acquire(blocking=False):
                return self._json({"message": say("busy")}, HTTPStatus.CONFLICT)
            try:
                from .commands.dexpi_cmds import DrawingExists, import_dexpi
                from .dexpi.project import NotDrawable, WrongDexpiVersion

                try:
                    done = import_dexpi(
                        self.srv.root,
                        data,
                        unit=unquote(self.headers.get("X-Unit") or "") or "unit-1",
                        drawing=unquote(self.headers.get("X-Drawing") or "") or None,
                        stem=Path(filename).stem,
                    )
                except DrawingExists as e:
                    return self._json({"message": say("drawing_exists", sheet=e.drawing)}, HTTPStatus.CONFLICT)
                except (WrongDexpiVersion, NotDrawable) as e:
                    return self._json({"message": str(e)}, HTTPStatus.UNPROCESSABLE_ENTITY)
                except Exception as e:
                    status = (
                        HTTPStatus.UNPROCESSABLE_ENTITY if type(e).__name__ == "XMLSyntaxError" else HTTPStatus.CONFLICT
                    )
                    return self._json({"message": plain_message(e)}, status)
                self._json(done)
            finally:
                self.srv.busy.release()

        def _inbox(self, filename: str, data: bytes) -> None:
            """Save a scan or PDF where Claude can read it; the viewer then asks Claude to import it."""
            inbox = self.srv.root / "inbox"
            inbox.mkdir(exist_ok=True)
            stem, suffix, n = Path(filename).stem, Path(filename).suffix, 1
            target = inbox / filename
            while target.exists():
                n += 1
                target = inbox / f"{stem} ({n}){suffix}"
            target.write_bytes(data)
            self._json({"path": f"inbox/{target.name}"})

        def _index(self, headers: dict | None = None) -> None:
            page = VIEWER.read_text() if VIEWER.exists() else FALLBACK_PAGE
            data = json.dumps(plant_data(self.srv.root)).replace("<", "\\u003c")  # no markup can leave the data
            html = page.replace("/*__PLANT_DATA__*/null", data, 1)
            self._send(
                HTTPStatus.OK,
                html.encode(),
                "text/html; charset=utf-8",
                {**(headers or {}), "Content-Security-Policy": CSP},
            )

        def _events(self) -> None:
            self._sse_start()
            last = _plant_mtimes(self.srv.root)
            try:
                self.wfile.write(b": connected\n\n")
                self.wfile.flush()
                beat = time.monotonic()
                while not self.srv.stopping.is_set():
                    time.sleep(self.srv.poll)
                    now = _plant_mtimes(self.srv.root)
                    if now != last:
                        last = now
                        self._sse("plant-changed", {})
                    elif time.monotonic() - beat > 15:
                        self.wfile.write(b": ping\n\n")
                        self.wfile.flush()
                        beat = time.monotonic()
            except (BrokenPipeError, ConnectionResetError):
                pass

        def _sheet(self, uid: str) -> tuple[Plant, dict] | None:
            plant = Plant.load(self.srv.root)
            for s in plant.sheets.values():
                if s["sheet"]["uid"] == uid:
                    return plant, s
            return None

        def _drawing(self, name: str) -> None:
            found = self._sheet(name.split(".", 1)[0])
            f = found and found[1]["sheet"]["source"].get("file")
            path = (self.srv.root / f).resolve() if f else None
            if not path or not path.is_file() or self.srv.root.resolve() not in path.parents:
                return self._send(HTTPStatus.NOT_FOUND, b"Not found", "text/plain")
            if path.suffix.lower() == ".pdf" and name.lower().endswith(".png"):
                return self._pdf_page(path, int(found[1]["sheet"]["source"].get("page") or 1))
            st = path.stat()
            etag = '"' + hashlib.sha1(f"{st.st_size}-{st.st_mtime_ns}".encode()).hexdigest() + '"'
            if self.headers.get("If-None-Match") == etag:
                self.send_response(HTTPStatus.NOT_MODIFIED)
                self.send_header("ETag", etag)
                self.send_header("Content-Length", "0")
                return self.end_headers()
            ctype = {
                ".png": "image/png",
                ".jpg": "image/jpeg",
                ".jpeg": "image/jpeg",
                ".pdf": "application/pdf",
                ".svg": "image/svg+xml",
                ".tif": "image/tiff",
                ".tiff": "image/tiff",
            }
            self.send_response(HTTPStatus.OK)
            self.send_header("Content-Type", ctype.get(path.suffix.lower(), "application/octet-stream"))
            self.send_header("Transfer-Encoding", "chunked")
            self.send_header("ETag", etag)
            self.send_header("Cache-Control", "private, max-age=0, must-revalidate")
            self.send_header("Content-Security-Policy", "sandbox")  # a drawing (e.g. SVG) never runs script
            self.send_header("X-Content-Type-Options", "nosniff")
            self.end_headers()
            with path.open("rb") as fh:
                while chunk := fh.read(CHUNK):
                    self.wfile.write(b"%x\r\n%s\r\n" % (len(chunk), chunk))
            self.wfile.write(b"0\r\n\r\n")

        def _pdf_page(self, path: Path, page: int) -> None:
            """One page of a PDF as PNG: a browser can't show a PDF in an image (cached per file and page)."""
            st = path.stat()
            key = (str(path), st.st_mtime_ns, page)
            png = self.srv.page_cache.get(key)
            if png is None:
                png = render_pdf_page_png(path, page)
                self.srv.page_cache[key] = png
            self._send(HTTPStatus.OK, png, "image/png", {"Cache-Control": "private, max-age=0, must-revalidate"})

        def _export(self, uid: str) -> None:
            found = self._sheet(uid)
            if not found:
                return self._send(HTTPStatus.NOT_FOUND, b"Not found", "text/plain")
            sheet = found[1]
            try:
                result = export_sheet(sheet, _source_bytes(self.srv.root, sheet))
                xml = result.xml
            except ExportInvalid as e:
                return self._json({"message": say("export_invalid", reason=str(e))}, HTTPStatus.UNPROCESSABLE_ENTITY)
            name = "".join(c if c.isalnum() or c in "-_" else "-" for c in sheet["sheet"]["drawing_number"])
            self._send(
                HTTPStatus.OK,
                xml,
                "application/xml",
                {
                    "Content-Disposition": f'attachment; filename="{name}.dexpi.xml"',
                    # review I7: tell the viewer what DEXPI could not carry
                    "X-Schemantics-Notes": quote("\n".join(result.report)) if result.report else "",
                },
            )

        def _undo(self) -> None:
            try:
                files = undo(self.srv.root)
            except NothingToUndo:
                return self._json({"message": say("nothing_to_undo")}, HTTPStatus.CONFLICT)
            except Exception as e:
                return self._json({"message": plain_message(e)}, HTTPStatus.CONFLICT)
            self._json({"message": say("undone", n=len(files))})

        def _revise(self, body: dict) -> None:
            root = self.srv.root
            sheets = unsaved_sheets(root)
            if not sheets:
                return self._json({"message": say("nothing_to_save")}, HTTPStatus.CONFLICT)
            desc = (body.get("description") or "").strip() or "Change"
            names = {rel: s["sheet"]["drawing_number"] for rel, s in Plant.load(root).sheets.items()}
            try:
                revs = revise(root, sheets, desc, accept=str(body.get("accept") or ""))
            except NewErrors as e:
                return self._json({"message": plain_message(e), "new_errors": e.errors}, HTTPStatus.CONFLICT)
            except Exception as e:  # review I8/I9: always answer with a sentence
                return self._json({"message": plain_message(e)}, HTTPStatus.CONFLICT)
            self._json({"revisions": {names.get(rel, rel): rev for rel, rev in revs.items()}})

        def _change(self, body: dict) -> None:
            """The viewer's review tools. Each runs the same change operation the command line does."""
            try:
                message = review_change(self.srv.root, body)
            except Exception as e:  # always answer with a sentence
                return self._json({"message": plain_message(e)}, HTTPStatus.CONFLICT)
            self._json({"message": message})

        def _set_status(self, body: dict) -> None:
            from .model.repo import StatusRefused, set_status

            try:
                rev = set_status(
                    self.srv.root,
                    str(body.get("sheet") or ""),
                    str(body.get("rev") or ""),
                    str(body.get("status") or ""),
                    by=str(body.get("by") or ""),
                    date=body.get("date") or None,
                    installed_by=body.get("installed_by") or None,
                    note=body.get("note") or None,
                    reopen=body.get("reopen") or None,
                )
            except StatusRefused as e:
                return self._json({"message": str(e)}, HTTPStatus.CONFLICT)
            except Exception as e:  # always answer with a sentence
                return self._json({"message": plain_message(e)}, HTTPStatus.CONFLICT)
            self._json({"rev": rev["rev"], "status": rev["status"]})

        def _ask(self, body: dict) -> None:
            if not self.srv.busy.acquire(blocking=False):
                return self._json({"message": say("busy")}, HTTPStatus.CONFLICT)
            try:
                self._sse_start()
                text = str(body.get("text") or "").strip()
                if not text:
                    return self._sse("error", {"message": say("ask_empty")})
                prompt = _prompt(self.srv.root, text, [str(s) for s in body.get("selection") or []])
                env = {**os.environ, "PATH": f"{PLUGIN_ROOT / 'bin'}{os.pathsep}{os.environ.get('PATH', '')}"}
                try:
                    proc = subprocess.Popen(  # prompt on stdin: --allowedTools takes a list and would eat it
                        self.srv.agent_cmd,
                        cwd=self.srv.root,
                        env=env,
                        stdin=subprocess.PIPE,
                        stdout=subprocess.PIPE,
                        stderr=subprocess.PIPE,
                        text=True,
                        start_new_session=True,  # its own process group, so stopping it stops its commands too
                    )
                    proc.stdin.write(prompt)
                    proc.stdin.close()
                except (FileNotFoundError, PermissionError):
                    return self._sse("error", {"message": say("agent_missing")})
                try:
                    self._run_agent(proc)
                finally:
                    _stop(proc)  # review I4: never leave Claude running once this request is over
            except (BrokenPipeError, ConnectionResetError):
                pass
            finally:
                self.srv.busy.release()

        def _run_agent(self, proc) -> None:
            lines: queue.Queue = queue.Queue()
            err_tail: list[str] = []

            def pump_out():
                for line in proc.stdout:
                    lines.put(line)
                lines.put(None)  # end of output

            def pump_err():  # its own thread: a full stderr pipe would otherwise stall Claude (review I4)
                for line in proc.stderr:
                    err_tail.append(line)
                    del err_tail[:-50]

            threading.Thread(target=pump_out, daemon=True).start()
            threading.Thread(target=pump_err, daemon=True).start()
            deadline, beat, final = time.monotonic() + self.srv.agent_timeout, time.monotonic(), ""
            while True:
                if time.monotonic() > deadline:
                    return self._sse("error", {"message": say("agent_timeout")})
                try:
                    line = lines.get(timeout=0.5)
                except queue.Empty:
                    if time.monotonic() - beat > 5:  # notices a closed tab even while Claude is quiet
                        self.wfile.write(b": working\n\n")
                        self.wfile.flush()
                        beat = time.monotonic()
                    continue
                if line is None:
                    break
                try:
                    ev = json.loads(line)
                except json.JSONDecodeError:
                    continue
                if ev.get("type") == "result":
                    final = str(ev.get("result") or "")
                msg = _progress_text(ev)
                if msg:
                    self._sse("progress", {"text": msg})
                    beat = time.monotonic()
            if proc.wait() != 0:
                tail = "".join(err_tail[-20:]).strip().splitlines()[-1:] or [""]
                return self._sse("error", {"message": say("agent_failed", reason=tail[0][:300])})
            self._sse("done", {"text": final})

    return Handler


def _stop(proc) -> None:
    if proc.poll() is None:
        try:
            os.killpg(proc.pid, signal.SIGTERM)
            proc.wait(timeout=5)
        except (ProcessLookupError, subprocess.TimeoutExpired):
            try:
                os.killpg(proc.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            proc.wait()


def serve(
    root: Path,
    port: int = 0,
    agent_cmd: list[str] | None = None,
    poll: float = 1.0,
    agent_timeout: float = AGENT_TIMEOUT,
) -> Server:
    root = Path(root).resolve()
    ref: list[Server] = []
    httpd = ThreadingHTTPServer(("127.0.0.1", port), _handler(ref))
    httpd.daemon_threads = True
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    srv = Server(
        root,
        httpd.server_address[1],
        secrets.token_urlsafe(24),
        httpd,
        thread,
        list(agent_cmd or DEFAULT_AGENT),
        poll,
        agent_timeout,
    )
    ref.append(srv)
    thread.start()
    return srv
