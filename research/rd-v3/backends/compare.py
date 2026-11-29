"""Run from repo root with uv run --frozen python research/rd-v3/backends/compare.py."""

import argparse
import contextlib
import hashlib
import json
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

from playwright.sync_api import Error as PlaywrightError
from playwright.sync_api import sync_playwright

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "upstream"))
from new_york import CDN, OUT, ROOT, network, prepare, serve  # noqa: E402

EDITOR = ROOT / "research/spatial-canvas/editor"
dest = OUT / "backends"
dest.mkdir(exist_ok=True)
bench = json.loads((HERE.parent / "benchmark.json").read_text())
entry = bench["sites"]["moderate"]
case = {k: entry[k] for k in ("siteHash", "revisionHash")}
case.update(camera=entry["cameras"][2], lighting=bench["lighting"])
scratch = tempfile.TemporaryDirectory(prefix="slopepack-render-comparison-")
lab = Path(scratch.name)


@contextlib.contextmanager
def editor_server():
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    url = f"http://127.0.0.1:{port}"
    with (lab / "editor-server.log").open("w") as log:
        proc = subprocess.Popen(
            [
                str(EDITOR / "node_modules/.bin/vite"),
                "--host",
                "127.0.0.1",
                "--strictPort",
                "--port",
                str(port),
            ],
            cwd=EDITOR,
            stdout=log,
            stderr=log,
        )
        try:
            for _ in range(150):
                try:
                    urllib.request.urlopen(url + "/engine.js", timeout=1).close()
                    break
                except OSError as error:
                    if proc.poll() is not None:
                        raise RuntimeError("Vite failed") from error
                    time.sleep(0.15)
            yield url
        finally:
            proc.terminate()
            proc.wait(timeout=10)


def export_model(browser):
    with editor_server() as url:
        page = browser.new_page()
        page.route(
            "**/export-control",
            lambda route: route.fulfill(
                content_type="text/html", body="<canvas style='width:400px;height:300px'></canvas>"
            ),
        )
        page.goto(url + "/export-control")
        gltf = page.evaluate(
            """async entry=>{
          const {base}=await import('/engine.js');
          const {studio}=await import('/scene.js');
          const art=studio(document.querySelector('canvas'),base('moderate'));
          art.rebuild({objects:entry.revision.objects,strokes:[]});
          return await art.exportGLTF();
        }""",
            entry,
        )
        page.close()
    (lab / "yard.gltf").write_text(json.dumps(gltf, separators=(",", ":")))


def prepare_code():
    city = prepare()
    shutil.copyfile(HERE / "probe.mjs", lab / "probe.mjs")
    shutil.copyfile(HERE.parent / "solar.mjs", lab / "solar.mjs")
    (lab / "case.json").write_text(json.dumps(case))
    # Extract only the upstream lawn closure from the pinned MIT file. Keep its notice.
    src = (city / "js/tsl-materials.js").read_text()

    def section(start, end):
        return src[src.index(start) : src.index(end, src.index(start))]

    shader = (
        section(
            "import * as THREE",
            "import {\n",
        )
        + section("import {\n  Fn,", "} from 'three/tsl';")
        + "} from 'three/tsl';\n"
    )
    shader += section("const hashWrapped", "// Value noise from a table") + section(
        "const bumpNormal", "/**"
    )
    shader += "export " + section("function createParkLawnMaterial", "/**")
    (lab / "lawn.mjs").write_text("/*\n" + (city / "LICENSE").read_text() + "\n*/\n" + shader)
    for version, folder in [
        ("r170", ROOT / "viewer/node_modules/three"),
        ("r187", HERE / "node_modules/three"),
    ]:
        link = lab / version
        if not link.exists():
            link.symlink_to(folder, target_is_directory=True)
    subprocess.run(
        [
            str(HERE / "node_modules/.bin/esbuild"),
            str(HERE / "node_modules/three-gpu-pathtracer/src/webgpu/index.js"),
            "--bundle",
            "--format=esm",
            "--external:three",
            "--external:three/*",
            f"--outfile={lab / 'tracer.mjs'}",
        ],
        check=True,
    )
    for mode in [
        "webgl-r170",
        "webgpu",
        "webgpu-lawn",
        "fallback-lawn",
        "pathtrace",
        "webgpu-r187",
    ]:
        base = (
            "./r170/"
            if mode == "webgl-r170"
            else "./r187/"
            if mode in {"pathtrace", "webgpu-r187"}
            else CDN
        )
        three = base + (
            "build/three.module.js" if mode == "webgl-r170" else "build/three.webgpu.js"
        )
        imports = {
            "three": three,
            "three/webgpu": three,
            "three/tsl": base + "build/three.tsl.js",
            "three/addons/": base + "examples/jsm/",
            "three/src/": base + "src/",
            "three/examples/": base + "examples/",
        }
        (lab / f"{mode}.html").write_text(
            '<style>*{margin:0}canvas{display:block}</style><script type="importmap">'
            + json.dumps({"imports": imports})
            + '</script><script type="module" src="./probe.mjs"></script>'
        )


