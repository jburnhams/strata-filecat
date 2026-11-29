# strata-filecat progress

## 2026-11-07: created
Extracted from the `exports-catalog` script that was written the same day for a large Google Takeout (multi-TiB, with the same file in several zips, nested earlier exports and several versions per path). First as `exports-catalog` for one collection, then generalised in a few hours into collections + roots + profiles in one DB, so that duplicates can be found across services.

Decisions:
- One DB, not one per collection: the value is cross-collection duplicates.
- SQLite, standard library only. Keep it on fast storage (small random writes are slow on archive disks).
- CRC32 from archive indexes is free but 32 bits: candidates only. SHA-256 is the proof, computed lazily and resumably.
- Keep every version of a path (`current` flag) instead of overwriting: the exports overwrite each other on disk, the history is the point.
- Service-specific path rules are not here. `takeout` is a plugin from strata-takeout (entry point group `filecat.profiles`).
- It never extracts, moves or deletes. Acting on duplicates (hard links, deletion) would be a separate, reviewed step.

Found by the first unit tests: scan generations were `int(time.time())`, so two scans in the same second could not tell which files had been seen (a vanished file was not marked missing). Now a counter. The same bug was in the original script (harmless there: scans are minutes apart).

Open: a `filecat verify` pass (re-hash a sample, flag changed files), a schema migration helper for the next schema change, an `--exclude` option for `scan`, and a streaming SHA-256 option while extracting (the extractor currently hashes from disk afterwards).

## 2026-11-07: PostgreSQL
- The catalogue can live in PostgreSQL: schema `filecat` of a shared database (see jburnhams/database), through omarchy_db (SQLAlchemy Core + Alembic); since 2026-11-28 through strata_python.db (below). Same tables (BIGINT for sizes, mtimes, CRC32; BYTEA for SHA-256); the queries keep sqlite3 style via `db.Conn`. SQLite still works (tests, other machines); an old SQLite catalogue (user_version 2) is adopted by stamping it at revision 0001.
- Where: `FILECAT_DB`, else `~/.config/filecat/database` (so the timer, the Takeout inbox and a shell all agree), else the SQLite file.
- Ported for Postgres: `RETURNING id` instead of `lastrowid`, no aliases in HAVING/ORDER BY, `COUNT(sha256)` instead of a boolean sum, typed COALESCE, hex of a BLOB per dialect, Decimal sums. scan_root reads a root's rows once and marks unchanged files in batches (a query per file is slow against a server). Hashing ends its read transaction before hashing a file.
- Measured on a snapshot of the real catalogue (438,681 file rows): import + verify 18 s (163 MB in Postgres); report 0.8 s (SQLite 1.3 s); dups 0.02 s; re-ingesting a 10,824-entry Takeout part 4.7 s (SQLite 2.1 s: a round trip per entry).
- A one-off SQLite-to-PostgreSQL import/cutover script existed for the first deployment; removed once done (2026-11-11).

## 2026-11-14: visual hashes
- pHash, 64 bits, one row per file version in `visual_hashes` (algo column so another hash can be added beside it). Hamming search is done in Python with banding (a pair within d bits agrees exactly on one of d+1 bands), not in SQL: SQLite has no XOR or popcount, and a few hundred thousand hashes group in seconds. Distance <= 6 of 64 is the "same picture" default.
- Why pHash and not dHash/aHash: it survives resizing, recompression, format change and mild edits best of the cheap hashes. It does not survive crops or rotation; semantic embeddings (pgvector) are the next layer and a separate piece (model choice by eval in strata-models).
- Formats: Pillow natively (JPEG, PNG, GIF, BMP, TIFF, WebP) plus HEIC/HEIF/AVIF through pillow-heif. **Not done: camera RAW** (CR2, NEF, ARW, DNG: use the embedded JPEG preview, e.g. via rawpy or exiftool) **and video**.
- Video idea: ffmpeg grabs N frames at fixed fractions of the duration (say 10%, 30%, 50%, 70%, 90%), pHash each, store the sequence plus duration in a `video_hashes` table; two videos match when duration is within a few percent and most frames are within the distance. That finds re-encodes and different resolutions of one clip; it does not find trimmed versions (would need frame-level indexing).
- Reuse + workers (same day): identical bytes (same SHA-256) copy the hash, so a library with many duplicate copies decodes each picture once; reuse needs the SHA-256 pass to have run. Two niced decoding processes by default, to go easy on a machine that also serves other jobs.

