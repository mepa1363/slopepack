"""Recreate scaled CC0 material maps using cwebp. The prototype serves local files."""

import datetime
import hashlib
import json
import subprocess
import tempfile
import time
from pathlib import Path
from urllib.error import URLError
from urllib.request import Request, urlopen

OUT = Path(__file__).resolve().parent / "assets"
IDENTITY = [1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1]


def get(url):
    request = Request(url, headers={"User-Agent": "SlopePack-RD-v3/1.0 (local material study)"})
    for attempt in range(4):
        try:
            with urlopen(request, timeout=30) as response:
                return response.read()
        except (TimeoutError, URLError):
            if attempt == 3:
                raise
            time.sleep(1 + attempt)


def main():
    catalogue = json.loads(get("https://api.polyhaven.com/assets?t=textures"))
    assets = []
    for name in ("wood_floor_deck", "grass_ground", "gravel_floor", "rectangular_paving"):
        meta = catalogue[name]
        files = json.loads(get("https://api.polyhaven.com/files/" + name))
        for channel in ("Diffuse", "nor_gl", "arm"):
            entry = files[channel]["1k"]["jpg"]
            raw = get(entry["url"])
            if hashlib.md5(raw).hexdigest() != entry["md5"]:
                raise ValueError(f"Upstream integrity mismatch for {name}/{channel}")
            filename = f"{name}-{channel}.webp"
            path = OUT / filename
            with tempfile.TemporaryDirectory() as tmp:
                src = Path(tmp) / "source.jpg"
                src.write_bytes(raw)
                subprocess.run(
                    [
                        "cwebp",
                        "-quiet",
                        "-resize",
                        "512",
                        "512",
                        "-q",
                        "88",
                        "-m",
                        "6",
                        str(src),
                        "-o",
                        str(path),
                    ],
                    check=True,
                )
            date = datetime.datetime.fromtimestamp(meta["date_published"], datetime.UTC).date()
            assets.append(
                {
                    "id": name + "/" + channel,
                    "path": filename,
                    "source": "https://polyhaven.com/a/" + name,
                    "sourceFile": entry["url"],
                    "sourceDate": date.isoformat(),
                    "authors": meta["authors"],
                    "sourceDateMeaning": "publication",
                    "sourceSha256": hashlib.sha256(raw).hexdigest(),
                    "license": "CC0-1.0",
                    "terms": "https://polyhaven.com/license",
                    "confidence": "illustrative material sample; site material unverified",
                    "contentHash": hashlib.sha256(path.read_bytes()).hexdigest(),
                    "dimensionsM": [round(d / 1000, 5) for d in meta["dimensions"]],
                    "transform": IDENTITY,
                }
            )
    (OUT / "sources.json").write_text(json.dumps(assets, indent=2) + "\n")
    canonical = [
        {
            k: r[k]
            for k in (
                "id",
                "source",
                "sourceDate",
                "license",
                "confidence",
                "contentHash",
                "transform",
            )
        }
        for r in assets
    ]
    (OUT / "manifest.json").write_text(json.dumps(canonical, indent=2) + "\n")


if __name__ == "__main__":
    main()