def main():
    prepare_code()
    parser = argparse.ArgumentParser()
    parser.add_argument("modes", nargs="*")
    parser.add_argument("--appearance", type=Path, help="directory emitted by export_appearance.py")
    args = parser.parse_args()
    modes = args.modes or (
        ["webgpu-r187", "pathtrace"]
        if args.appearance
        else [
            "webgl-r170",
            "webgpu",
            "webgpu-lawn",
            "fallback-lawn",
            "webgpu-r187",
            "pathtrace",
        ]
    )
    with serve(lab) as url, sync_playwright() as pw:
        b = pw.chromium.launch(
            channel="chrome", args=["--use-angle=metal", "--ignore-gpu-blocklist"]
        )
        result_dir = dest
        if args.appearance:
            full = args.appearance / "moderate"
            light = json.loads((full / "site.json").read_text())["light"]
            shutil.copyfile(full / "eye-se.gltf", lab / "yard.gltf")
            shutil.copyfile(full / "sky.png", lab / "sky.png")
            (lab / "case.json").write_text(json.dumps({**case, "appearanceLight": light}))
            result_dir = OUT / "full-appearance"
            result_dir.mkdir(exist_ok=True)
        else:
            export_model(b)
        failures = []
        for mode in modes:
            rows = []
            for trial in range(3):
                size = (640, 360) if mode in {"pathtrace", "webgpu-r187"} else (1920, 1080)
                if args.appearance:
                    size = (960, 540)
                page = b.new_page(viewport={"width": size[0], "height": size[1]})
                errors = []
                page.on("pageerror", lambda err, errors=errors: errors.append(str(err)))
                page.on(
                    "console",
                    lambda msg, errors=errors: (
                        errors.append(msg.text[:600])
                        if msg.type == "error" and len(errors) < 6
                        else None
                    ),
                )
                page.route("**/*", network)
                start = time.monotonic()
                try:
                    page.goto(f"{url}/{mode}.html?mode={mode}", wait_until="load", timeout=90000)
                    page.wait_for_function("window.runTrial !== undefined", timeout=30000)
                    row = page.evaluate("()=>window.runTrial()")
                    if trial == 0:
                        path = result_dir / f"{mode}.png"
                        page.locator("canvas").screenshot(path=path, timeout=20000)
                        row["image"] = {
                            "file": path.name,
                            "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
                        }
                    row["status"] = "measured" if not errors else "errors"
                except PlaywrightError as err:
                    row = dict(status="failed", failure=str(err).splitlines()[0])
                row.update(errors=errors, repeat=trial + 1, wallSeconds=time.monotonic() - start)
                rows.append(row)
                if row["status"] != "measured":
                    failures.append((mode, trial + 1, row["status"]))
                page.close()
                print(mode, trial + 1, row["status"], errors[:1], flush=True)
                receipt = dict(
                    sharedGltfSha256=hashlib.sha256((lab / "yard.gltf").read_bytes()).hexdigest(),
                    browser=b.version,
                    model=subprocess.check_output(["sysctl", "-n", "hw.model"], text=True).strip(),
                    os=subprocess.check_output(["sw_vers", "-productVersion"], text=True).strip(),
                    rows=rows,
                )
                (result_dir / f"{mode}.json").write_text(json.dumps(receipt, indent=2) + "\n")
            # Flush each configuration even if a later experimental backend fails.
        b.close()
        if failures:
            raise SystemExit(f"Unsuccessful trials recorded: {failures}")


if __name__ == "__main__":
    main()
