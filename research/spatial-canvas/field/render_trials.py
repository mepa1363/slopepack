"""Render four registered views on each analytic site and test image controls offline."""

import argparse
import base64
import hashlib
import json
from pathlib import Path
from time import perf_counter

import numpy as np
from PIL import Image, ImageDraw
from playwright.sync_api import sync_playwright
from shapely.geometry import LineString

from slopepack.render_controls import json_bytes, save_controls
from slopepack.render_three import BROWSER_ARGS, THREE_SCRIPT
from slopepack.scene_contract import Camera, Geometry
from slopepack.scene_glb import write_glb

RD = Path(__file__).resolve().parents[1]
FIXTURE = json.loads((RD / "fixtures.json").read_bytes())
WIDTH, HEIGHT = 384, 256


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def face(xy, height):
    return [[x, y, height(x, y)] for x, y in xy]


def solid(footprint, bottom, top):
    n = len(footprint)
    vertices = face(footprint, bottom) + face(footprint, top)
    indices = []
    for i in range(1, n - 1):
        indices.extend([0, i + 1, i, n, n + i, n + i + 1])
    for i in range(n):
        j = (i + 1) % n
        indices.extend([i, j, n + i, j, n + j, n + i])
    return vertices, indices


def scene(slope):
    def ground(x, y):
        return slope * x

    rectangle = [[-12, -10], [12, -10], [12, 10], [-12, 10]]
    house = FIXTURE["house"]
    deck = FIXTURE["deck"]
    path = FIXTURE["path"]
    outline = LineString(path["centreline"]).buffer(
        path["width_m"] / 2, cap_style="flat", join_style="mitre"
    )
    # Earcut-equivalent triangulation of a concave buffered bend cannot use a fan.
    import shapely

    triangles = shapely.constrained_delaunay_triangles(outline)
    route = []
    for tri in triangles.geoms:
        route.extend(face(list(tri.exterior.coords)[:3], lambda x, y: ground(x, y) + 0.015))

    meshes = [
        ("terrain:base", "terrain", "existing", (face(rectangle, ground), [0, 1, 2, 0, 2, 3])),
        (
            "house:base",
            "building",
            "existing",
            solid(house["footprint"], ground, lambda x, y: house["roof_local_m"]),
        ),
        (
            "deck:proposal",
            "deck",
            "proposed",
            solid(
                deck["footprint"],
                lambda x, y: deck["top_local_m"] - 0.12,
                lambda x, y: deck["top_local_m"],
            ),
        ),
        ("path:proposal", "route", "proposed", (route, list(range(len(route))))),
    ]
    return [
        dict(
            id=identity,
            kind=kind,
            role=role,
            code=i,
            protected=role == "existing",
            semantic_code=i,
            primitive="triangles",
            vertices=v,
            indices=idx,
        )
        for i, (identity, kind, role, (v, idx)) in enumerate(meshes, 1)
    ]


def surface_normals(camera, depth, ids):
    right, up, forward = camera.basis()
    u, v = np.meshgrid(np.arange(WIDTH) + 0.5, np.arange(HEIGHT) + 0.5)
    scale = np.tan(np.deg2rad(camera.projection.vertical_fov_deg / 2)) * 2 / HEIGHT
    rays = (
        forward
        + (u - WIDTH / 2)[..., None] * scale * right
        + (HEIGHT / 2 - v)[..., None] * scale * up
    )
    points = rays * depth[..., None]
    # Central difference only across a continuous visible surface. Near depth jumps are withheld.
    center = ids[1:-1, 1:-1]
    neighbors = [ids[:-2, 1:-1], ids[2:, 1:-1], ids[1:-1, :-2], ids[1:-1, 2:]]
    valid = np.logical_and.reduce([a == center for a in neighbors]) & (center != 0)
    a = points[1:-1, 2:] - points[1:-1, :-2]
    b = points[:-2, 1:-1] - points[2:, 1:-1]
    cross = np.cross(a, b)
    length = np.linalg.norm(cross, axis=2)
    z = depth[1:-1, 1:-1]
    for other in [depth[:-2, 1:-1], depth[2:, 1:-1], depth[1:-1, :-2], depth[1:-1, 2:]]:
        valid &= abs(other - z) < 0.3
    valid &= np.isfinite(length) & (length > 0)
    normals = np.full((HEIGHT, WIDTH, 3), np.nan, dtype="<f4")
    normals[1:-1, 1:-1][valid] = cross[valid] / length[valid, None]
    return normals


