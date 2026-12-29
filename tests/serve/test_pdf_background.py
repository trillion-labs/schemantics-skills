"""A sheet imported from a multi-page PDF shows its own page behind the drawing, as an image a browser can show."""

import json
import shutil
from pathlib import Path

import pytest
from PIL import Image

from schemantics_skills.cli import main
from schemantics_skills.serve import serve


def req(srv, method, path):
    import http.client

    c = http.client.HTTPConnection("127.0.0.1", srv.port, timeout=30)
    c.request(method, path, headers={"Host": f"127.0.0.1:{srv.port}", "Cookie": f"{srv.cookie_name}={srv.token}"})
    return c.getresponse()


MINI = Path(__file__).resolve().parents[1] / "fixtures" / "pidkg" / "mini_plant"


@pytest.fixture
def pdf_plant(tmp_path):
    pages = [Image.new("RGB", (420, 297), c) for c in ("white", "red")]  # page 2 is red
    pdf = tmp_path / "set.pdf"
    pages[0].save(pdf, save_all=True, append_images=pages[1:])
    work = tmp_path / "work"
    shutil.copytree(MINI / "extract", work / "extract")  # two sheets: pages 1 and 2
    root = tmp_path / "plant"
    assert main(["init", "T", "--root", str(root)]) == 0
    assert main(["import-pages", str(work), "--unit", "u", "--drawing", str(pdf), "--root", str(root)]) == 0
    return root


def test_pdf_sheet_background_is_its_page_as_png(pdf_plant):
    srv = serve(pdf_plant, agent_cmd=["true"], poll=0.1)
    try:
        plant = json.loads(req(srv, "GET", "/api/plant").read())
        uid = next(u for u, s in plant["sheets"].items() if s["sheet"]["source"]["page"] == 2)
        url = plant["drawings"][uid]
        assert url.endswith(".png")
        r = req(srv, "GET", url)
        assert r.status == 200 and r.getheader("Content-Type") == "image/png"
        from io import BytesIO

        img = Image.open(BytesIO(r.read())).convert("RGB")
        assert img.getpixel((img.width // 2, img.height // 2))[0] > 200  # the red page, not the first page
        assert img.getpixel((img.width // 2, img.height // 2))[1] < 60
    finally:
        srv.close()
