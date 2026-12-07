# Changelog

## 0.2.1 (2026-12-07)

- **Revision lifecycle.** A revision now moves from issued for review to approved, issued for construction and as-built (installed and verified), recording who and when at each step (`schemantics set-status`, or the viewer's revision panel). The previous as-built revision becomes superseded. Going back needs a reason.
- **As-built view and export.** The viewer shows which revision is as-built and can draw it; `schemantics export --as-built` writes that revision, and every export names its revision and status.
- **Check** lists revisions approved but not yet installed.
- **Scanned and PDF drawings look right.** Pipes are drawn, the original page shows behind the drawing, instrument tags sit inside their bubbles, and new valves are placed between their neighbours.
- **Changes are marked in red on the items themselves**, per drawing, instead of a cloud around them; unsaved changes show on the drawing they belong to.

## 0.2.0

- First public release.
