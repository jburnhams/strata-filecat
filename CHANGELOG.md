# Changelog

Newest first, grouped by day. One entry per change, in the same commit or PR as the change.

## 2026-11-28 (web app, step 1)

**`filecat serve`: the web app's read-only API (branch `filecat-app`).** Asked for: a UI to search, browse and filter files and images, by collection, pHash and sensitive score, built like python-app-template. This is the backend step; the React screens and the similar/duplicates views follow in their own PRs.

- `server/app.py`, `server/landing.html`: **new**. FastAPI app on strata-python's server skeleton (`/api/health`, `/api/settings`, `/api/system`, `/api/docs`, error answers): `GET /api/collections`, `GET /api/files` (filters, sort, cursor paging, total on the first page), `GET /api/files/{id}` (with copies of the same content), `GET /api/files/{id}/thumb` (small or large).
- `browse.py`: **new**. The queries, framework free: portable SQL with keyset paging for four sorts; `disk_path` keeps everything served under a collection's root.
- `thumbs.py`: **new**. Thumbnails of pictures (Pillow, HEIC with pillow-heif) and videos (one ffmpeg frame), cached on disk by file row, size and variant. Sensitive pictures are blurred on the server (shrunk to 12 px and back up) unless `reveal=true`.
- `appsettings.py`: **new**. `sensitive_threshold`, `thumb_cache`, `sensitive_model` (strata-python settings: `~/.filecat/settings.json`, `FILECAT_<KEY>`).
- `cli.py`: `filecat serve [--host] [--port 8372]`. `pyproject.toml`: extra `app`; `httpx` in dev for the test client.
- Review fixes: an old version's row id (`current=0`) gives 404, never the file that replaced it; each thumbnail write uses its own temporary file (concurrent requests); thumbnails are `no-cache` with an ETag naming the variant, so a picture that has since become sensitive is never shown from the browser's copy.
- Tests: `test_browse.py`, `test_server.py` (also green with `--pg`).
- Not yet: the React screens, pHash look-alike and duplicate views, the service unit and deploy notes.

## 2026-11-28

**Sensitive scores (branch `sensitive-scores`).** One 0-1 number per image for nudity and sexual content, so every collection can be filtered or reviewed the same way.

