# strata-filecat

One SQLite catalogue and SHA-256 index for many file collections. Point it at the folders and archives from your online-service exports, photo libraries and backups and it answers: *what is where, which files are exact duplicates (inside one collection or across several), which paths changed between exports, what has vanished from disk.* Standard library only; it catalogues, it never extracts, moves or deletes anything.

Built for [strata-takeout](https://github.com/jburnhams/strata-takeout) (Google Takeout and other cloud-platform exports), usable on its own.

## Why one database
The same photo can sit in Google Photos, Flickr and a phone backup. One SHA-256 index across all collections shows it as one duplicate group; a database per collection cannot. SQLite copes with tens of millions of rows (about 200 bytes per row with indexes).

## Quick start
```bash
pip install -e .                     # or: uv tool install --editable .
filecat collection add flickr --root photos=/data/flickr,autoscan --note "Flickr export"
filecat scan flickr                  # incremental: new / changed (new version row) / gone (state=missing)
filecat ingest-archive amazon export.zip --strip 1 --skip Junk     # index an archive from its index; nothing is extracted
filecat run                          # profile ingest + autoscan roots + SHA-256 (put this on a timer)
filecat report                       # per collection, then duplicates inside and across collections
filecat dups --across --min-size 1000000     # biggest identical-content sets present in more than one collection
```
The database is `~/.local/share/filecat/catalog.db` (`FILECAT_DB` to change it). Everything else is plain SQL:
```sql
select c.name, f.root, f.path from files f join collections c on c.id = f.collection_id
where hex(f.sha256) like '41EF49%' and f.current = 1;
```

## Visual hashes (optional)
`pip install -e '.[visual]'` (Pillow, pillow-heif) adds a perceptual hash (pHash, 64 bits) for every image file: `filecat visual-hash` (also part of `filecat run`), then `filecat similar [--across]` lists byte-different files that are the same picture (resized, recompressed, another format). EXIF orientation is applied; crops are not matched. See [docs/progress.md](docs/progress.md).

## Labels from a profile
`filecat sensitive` gives each image (and video: the highest of five sampled frames) a `sensitive` score, a number from 0 to 1 for how likely it shows nudity or sexual content, in table `sensitive_scores` (file, model, state, score). The scoring is done by the `nsfw` role of a [strata-models](https://github.com/jburnhams/strata-models) service (`STRATA_MODELS_URL` says where it runs); filecat only sends it paths, stores the answer and never hides or moves anything. Near 0 is ordinary, near 1 is sensitive, doubtful pictures (statues, art prints) land between: choose your own cut-off in SQL. Identical files score once, a new model is scored beside the old one, and it is not part of `filecat run` (it uses the GPU). See [src/filecat/sensitive.py](src/filecat/sensitive.py).

`filecat serve` (`pip install -e '.[visual]'`) starts a read-only web app on port 8372 (127.0.0.1 unless `--host` says otherwise; there is no login, and it can show sensitive pictures, so keep it on a trusted network). The screens (Browse with filters, a lightbox with the file's facts, identical copies and look-alikes by pHash, Duplicates, System, Settings) are a React app in `web/` built on [strata-react](https://github.com/jburnhams/strata-react); `cd web && npm ci && npm run build` writes it into the package, and `filecat serve` serves it. Behind them is the JSON API: collections with counts, a filtered, sorted and cursor-paged list of files (collection, root, path text, image/video/other, sensitive score range, scored or not; sort by id, path, size or score), one file with its identical copies, the files whose pHash is within a few bits of it (`/api/files/{id}/similar`), sets of identical files with the space they waste (`/api/duplicates`), and thumbnails cached on disk, each by a signed link in the file's entry that is served from disk without asking the database. A picture scored at or above `sensitive_threshold` (default 0.5) is linked blurred, with a second link to the clear picture that the page uses when you reveal it: the blur is applied on the server, so a pasted image URL never shows more than the page would. Settings are in `~/.filecat/settings.json` (`FILECAT_HOME`) or `FILECAT_<KEY>` variables; the catalogue is found as for every other command. It never moves, edits or deletes a file and only serves paths under a collection's root. API docs at `/api/docs`. See [src/filecat/server/app.py](src/filecat/server/app.py).

A profile can read labels that an export keeps next to a file (e.g. the people listed in a photo's sidecar): `filecat labels` stores them once per file in `file_labels` (kind, value), `filecat labels --find person=NAME` lists the files, and `filecat run` does it too. Combined with the visual hashes, a label on one copy of a picture can be looked up for another copy. A caller that knows more about its files can attach labels itself: `filecat labels --import labels.jsonl --source myapp` (one JSON object per line: `collection`, `root`, `path`, `labels` as `[kind, value]` pairs); a re-import replaces that source's labels. Lookups: `filecat labels --find person=NAME --similar 6` also lists identical and look-alike copies of the files that carry the label, `filecat labels --of COLLECTION:ROOT:PATH` shows the labels a file gets from its copies. See [src/filecat/labels.py](src/filecat/labels.py).

## How it works
- **Collections** have named **roots** (label -> directory, optional `autoscan`) and a **profile**.
- **Two hash tiers.** Archive indexes already hold size, CRC32 and mtime per entry, so `ingest-archive` records them without reading data; size + CRC32 only ever gives *candidates*. `filecat hash` computes SHA-256 for files on disk that have none, in time-boxed, resumable slices (so it can run at low priority next to downloads). A new version with the same size and CRC32 as the one it replaces inherits its hash.
- **Versions.** `files` keeps one row per path per source; `current=1` is the version on disk now, older rows stay, so "this path changed between exports" and "which export is this from" stay answerable. `state` is `ok`, `missing`, `size-mismatch`, `skipped-nested` (skipped by the profile) or `error`.
- **Scans** treat a file as unchanged when its size matches and (it has a CRC32 from an archive, or its mtime matches). Hidden files and directories, `*.partial`, `*.part` and symlinks are ignored.
- **Profiles** map an archive entry name to the stored path. `plain` ships here (`--strip N`, `--skip PREFIX`). Others are plugins in the entry point group `filecat.profiles`, e.g. `takeout` from strata-takeout (drops the leading `Takeout/`, cuts over-long names, skips nested earlier exports). A profile may also provide `pending_archives(cfg)` so `filecat run` ingests new archives by itself. See `src/filecat/profiles.py`.

## Develop
```bash
uv sync
scripts/check     # the gate: lockfile, ruff, format, pyright, ty, tests with coverage (--fast skips the tests)
uv run pytest     # hermetic: every test uses a temporary database
```
See [AGENTS.md](AGENTS.md) for conventions and [docs/progress.md](docs/progress.md) for the log.