def trial(output):
    output.mkdir(parents=True, exist_ok=False)
    evidence = RD / "evidence"
    contact = Image.new("RGB", (WIDTH * 4, (HEIGHT + 21) * 3), "white")
    rows = []
    with sync_playwright() as pw, pw.chromium.launch(args=BROWSER_ARGS) as browser:
        page = browser.new_page(offline=True)
        page.route("**/*", lambda route: route.abort())
        page.add_script_tag(content=THREE_SCRIPT.read_text())
        for r, (name, slope) in enumerate(FIXTURE["slope_dz_de"].items()):
            folder = output / name
            folder.mkdir()
            objects = scene(slope)
            origin = FIXTURE["frame"]
            baseline_hash = digest(json_bytes([o for o in objects if o["role"] == "existing"]))
            rev = digest(json_bytes(objects))
            geometry = [
                (
                    o["id"],
                    Geometry.model_validate(
                        {k: o[k] for k in ("vertices", "indices", "primitive")}
                    ),
                )
                for o in objects
            ]
            (folder / "site.glb").write_bytes(write_glb(geometry))
            (folder / "site.json").write_bytes(
                json_bytes(
                    dict(
                        version=1,
                        frame=origin,
                        objects=objects,
                        baseline=baseline_hash,
                        revision=rev,
                    )
                )
            )
            for c, (view, pose) in enumerate(FIXTURE["cameras"].items()):
                dest = folder / view
                dest.mkdir()
                camera = Camera(
                    id="camera:" + view,
                    **pose,
                    near_m=0.1,
                    far_m=120,
                    width_px=WIDTH,
                    height_px=HEIGHT,
                    projection=dict(
                        type="perspective", vertical_fov_deg=FIXTURE["vertical_fov_deg"]
                    ),
                )
                payload = dict(camera=camera.model_dump(), objects=objects)
                (dest / "input.json").write_bytes(json_bytes(payload))
                start = perf_counter()
                result = page.evaluate("p => window.slopepackRender(p)", payload)
                view_ms = 1000 * (perf_counter() - start)
                ids = np.frombuffer(base64.b64decode(result["ids"]), dtype="<u4").reshape(
                    HEIGHT, WIDTH
                )
                depth = np.frombuffer(base64.b64decode(result["depth"]), dtype="<f4").reshape(
                    HEIGHT, WIDTH
                )
                table = [
                    {k: o[k] for k in ("code", "id", "kind", "semantic_code", "role", "protected")}
                    for o in objects
                ]
                meta = dict(
                    width_px=WIDTH,
                    height_px=HEIGHT,
                    objects=table,
                    revision_sha256=rev,
                    baseline_sha256=baseline_hash,
                    camera=camera.model_dump(),
                    frame=origin,
                    rights=FIXTURE["rights"],
                    crop=None,
                )
                manifest = save_controls(
                    dest,
                    meta,
                    base64.b64decode(result["rgb"]),
                    base64.b64decode(result["clay"]),
                    ids,
                    depth,
                )
                controls = json.loads(manifest.read_bytes())
                normals = surface_normals(camera, depth, ids)
                (dest / "normals.f32").write_bytes(normals.tobytes())
                editable = np.isin(ids, [3, 4])
                Image.fromarray((editable * 255).astype("uint8")).save(dest / "edit-mask.png")
                for key, file, encoding in [
                    (
                        "normals",
                        "normals.f32",
                        "little-endian float32 ENU facing camera, NaN invalid",
                    ),
                    ("edit_mask", "edit-mask.png", "PNG white editable, black protected"),
                ]:
                    controls["passes"][key] = dict(
                        file=file, encoding=encoding, sha256=digest((dest / file).read_bytes())
                    )
                manifest.write_bytes(json_bytes(controls))
                image = Image.open(dest / "rgb.png").convert("RGB")
                rgb = np.asarray(image)
                seeds = []
                for seed in [11, 23, 37]:
                    # A visible local mock exercises the edit mask and seed identity.
                    rng = np.random.default_rng(seed)
                    mocked = rgb.copy()
                    mocked[editable] = np.clip(
                        rgb[editable].astype(int) + rng.integers(-12, 13, (editable.sum(), 1)),
                        0,
                        255,
                    )
                    Image.fromarray(mocked).save(dest / f"mock-{seed}.png")
                    seeds.append(
                        dict(
                            seed=seed,
                            locked_changed=int(
                                np.any(mocked[~editable] != rgb[~editable], axis=-1).sum()
                            ),
                        )
                    )
                contact.paste(image, (c * WIDTH, r * (HEIGHT + 21)))
                ImageDraw.Draw(contact).text(
                    (c * WIDTH + 6, r * (HEIGHT + 21) + HEIGHT + 2),
                    f"{name} / {view}",
                    fill="black",
                )
                rows.append(
                    dict(
                        site=name,
                        camera=view,
                        camera_sha256=digest(json_bytes(camera.model_dump())),
                        revision_sha256=rev,
                        render_wall_ms=view_ms,
                        mesh_error_m=result["geometry_error_m"],
                        pixels_per_object={o["id"]: int((ids == o["code"]).sum()) for o in objects},
                        normal_valid=int(np.isfinite(normals[:, :, 0]).sum()),
                        mocks=seeds,
                    )
                )
    contact.save(evidence / "conditioning.jpg", quality=87)
    (evidence / "conditioning.json").write_bytes(
        json.dumps(
            dict(
                fixture_sha256=digest((RD / "fixtures.json").read_bytes()),
                rows=rows,
                conditions=[
                    "geometry prompt stand-in / deterministic",
                    "localized mask / seeded pixel mock",
                ],
                pending=["photo+prompt", "provider depth/edges", "real image + human review"],
                external_calls=0,
            ),
            indent=2,
        ).encode()
        + b"\n"
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("output", type=Path)
    trial(parser.parse_args().output)