- `models.py`, migration `258c616ad7c6`: **new table** `sensitive_scores` (file_id, model, state ok / unsupported / error, score float, frames for videos).
- `sensitive.py`: **new**. `score_pending` (time-boxed, resumable, same shape as the visual hashes): paths go to the strata-models service's `nsfw` role in batches of 32 at low priority; identical files (same SHA-256) copy the score; unreadable files are recorded once. `summary`.
- `cli.py`: `filecat sensitive [--seconds N] [--collection C] [--model KEY] [--stop-when CMD]`; not part of `filecat run`. `report` shows counts at 0.5 and 0.9.
- `pyproject.toml`: extra `sensitive` (strata-python's models client). Tests use a fake scorer.
- Video: five ffmpeg frames, the highest wins (`frames` column). Not done: camera RAW, HEIC where the service has no HEIF support, per-category scores (gore, violence).

## 2026-11-15

**File labels from a profile (branch `file-labels`).** Exports often carry labels next to the file (a sidecar listing the people in a photo, say). filecat stays service-neutral: a profile opts in with `label_exts` and `labels(rel_path)`; filecat reads each current file once and stores the result.

- `models.py`, migrations `8c561a25a69a` (tables) and `83083cb708ae` (`source` joins the primary key; existing rows kept): **new tables** `file_labels` (file_id, source, kind, value; index on kind, value) and `label_scans` (file_id, source, state ok / none / error: what has been looked at).
- `labels.py`: **new**. `read_pending` (time-boxed, resumable; profiles without `labels` skipped), `summary`, `find`.
- `cli.py`: `filecat labels [--seconds N] [--collection C]` reads; `filecat labels --find KIND=VALUE` lists files. `filecat run` also reads labels. `report` shows label counts per collection.
- Callers can attach their own labels: `filecat labels --import FILE --source NAME` (JSON lines `{collection, root, path, labels: [[kind, value]]}`, `-` is stdin) or `labels.put(...)`; a re-import replaces that source's labels of the file, labels from other sources (the profile's own) stay; files not in the catalogue are counted, not added (scan first). Labels go next to the hashes: `file_labels` joins `files` and `visual_hashes`.
- Lookups by label and by file that follow copies: `filecat labels --find KIND=VALUE [--similar BITS]` (the files with the label, plus files with identical content or within BITS of the pHash, marked `~`) and `filecat labels --of COLLECTION:ROOT:PATH [--similar BITS]` (the file's own labels and those of its identical and similar copies, with how each was reached and who set it). `visual.Index` answers "which files are within N bits" through banding.
- `profiles.py` docstring: the optional `labels` hook.
- Review fixes: the time budget is checked per file, and results are collected with no write transaction open and written in batches of 50, so a slow label source (network mount) cannot lock the catalogue for other writers.

## 2026-11-14 (later)

**Visual hashes: reuse and workers (branch `visual-hash-reuse-workers`).** The first full run over a real photo library would decode every file row, including every byte-identical copy.

- `visual.py`: a file with the same SHA-256 as one already hashed copies that row instead of decoding again (also between files of one batch). Decoding runs in `--workers` processes (default 2, niced by 10, spawn context); only the parent process touches the database. `--workers 1` stays in-process.
- `cli.py`: `--workers` on `visual-hash` and `run`. The output reports how many hashes were reused.
- Review fixes: decoding is bounded to a small chunk in flight (workers x 4) and the time budget and `--stop-when` are rechecked between chunks, so a slice ends promptly; a same-SHA twin of a file that hit an I/O error is decoded from its own path instead of inheriting the error.
- Tests: reuse across and within a batch, pool results equal in-process results.

## 2026-11-14

**Perceptual hashes of image files (branch `visual-hash`).** To find the same picture across different files (resized, recompressed, another format) and visually similar ones, e.g. to attach metadata from one export to your own copy of a photo.

- `src/filecat/visual.py`: **new**. 64-bit pHash (greyscale 32x32, DCT, 8x8 low frequencies vs the median), pure Python on top of Pillow (about 1.6 ms for the DCT; decoding dominates). EXIF orientation is applied first. JPEG, PNG, GIF, BMP, TIFF and WebP through Pillow; HEIC/HEIF/AVIF with pillow-heif. Animated files: first frame. Unreadable files are recorded once as `unsupported`/`error`, not retried.
- `models.py`, migration `e9abb7519e6d`: **new table `visual_hashes`** (file_id, algo, state, hash as signed BIGINT, width, height), one row per file version.
- `cli.py`: `filecat visual-hash [--seconds N] [--collection C]` and `filecat similar [--distance 6] [--across] [--collection C]` (groups of byte-different images within a Hamming distance; exact copies are left to `dups`). `filecat run` also runs the visual pass when Pillow is installed. `report` shows the visual-hash count per collection.
- `pyproject.toml`: optional extra `visual` (pillow, pillow-heif), also in the dev group so the tests cover it. Without the extra everything else works as before.
- Review fixes: the visual pass pages by id so images not on disk yet cannot stall a slice, honours `--stop-when`, and `similar` keeps matches inside crowded bands (identical hashes joined, distinct ones compared; a warning if a band is too crowded to compare).
- Not covered: camera RAW (needs the embedded preview), video (see `docs/progress.md`), crops and rotations by other than EXIF (pHash is not invariant to them).

## 2026-11-10

**Move to uv, ruff, pyright and the shared strata-python gate (branch `claude/project-thread-iw7199`)**
Every Python project should use the same tooling as [python-app-template](https://github.com/jburnhams/python-app-template): uv, ruff with `ruff format`, pyright and ty, one `scripts/check` gate, and dependencies kept current. Behaviour of the program is unchanged.

- `pyproject.toml`, `uv.lock`: hatchling instead of setuptools; a `dev` group (pytest tooling, ruff, pyright, ty, strata-python for its gate); git sources for `omarchy-db` and `strata-python`; ruff `E,F,I,B,UP,SIM,RUF,C4,PT,S,TID` with `pytest.importorskip` banned, line length 120 (was 400), pyright strict ratchet starting at `__init__.py`, ty, coverage floor 90 (92% measured). `requirements.txt` and `requirements-test.txt`: **removed**. `scripts/check`: **new**.
- `src/`, `tests/`: `ruff format` and import sorting (mechanical). `core.py`: `--stop-when` runs the user's own shell command, marked `noqa: S602` with that reason.
- `.github/workflows/unit.yml`: uv, current action versions, the gate once on Linux 3.13, tests on three operating systems; the `database` job installs with `uv pip install -e . --group dev`. `upgrade-strata-python.yml`: **new**, weekly PR that moves the library pin after the gate. `.github/dependabot.yml`: ecosystem `uv` instead of `pip`.
- `README.md`, `AGENTS.md`: commands for uv. The one-off SQLite-to-PostgreSQL migration scripts (`scripts/cutover.sh`, `scripts/import-sqlite`) and the test for the latter are removed.

## 2026-11-11

**Public-readiness scrub.** `AGENTS.md` now states the repo is public and must stay generic; hostnames, machine paths and personal names removed from docs, comments and tests; the project description no longer mentions a specific machine.
