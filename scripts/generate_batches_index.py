"""
Regenerates batches/index.json -- the list of batch summary filenames the
static dashboard (dashboard/index.html) fetches, since a static site can't
list a directory itself.

Only matches the regular batch_<YYYY-MM-DD>.json pipeline output, excluding
one-off files like batch_holdout_<date>.json.

Called automatically at the end of scripts/03_detect_gaps_and_score.py, and
safe to run standalone any time.
"""

import json
import re
from pathlib import Path

BATCHES_DIR = Path(__file__).parent.parent / "batches"
BATCH_FILENAME_RE = re.compile(r"^batch_\d{4}-\d{2}-\d{2}\.json$")


def main():
    filenames = sorted(
        (p.name for p in BATCHES_DIR.glob("*.json") if BATCH_FILENAME_RE.match(p.name)),
        reverse=True,  # most recent first
    )
    index_path = BATCHES_DIR / "index.json"
    with open(index_path, "w") as f:
        json.dump({"batches": filenames}, f, indent=2)
    print(f"Indexed {len(filenames)} batch file(s) -> {index_path}")


if __name__ == "__main__":
    main()