## 2026-11-15: CI on omarchy-db next to strata-python
The shared `database` job broke on main when strata-python 0.2.x started registering a db pytest plugin (`strata_python_db`) whose fixtures share names with `omarchy_db.testing`'s standard tests ("the strata_python.db fixtures are off"). Workaround: the job passes `-p no:strata_python_db`. Proper fix, later: move filecat to `strata_python.db` (rename `[tool.omarchy-db]` to `[tool.strata-db]`, `STRATA_DB_*` variables) as strata-stills did.

## 2026-11-28: sensitive scores
- Model choice (made in strata-models, see its docs/progress.md): a binary NSFW image classifier (Marqo's ViT-tiny at 384 px) beat the NudeNet detector on a hand-checked sample of 341 ordinary photos: NudeNet gave 0.45-0.7 to everyday pictures and 0.38-0.44 to explicit ones, so its box score is not a fraction of anything; the classifier is near 0 or 1 with doubtful pictures in between.
- Stored as one float per (file version, model key) in `sensitive_scores`; `state` keeps unreadable files from being retried. Only the number is stored, the cut-off is the caller's.
- Not in `filecat run`: scoring needs the GPU service, so a backfill is started on purpose (`filecat sensitive --seconds N`).
- Video: five frames at 10, 30, 50, 70 and 90 % of the duration, score each, keep the maximum and the frame count; a short scene between frames can be missed. Open: camera RAW (embedded preview), gore and violence as separate scores (zero-shot CLIP prompts were useless in the first try, a vision-language model needs a labelled sample).

## 2026-11-28: on strata_python.db, and the draft revision

- filecat moved from omarchy_db to strata_python.db, the database layer every strata app uses, as the 2026-11-15 note planned: `[tool.strata-db]`, `strata-db check` / `revision`, the strata-python pytest plugin and its standard tests, `STRATA_DB_LIVE=1` instead of `OMARCHY_DB_LIVE=1`. Same naming convention, same tables and revisions, so an existing catalogue needs no change. CI runs `strata-db check` and the tests on a throwaway Postgres itself (`--pg`) instead of the shared workflow in jburnhams/database.
- strata_python.db bounds every Postgres engine (a few connections, a 10 s wait for one, a 2 min statement timeout and a 2 min idle-in-transaction timeout), because the shared server's connections had run out. filecat holds one connection for a whole run and SQLAlchemy begins a transaction at the first query, even a read, so a slow step after a query left a session idle inside a transaction. Two such steps were found and now commit first: `ingest_archive` (a tar's index is every header, so reading it can take minutes) and the visual pass (it waited for a chunk of decodes, and decoded a twin in process, after its reuse lookups). `scan_root` also commits after its read of the root's rows. The SHA-256, labels and sensitive passes already committed before their slow work. `test_transactions.py` records the connection's state at each slow step.
- The draft of the sensitive-scores revision (258c616ad7c6, on the PR branch) was applied to a live catalogue before main shipped the same migration as 709294a82d2e; connect then failed with "Can't locate revision 258c616ad7c6" until the version was re-stamped at 709294a82d2e by hand. The draft lacked only the `frames` column,; the live table was checked afterwards and has it, so no repair revision is needed. Lesson: a revision ID is final once a branch runs against a live catalogue; a change after that is a new revision, not a regenerated one.

## 2026-11-28: web app, design
Read-only browse and filter UI for the catalogue, in this repo (the app needs the catalogue code directly), following python-app-template's shape (FastAPI + strata-react, same checks). Decisions: sensitive pictures are blurred on the server (a pasted thumbnail URL must not show more than the page), threshold a setting; thumbnails generated on demand and cached by file row (a changed file is a new row, so no invalidation); only paths under a registered root are served and files only inside never-extracted archives show metadata; no login and 127.0.0.1 by default, like other apps behind a reverse proxy; nothing in the UI deletes, moves or edits. Order of work: API (this step), browse screens, similar-by-pHash and duplicates. The catalogue stays on filecat's own `Conn` (now over strata_python.db): the same connection every other command uses; the server opens one per request.
