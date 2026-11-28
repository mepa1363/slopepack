"""Render a local portable scene through the optional Three.js Chromium adapter."""

import argparse
import base64
import hashlib
import json
import platform
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np
from playwright.sync_api import sync_playwright

from slopepack.render_controls import prepare_render, save_controls
from slopepack.scene_contract import SceneManifest, project_to_local

THREE_SCRIPT = Path(__file__).resolve().parents[2] / "viewer" / "dist-spatial" / "spatial.js"
BROWSER_ARGS = ["--use-gl=angle", "--use-angle=swiftshader", "--enable-unsafe-swiftshader"]


def render_three(
    scene: Path, camera: str, output: Path, *, fiducials: dict[str, list[float]] | None = None
) -> Path:
    payload, metadata = prepare_render(scene, camera)
    if fiducials:
        origin = SceneManifest.model_validate_json(scene.read_bytes()).origin
        payload["fiducials"] = {
            name: project_to_local(tuple(point), origin) for name, point in fiducials.items()
        }
    if output.exists():
        raise FileExistsError(output)
    if not THREE_SCRIPT.is_file():
        raise FileNotFoundError("Build the optional renderer with npm run build:spatial in viewer/")
    script = THREE_SCRIPT.read_bytes()
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(args=BROWSER_ARGS)
        try:
            page = browser.new_page(offline=True)
            page.route("**/*", lambda route: route.abort())
            errors: list[str] = []
            page.on(
                "console",
                lambda event: errors.append(event.text) if event.type == "error" else None,
            )
            page.add_script_tag(content=script.decode())
            result = page.evaluate("payload => window.slopepackRender(payload)", payload)
            if errors:
                raise RuntimeError("Three.js: " + " / ".join(errors))
            version = browser.version
        finally:
            browser.close()
    metadata["backend"] = {
        "name": "three",
        "three": result["three"],
        "chromium": version,
        "adapter_sha256": hashlib.sha256(script).hexdigest(),
        "settings": {
            "browser_args": BROWSER_ARGS,
            "device_pixel_ratio": 1,
            "antialias": False,
            "tone_mapping": "ACESFilmic",
            "shadow_map": "Basic",
            "shadow_bias": -0.001,
        },
    }
    with TemporaryDirectory(prefix=".slopepack-three-", dir=output.parent) as temporary:
        folder = Path(temporary) / "bundle"
        folder.mkdir()
        save_controls(
            folder,
            metadata,
            base64.b64decode(result["rgb"]),
            base64.b64decode(result["clay"]),
            np.frombuffer(base64.b64decode(result["ids"]), dtype="<u4"),
            np.frombuffer(base64.b64decode(result["depth"]), dtype="<f4"),
        )
        (folder / "run.json").write_text(
            json.dumps(
                {
                    "render_ms": result["render_ms"],
                    "renderer": result["renderer"],
                    "architecture": platform.machine(),
                    "system": platform.system(),
                    "gpu_mode": "swiftshader",
                    "geometry_error_m": result["geometry_error_m"],
                    "fiducials": result["fiducials"],
                },
                sort_keys=True,
            )
            + "\n"
        )
        if output.exists():
            raise FileExistsError(output)
        folder.rename(output)
    return output / "render.json"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("scene", type=Path)
    parser.add_argument("--camera", required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--fiducials", type=Path)
    args = parser.parse_args()
    print(
        render_three(
            args.scene,
            args.camera,
            args.output,
            fiducials=json.loads(args.fiducials.read_bytes()) if args.fiducials else None,
        )
    )


if __name__ == "__main__":
    main()
