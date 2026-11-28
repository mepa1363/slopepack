"""Verify local audit artifact integrity, result denominators and report links (no network)."""

import hashlib
import json
import re
import sys
import zipfile
from collections import Counter
from pathlib import Path


def verify(root):
    def data(path):
        return json.loads((root / path).read_bytes())

    score = data("benchmark-results.json")
    ev = root / "evidence"
    for line in (ev / "SHA256SUMS").read_text().splitlines():
        digest, name = line.split("  ", 1)
        assert hashlib.sha256((root / name).read_bytes()).hexdigest() == digest, name
    for report in root.rglob("*.md"):
        for dest in re.findall(r"\]\(([^)\s]+)\)", report.read_text()):
            if "://" not in dest and not dest.startswith("#"):
                assert (report.parent / dest.split("#", 1)[0]).is_file(), (report.name, dest)
    assert len(list(root.glob("[0-9][0-9]-*.md"))) == 16
    geo = data("evidence/geometry/metrics.json")
    expected = Counter(brief["status"] for site in geo for brief in site["briefs"].values())
    assert dict(expected) == score["geometry"]["brief_outcomes"]
    trials = data("evidence/provider/trials.json")["rows"]
    reqs = data("evidence/provider/request-bindings.json")["attempts"]
    # A request fingerprint describes inputs. Provider identity completes the trial identity.
    identity = {(r["request_sha256"], r["model"]): r for r in reqs}
    assert len(identity) == len(trials) == 72
    for trial in trials:
        req = identity[trial["request_sha256"], trial["model"]]
        assert req["returned_image_sha256"] == trial["image_sha256"]
    assert sum(t["returned"] for t in trials) == 69
    assert sum(t["split"] == "held-out" for t in trials) == 36
    annotation = data("evidence/controls/wall-annotation.json")
    wall, extra = annotation["reference_wall_px"], annotation["extra_wall_lower_bound_px"]
    assert abs(wall / (wall + extra) - annotation["wall_IoU_upper_bound"]) < 1e-10
    assert all(
        row["metrics"]["probe_match"]
        for case in data("evidence/rendering/scorecard.json")["cases"]
        for row in case["rows"]
    )
    with zipfile.ZipFile(ev / "proposals/synthetic-proposal.zip") as bundle:
        assert bundle.testzip() is None
        for state in ("original", "proposed"):
            scene = json.loads(bundle.read(state + "/scene.json"))
            for ref in [scene["glb"]] + [o["geometry"] for o in scene["objects"]]:
                assert (
                    hashlib.sha256(bundle.read(state + "/" + ref["path"])).hexdigest()
                    == ref["sha256"]
                )
    print(
        "Verified 16 reports, local links, artifact hashes, compiled geometry, "
        "trial identities and benchmark denominators."
    )


if __name__ == "__main__":
    verify(Path(sys.argv[1]))
