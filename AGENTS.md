# AGENTS.md

- Python package `schemantics_skills` in `src/`, managed with `uv` (Python 3.12). Viewer in `viewer/` (TypeScript, Vite; build committed to `viewer/dist/`).
- Checks: `uv run pytest`, `uv run ruff check .`, `pre-commit run --all-files`; viewer: `npm --prefix viewer test`, `npm --prefix viewer run build` (commit `viewer/dist/`), end-to-end `npm --prefix viewer run e2e`.
- Test first. Every plant-file write goes through `ChangeSet`; Claude changes plants only through `schemantics change …`.
- Engineer-facing text never uses git words (branch, commit, merge, pull request, PR, YAML); keep it in `src/schemantics_skills/strings/en.yaml` and `viewer/src/strings.ts`.
- No AGPL/GPL code shipped; `src/schemantics_skills/_vendor/pidkg/` is vendored MIT code (see its NOTICE). No non-commercial data in the repo.
