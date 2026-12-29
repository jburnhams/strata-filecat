# Changelog

Newest first, grouped by day. One entry per change, in the same commit or PR as the change.


## 2026-12-29: browser faults are logged

- Takes strata-react 3.24.6 and starts its client log in the web app's `main.tsx`, so errors and slow or failed requests reach the site's collector.

## 2026-12-27

**Thumbnails of Display P3 photos keep their colours**
- `thumbs.py`: pictures are converted to sRGB with strata-python's reader. Thumbnails already in the cache are not remade.
- strata-python 1.7.4 or later.

## 2026-12-24: Python 3.13 or later

- `requires-python`, `uv.lock` and the lint and type-check targets now say 3.13, the version CI and the deployments already run.

## 2026-12-24: one CI job per PR

- `.github/workflows/ci.yml`: one Linux job with parallel steps replaces the separate jobs a PR waited for.
- `.github/workflows/extended.yml`: other platforms and older Pythons, which nothing waits for.

## 2026-12-23

**macOS CI runs in its own workflow, so nothing waits for it**
Asked: still see real macOS failures, without waiting for runners that are slow to start.

- **new** `.github/workflows/macos.yml`: the macOS jobs, moved as they were.
- The other workflows no longer have macOS in their matrices; docs that describe CI say so.

## 2026-12-11 (a damaged archive no longer stops the run)

**Unreadable archive indexes are skipped (branch `claude/skip-unreadable-archive`).** A zip whose central directory cannot be read raised `BadZipFile` out of `read_index`, which ended the whole scheduled run and failed its unit every five minutes. `run_all` now reports such an archive (and a tar that cannot be read) on stderr and goes on to the rest. `ingest_archive` itself still raises, so `filecat ingest-archive` exits non-zero for a damaged file. Nothing is written for a skipped archive.

- `core.py`: `run_all` catches `BadZipFile`, `tarfile.TarError` and `EOFError` around each pending archive.
- `tests/unit/test_core.py`: a damaged and a good archive are both pending; the damaged one is reported and the good one is catalogued.

## 2026-11-29 (thumbnails by signed link)

**Thumbnails without the database, and strata-python 0.2.28 (branch `claude/project-thread-p3myib`).** `GET /api/files/{id}/thumb` read the catalogue for every picture, so a page of thumbnails held a database connection each: the pattern that ran the shared PostgreSQL out of connections from another app. Pictures now come by signed links (strata_python.links, new in strata-python 0.2.28, which also bounds the Postgres pool and is now the floor).

