import { describe, expect, it } from "vitest";
import { importKind } from "./importer";

describe("importKind", () => {
  it("imports DEXPI files directly", () => {
    expect(importKind("123-A93.xml")).toBe("dexpi");
    expect(importKind("PID.DEXPI")).toBe("dexpi");
  });
  it("sends scans and PDFs to Claude", () => {
    for (const f of ["sheet.pdf", "scan.PNG", "a.jpg", "b.jpeg", "c.tif", "d.tiff"]) expect(importKind(f)).toBe("scan");
  });
  it("refuses anything else", () => {
    expect(importKind("notes.docx")).toBe("unsupported");
    expect(importKind("noextension")).toBe("unsupported");
  });
});
