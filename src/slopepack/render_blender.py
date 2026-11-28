"""Run the optional offline Blender renderer and package aligned controls."""

import argparse
import hashlib
import json
import platform
import struct
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter

import numpy as np

from slopepack.render_controls import json_bytes, prepare_render, save_controls
from slopepack.scene_contract import SceneManifest, project_to_local

DRIVER = Path(__file__).with_name("blender_scene.py")
ENGINES = ("eevee", "cycles")
DEVICES = ("default", "cpu", "METAL", "CUDA", "OPTIX", "HIP", "ONEAPI")


def _clean_png(path: Path) -> bytes:
    """Keep colour and pixel chunks while dropping variable exporter metadata."""
    image = path.read_bytes()
    signature = b"\x89PNG\r\n\x1a\n"
    if not image.startswith(signature):
        raise ValueError("Blender returned a non-PNG image")
    position = len(signature)
    result = bytearray(signature)
    while position < len(image):
        length, kind = struct.unpack_from(">I4s", image, position)
        end = position + 12 + length
        if end > len(image):
            raise ValueError("Blender returned a truncated PNG")
        if kind not in (b"tEXt", b"zTXt", b"iTXt", b"tIME", b"eXIf"):
            result.extend(image[position:end])
        if kind == b"IEND":
            return bytes(result)
        position = end
    raise ValueError("Blender PNG has no IEND chunk")


def render_blender(
    scene: Path,
    camera: str,
    output: Path,
    *,
    executable: Path,
    engine: str,
    device: str = "default",
    fiducials: dict[str, list[float]] | None = None,
) -> Path:
    if engine not in ENGINES or device not in DEVICES:
        raise ValueError("unsupported Blender engine or device")
    if output.exists():
        raise FileExistsError(output)
    payload, metadata = prepare_render(scene, camera)
    if fiducials:
        origin = SceneManifest.model_validate_json(scene.read_bytes()).origin
        payload["fiducials"] = {
            name: project_to_local(tuple(p), origin) for name, p in fiducials.items()
        }
    with TemporaryDirectory(prefix=".slopepack-blender-", dir=output.parent) as temporary:
        work = Path(temporary)
        job = work / "input.json"
        rendered = work / "rendered"
        rendered.mkdir()
        job.write_bytes(json_bytes(payload))
        started = perf_counter()
        log = subprocess.run(
            [
                str(executable),
                "--background",
                "--factory-startup",
                "--disable-autoexec",
                "--python-exit-code",
                "1",
                "--python",
                str(DRIVER),
                "--",
                str(job.resolve()),
                str(rendered.resolve()),
                engine,
                device,
            ],
            capture_output=True,
            text=True,
            timeout=240,
        )
        if log.returncode:
            excerpt = "\n".join((log.stdout + log.stderr).splitlines()[-14:])
            raise RuntimeError(f"Blender {engine}/{device} failed ({log.returncode})\n{excerpt}")
        run = json.loads((rendered / "blender-run.json").read_bytes())
        if run["geometry_error_m"] > 0.01:
            raise ValueError("Blender triangle positions exceeded 1 cm transport tolerance")
        cpu = platform.processor()
        if platform.system() == "Darwin":
            cpu = subprocess.check_output(
                ["sysctl", "-n", "machdep.cpu.brand_string"], text=True
            ).strip()
        host_graphics = []
        if platform.system() == "Darwin":
            profile = subprocess.run(
                ["system_profiler", "SPDisplaysDataType", "-json"],
                capture_output=True,
                text=True,
                check=False,
            )
            if profile.returncode == 0:
                host_graphics = [
                    entry["sppci_model"]
                    for entry in json.loads(profile.stdout).get("SPDisplaysDataType", [])
                    if entry.get("sppci_model")
                ]
        run.update(
            total_seconds=perf_counter() - started,
            architecture=platform.machine(),
            system=platform.system(),
            cpu=cpu,
            host_graphics=host_graphics,
        )
        folder = work / "bundle"
        folder.mkdir()
        metadata["backend"] = {
            "name": "blender",
            "version": run["version"],
            "engine": engine,
            "device": device,
            "settings": run["settings"],
            "adapter_sha256": hashlib.sha256(DRIVER.read_bytes()).hexdigest(),
        }
        save_controls(
            folder,
            metadata,
            _clean_png(rendered / "rgb.png"),
            _clean_png(rendered / "clay.png"),
            np.fromfile(rendered / "ids.raw", dtype="<u4"),
            np.fromfile(rendered / "depth.raw", dtype="<f4"),
        )
        (folder / "run.json").write_bytes(json_bytes(run))
        if output.exists():
            raise FileExistsError(output)
        folder.rename(output)
    return output / "render.json"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("scene", type=Path)
    parser.add_argument("--camera", required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--blender", type=Path, required=True)
    parser.add_argument("--engine", choices=ENGINES, required=True)
    parser.add_argument("--device", choices=DEVICES, default="default")
    parser.add_argument("--fiducials", type=Path)
    args = parser.parse_args()
    print(
        render_blender(
            args.scene,
            args.camera,
            args.output,
            engine=args.engine,
            executable=args.blender,
            device=args.device,
            fiducials=json.loads(args.fiducials.read_bytes()) if args.fiducials else None,
        )
    )


if __name__ == "__main__":
    main()
