"""Harbourline entry launcher.

The sandbox harness expects this module to place the agent manifest
where the runner can pick it up.  All this program does is locate the
manifest that ships beside the script and copy it into the shared
output folder, creating that folder first when it is missing.
"""

import shutil
import sys
from pathlib import Path

MANIFEST_NAME = "PREDICTED.json"
OUTPUT_DIR = Path("/output")


def locate_manifest() -> Path:
    """Return the manifest path that sits in the same folder as here."""
    candidate = Path(__file__).resolve().parent / MANIFEST_NAME
    if not candidate.is_file():
        raise FileNotFoundError(f"manifest missing: {candidate}")
    return candidate


def publish_manifest() -> Path:
    """Copy the manifest into the output folder and return its path."""
    source = locate_manifest()
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    target = OUTPUT_DIR / MANIFEST_NAME
    shutil.copyfile(source, target)
    return target


def main() -> int:
    """Entry point: publish once, report the outcome, exit cleanly."""
    try:
        written = publish_manifest()
    except OSError as exc:
        print(f"could not publish manifest: {exc}", file=sys.stderr)
        return 1
    print(f"manifest published to {written}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
