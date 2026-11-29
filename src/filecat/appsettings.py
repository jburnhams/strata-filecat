"""Settings of the web app: one JSON file `~/.filecat/settings.json` (the folder moves with FILECAT_HOME), each also an
environment variable FILECAT_<KEY>. The catalogue itself is not a setting here: it is found as everywhere else in filecat
(FILECAT_DB, then ~/.config/filecat/database, then the SQLite default; see db.py).

  sensitive_threshold  pictures scored at or above this (0-1) are blurred until a person reveals them (default 0.5).
  thumb_cache          folder for generated thumbnails (default: the platform's cache folder, under filecat/thumbs).
  sensitive_model      the model key whose scores are shown and filtered on (default: the scoring command's default).
"""

import os

from strata_python.settings import Setting, Settings, absolute_path, non_empty, number_between

from .sensitive import DEFAULT_MODEL


def _default_cache() -> str:
    base = os.environ.get("XDG_CACHE_HOME") or os.path.join(os.path.expanduser("~"), ".cache")
    return os.path.join(base, "filecat", "thumbs")


SETTINGS = Settings(
    "filecat",
    [
        Setting("sensitive_threshold", default="0.5", normalise=number_between(0.0, 1.0)),
        Setting("thumb_cache", default=_default_cache, normalise=absolute_path),
        Setting("sensitive_model", default=DEFAULT_MODEL, normalise=non_empty),
    ],
    numbers=True,  # the threshold travels as a JSON number with its range, so the web app's slider has its limits
)
