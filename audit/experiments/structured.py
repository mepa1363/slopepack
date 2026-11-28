"""Apply an audit-authored model response as bounded operations to a COPY of option B."""

import json
import os
import shutil
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

from PIL import Image, ImageDraw
from shapely.geometry import box
from slopepack.render_three import render_three
from slopepack.steps.scene import compile_scene

from slopepack.project import LotPaths
from slopepack.steps.check import check
from slopepack.steps.clip import clip


def run(base, out):
    out.mkdir()
    spec = json.loads(Path(__file__).with_name("proposals.json").read_text())
    corpus = json.loads((base / "tests/fixtures/spatial/corpus/corpus-v1.json").read_text())
    board = Image.new("RGB", (960, 4 * 280), "white")
    draw = ImageDraw.Draw(board)
    results = []
    with TemporaryDirectory() as tmp:
        for i, (key, ops) in enumerate(spec["sites"].items()):
            site = next(s for s in corpus["sites"] if s["id"] == key)
            source = base / "generated-corpus" / key
            lot = LotPaths(Path(tmp) / key)
            shutil.copytree(source, lot.root)
            original = json.loads((source / "scene-b/scene.json").read_text())
            keep = [
                box(*site["roof"]),
                *(box(*s["plan_bounds"]) for s in site["masks"]["protected"]),
                *(box(*s["bounds"]) for s in site["terraces"] if s["option"] == "B"),
            ]
            for op, expected in zip(ops, [(4, 3), (2, 3)], strict=True):
                x, y, u, v = op["bounds"]
                poly = box(x, y, u, v)
                assert op["op"] == "add_terrace" and (u - x, v - y) == expected
                assert box(*site["parcel"]).covers(poly) and not any(
                    poly.intersects(o) for o in keep
                )
                keep.append(poly)
            # Preserve existing feature order and IDs in our frozen fixture writer.
            # It defaults to patio, so use explicit materials at the GeoPackage boundary.
            from shapely.affinity import translate
            from tests.synthetic import feature, write_options

            from slopepack.options import load_options

            opts = load_options(lot.root / "options.gpkg")
            e, n, h = site["origin"]
            ts = [
                feature(t.geometry, option=t.option, level_m=t.level_m, surface=t.surface)
                for t in opts.terraces
            ]
            ts += [
                feature(
                    translate(box(*op["bounds"]), e, n),
                    option="B",
                    level_m=h + op["grade_delta_m"],
                    surface=op["surface"],
                )
                for op in ops
            ]
            (lot.root / "options.gpkg").unlink()
            write_options(
                lot.root / "options.gpkg",
                terraces=ts,
                walls=[feature(w.geometry, option=w.option, type=w.type) for w in opts.walls],
                keep=[feature(k.geometry, kind=k.kind) for k in opts.keep],
            )
            os.utime(lot.root / "options.gpkg", (1795867200, 1795867200))
            clip(lot)
            check(lot)
            manifest = compile_scene(
                lot, lot.root / "proposal", option="B", cameras=lot.root / "cameras.json"
            )
            after = json.loads(manifest.read_text())
            if i == 0:
                import zipfile

                with zipfile.ZipFile(
                    out / "synthetic-proposal.zip", "w", zipfile.ZIP_DEFLATED
                ) as archive:
                    for label, folder in [
                        ("original", source / "scene-b"),
                        ("proposed", manifest.parent),
                    ]:
                        for artifact in sorted(folder.rglob("*")):
                            if artifact.is_file():
                                archive.write(
                                    artifact, label + "/" + artifact.relative_to(folder).as_posix()
                                )
            old = {o["id"]: o["geometry"]["sha256"] for o in original["objects"]}
            new = {o["id"]: o["geometry"]["sha256"] for o in after["objects"]}
            results.append(
                {
                    "site": key,
                    "old_source_meshes_unchanged": all(new.get(k) == v for k, v in old.items()),
                    "original_object_count": len(old),
                    "added": sorted(new.keys() - old.keys()),
                    "accepted_ground_unchanged": original["accepted_surface_sha256"]
                    == after["accepted_surface_sha256"],
                    "unknowns": [
                        "door/access location",
                        "permeability",
                        "drainage approval",
                        "human design preference",
                    ],
                    "conflicts": next(
                        o["conflicts"]
                        for o in json.loads((lot.work / "checks.json").read_text())["options"]
                        if o["option"] == "B"
                    ),
                }
            )
            for j, name in enumerate(["overview", "eye-level", "oblique"]):
                for rev, path in enumerate([source / "scene-b/scene.json", manifest]):
                    dest = lot.root / f"rgb-{j}-{rev}"
                    render_three(path, f"camera:{name}", dest)
                    y = 280 * (2 * i + rev)
                    board.paste(Image.open(dest / "rgb.png").resize((315, 252)), (320 * j, y))
                    draw.text(
                        (320 * j + 5, y + 256),
                        key + " " + name + (" + patio and bed" if rev else " original B"),
                        fill="black",
                    )
    (out / "result.json").write_text(json.dumps(results, indent=2) + "\n")
    board.save(out / "proposal-views.jpg", quality=92)


if __name__ == "__main__":
    run(*(Path(p) for p in sys.argv[1:]))