- `server/app.py`: a file item carries `thumb` and `preview` (as the page shows them: blurred at or above the threshold) and, only when blurred, `thumb_revealed` and `preview_revealed`; each is a signed link to the thumbnail's cache path, served at `/api/thumbs/<signature>/<path>` by `web.add_files` from disk, cached for a year (a row id names its bytes for good). Only a picture not yet in the cache asks the database where its file is, once (`fill`, which commits before rendering). The links follow the cache folder setting while the server runs (`ThumbLinks`); the key is `links.key` in the app's home. **Removed**: `GET /api/files/{id}/thumb` and its `reveal` parameter (its ETag revalidation is not needed: a threshold change hands out the other variant's link).
- `thumbs.py`: `cache_path` and `parse_cache_path` name the cache file and read it back; `cached` is gone (strata-python writes the file atomically).
- `tests/unit/test_server.py`: the links, blurred and clear variants, a made-up or tampered link (404), pictures served with every database call refused, an old row's link not made, the cache folder changed while running. The tests of the old route and of `cached` are gone.
- `web/src/api.ts`: `thumbUrl(file, size, reveal)` picks the item's link. `BrowseScreen.tsx`, `DuplicatesScreen.tsx`: pass the item. `src/mocks/fixtures.ts`, `src/mocks/handlers.ts`: items carry links; the mock serves `/api/thumbs/...` by the variant the path names. `tests/unit/logic.test.ts`: the new `thumbUrl`.
- `web/openapi.json`, `web/src/api.generated.ts`: regenerated.
- `pyproject.toml`: `strata-python[db]>=0.2.28,<0.3`. `uv.lock`: strata-python 0.2.29.
- `AGENTS.md`, `README.md`: pictures by signed link; no route reads the catalogue per picture.

## 2026-11-29 (models service restarts mid-run)

**A scoring run ends cleanly when the strata-models service stops answering, instead of failing.** Found by the first test of the nightly unit: the service was restarted during the run, the run died with a traceback and `OnFailure` alerted. Scores already stored stay (they are written per batch); `sensitive.py` raises `ServiceDown` from the service scorer, `score_pending` prints "stopped early" and returns, and the next run carries on. A service that is down when the run starts is still `sys.exit`, which the unit's `ExecCondition` avoids.

## 2026-11-29 (video frames)

**A video frame ffmpeg did not write no longer stops the scoring run.** Found by the first nightly run over the whole catalogue: ffmpeg exits 0 and writes nothing when a seek lands past the end of a short stream, and `video_frames` then failed on the missing file. `sensitive.py` skips that frame (the others are still scored); `test_sensitive.py` covers it.

## 2026-11-29 (web app, step 3)

**Look-alikes and duplicates (branch `filecat-similar`).** The pHash and SHA-256 work, in the web app.

- `browse.py`: `similar` (files within N bits of a file's pHash, nearest first, identical copies left out; the database finds candidates by banding with bit operations that work on SQLite and PostgreSQL, the exact distance is counted in Python) and `duplicates` (sets of identical files, most wasted space first, keyset-paged, by collection or only across collections, with a minimum size).
- `server/app.py`: `GET /api/files/{id}/similar?distance=` and `GET /api/duplicates`. `web/openapi.json` and `src/api.generated.ts` regenerated.
- `web/`: **Duplicates** screen (sets with how much keeping one would free, where each copy is, Open in Browse; collection and "only sets that span collections" in the URL); the lightbox lists **Look-alikes** beside a picture (a pressed one opens, even from a later page, through the linked-picture read); Duplicates in the menu.
- Tests: `test_browse.py` (similar, no hash, duplicates and paging), `test_server.py`; web: `DuplicatesScreen.test.tsx`, look-alikes in `BrowseScreen.test.tsx`; stories and baselines for the new screen and the lightbox.

## 2026-11-29 (web app, step 2)

**The web app's screens (branch `filecat-web`).** Jonathan: "make full use of strata react and create and update new components there as needed". The new components went to strata-react ([#425](https://github.com/jburnhams/strata-react/pull/425): `RangeSlider`, `Concealed`, `useRevealed`); this is the app on top of them.

- `web/` **new**: the React app, in python-app-template's shape (Vite, Tailwind, strata-react's default look, MSW mock server shared by tests, stories and the visual suite, Storybook, strata-visual baselines, coverage floors, generated API types). Screens: **Browse** (infinite grid of the catalogue; collection, kind, name, sensitive-score range and sort held in the URL; sensitive pictures arrive blurred from the server and are covered with their reason and a Show button, or all at once with a switch; the lightbox shows the file's facts and identical copies, `?view=` in the URL), **System** (`SystemPanel`), **Settings** (blur threshold, score model, colour scheme).
- `cli.py`: `filecat openapi [-o PATH] [--check]` (strata-python's shared command) writes `web/openapi.json`; `server/app.py`: settings numbers on, so the threshold travels as a number with its range.
- `db.py`: `open_engine()` (migrated once) and `Conn(engine, shared=True)`; `server/app.py` keeps one engine per app and takes a connection per request. Found by trying the app: the first thumbnails requested together each opened and migrated the catalogue through Alembic's process-wide state, and a KeyError came back as a 404.
- `thumbs.warm()`: Pillow's plugins load once at start, not on the first threads' first `open`.
- CI: `web` and `visual` jobs in `unit.yml`; `filecat openapi --check`. Tests: `test_server.py` (the schema file matches, one engine under threads), web `tests/` (22).
- Not yet: look-alike (pHash) and duplicate views.

## 2026-11-28 (web app, step 1)

**`filecat serve`: the web app's read-only API (branch `filecat-app`).** Asked for: a UI to search, browse and filter files and images, by collection, pHash and sensitive score, built like python-app-template. This is the backend step; the React screens and the similar/duplicates views follow in their own PRs.

- `server/app.py`, `server/landing.html`: **new**. FastAPI app on strata-python's server skeleton (`/api/health`, `/api/settings`, `/api/system`, `/api/docs`, error answers): `GET /api/collections`, `GET /api/files` (filters, sort, cursor paging, total on the first page), `GET /api/files/{id}` (with copies of the same content), `GET /api/files/{id}/thumb` (small or large).
- `browse.py`: **new**. The queries, framework free: portable SQL with keyset paging for four sorts; `disk_path` keeps everything served under a collection's root.
- `thumbs.py`: **new**. Thumbnails of pictures (Pillow, HEIC with pillow-heif) and videos (one ffmpeg frame), cached on disk by file row, size and variant. Sensitive pictures are blurred on the server (shrunk to 12 px and back up) unless `reveal=true`.
- `appsettings.py`: **new**. `sensitive_threshold`, `thumb_cache`, `sensitive_model` (strata-python settings: `~/.filecat/settings.json`, `FILECAT_<KEY>`).
- `cli.py`: `filecat serve [--host] [--port 8372]`. (strata-python, which brings FastAPI, is a core dependency since the move to strata_python.db; the pictures need the `visual` extra.)
- Review fixes: an old version's row id (`current=0`) gives 404, never the file that replaced it; each thumbnail write uses its own temporary file (concurrent requests); thumbnails are `no-cache` with an ETag naming the variant, so a picture that has since become sensitive is never shown from the browser's copy.
- Tests: `test_browse.py`, `test_server.py` (also green with `--pg`).
- Not yet: the React screens, pHash look-alike and duplicate views, the service unit and deploy notes.

## 2026-11-28

**Move to strata_python.db (branch `claude/project-thread-p3myib`).** Every strata app should be on the same database layer, with the bounded Postgres pools strata-python now has, so filecat leaves omarchy_db (jburnhams/database) for strata_python.db. Same tables, revisions and naming convention: an existing catalogue opens as it is. A live run now needs `STRATA_DB_LIVE=1` where it had `OMARCHY_DB_LIVE=1`.

- `pyproject.toml`, `uv.lock`: the dependency is `strata-python[db]>=0.2.27,<0.3` from PyPI (was `omarchy-db` and strata-python from git); the `sensitive` extra is gone (the models client comes with it); the dev group is `strata-python[dev]` plus Pillow and diff-cover; `[tool.omarchy-db]` is `[tool.strata-db]`; tests no longer switch off strata-python's db plugin.
- `src/filecat/db.py`: `strata_python.db.connect` and `upgrade` (the bounded engine replaces the hand-set `pool_size=2`).
- `src/filecat/models.py`: the base class written out with strata_python.db's `NAMING_CONVENTION` (the same names omarchy_db used).
- `src/filecat/core.py`: `ingest_archive` commits before it reads an archive's index (a tar's is every header in the file) and `scan_root` after reading the root's rows, so no transaction sits idle while the disk is read; on Postgres the server now ends one after 2 min.
- `src/filecat/visual.py`: the visual pass commits before it waits for decodes, and before it decodes a twin in process, for the same reason.
- `src/filecat/sensitive.py`: imports the models client directly.
- `tests/unit/test_transactions.py`: **new**. The tar index, hashing, decoding and scoring each run with no transaction open (the first two failed before the fixes above).
- `tests/unit/test_database.py`, `tests/conftest.py`: strata_python.db's standard tests and plugin.
- `.github/workflows/unit.yml`: `strata-db check` and the tests on a throwaway Postgres (`--pg`) in the job itself, instead of the shared workflow in jburnhams/database. `upgrade-strata-python.yml`: comments for a PyPI pin.
- `AGENTS.md`, `README.md`, `docs/progress.md`: the new layer, the live switch, the commit-before-slow-work rule, and what happened with the draft revision.
- Correction to the entry below: the sensitive-scores migration on main is `709294a82d2e`. `258c616ad7c6` was the draft on the PR branch; a catalogue that had run it could not open ("Can't locate revision") until it was re-stamped.

**Sensitive scores (branch `sensitive-scores`).** One 0-1 number per image for nudity and sexual content, so every collection can be filtered or reviewed the same way.

- `models.py`, migration `709294a82d2e`: **new table** `sensitive_scores` (file_id, model, state ok / unsupported / error, score float, frames for videos).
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
