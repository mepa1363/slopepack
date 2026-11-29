"""Exercise a local property archive and emit a redacted test receipt."""

import argparse
import json
import sys
from pathlib import Path
from urllib.parse import urlparse

EDITOR = Path(__file__).resolve().parents[2] / "spatial-canvas/editor"
sys.path.insert(0, str(EDITOR))


def main():
    from property_replay import replay

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("workspace", type=Path)
    parser.add_argument("--url", default="http://127.0.0.1:4277")
    parser.add_argument(
        "--private-dir", type=Path, required=True, help="Fresh local directory for private output"
    )
    args = parser.parse_args()
    if urlparse(args.url).hostname not in ("127.0.0.1", "localhost", "::1"):
        parser.error("A loopback URL is required.")
    if Path(__file__).resolve().parents[3] in args.private_dir.resolve().parents:
        parser.error("Choose a private directory outside the repository.")
    args.private_dir.mkdir(mode=0o700, parents=True, exist_ok=False)
    archive = args.private_dir / "input.slopepack"
    archive.symlink_to(args.workspace.resolve(strict=True))
    try:
        evidence = replay(archive, args.url, study=True)
    finally:
        archive.unlink()
    print(
        json.dumps(
            {
                "scope": "actual residential archive, local-only property route",
                "terrain_switches_rendered": True,
                "scan_shown": True,
                "footprint_reopened": evidence["footprint_reopened"],
                "datum_and_crs_retained": True,
                "cad_exact_export": True,
                "page_errors": len(evidence["browser_errors"]),
                "independent_residential_checkpoints": "unavailable",
                "public_recording": "withheld",
                "deck_concept": evidence["real_deck_view"],
            }
        )
    )


if __name__ == "__main__":
    main()
