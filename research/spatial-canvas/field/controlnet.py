"""Paired local img2img trials, varying explicit edge conditioning with a fixed input and seed."""

import argparse
import hashlib
import json
import os
from pathlib import Path
from time import perf_counter

os.environ["HF_HUB_DISABLE_TELEMETRY"] = "1"
import numpy as np
import torch
from diffusers import ControlNetModel, StableDiffusionControlNetImg2ImgPipeline
from huggingface_hub import snapshot_download
from PIL import Image

BASE = "stable-diffusion-v1-5/stable-diffusion-v1-5"
BASE_SHA = "451f4fe16113bff5a5d2269ed5ad43b0592e9a14"
CONTROL = "lllyasviel/control_v11p_sd15_canny"
CONTROL_SHA = "115a470d547982438f70198e353a921996e2e819"
PROMPT = (
    "Backyard in Calgary with a single house, a rectangular timber deck and a single garden path, "
    "natural grass, afternoon architectural photograph."
)


def download(model, rev, patterns):
    return snapshot_download(model, revision=rev, allow_patterns=patterns, max_workers=2)


def run(
    folder, sites, cameras, seeds, precision, requested_device, evidence, max_width, prompt, scales
):
    rd = Path(__file__).resolve().parents[1]
    evidence.mkdir(parents=True, exist_ok=False)
    base = download(
        BASE, BASE_SHA, ["model_index.json", "*/*.json", "tokenizer/*txt", "*/*.fp16.safetensors"]
    )
    weights = download(
        CONTROL, CONTROL_SHA, ["config.json", "diffusion_pytorch_model.fp16.safetensors"]
    )
    device = requested_device or ("mps" if torch.backends.mps.is_available() else "cpu")
    if device == "cpu":
        torch.set_num_threads(4)
    dtype = torch.float16 if precision == "fp16" and device == "mps" else torch.float32
    net = ControlNetModel.from_pretrained(
        weights, torch_dtype=dtype, variant="fp16", local_files_only=True
    )
    pipe = StableDiffusionControlNetImg2ImgPipeline.from_pretrained(
        base, controlnet=net, torch_dtype=dtype, variant="fp16", local_files_only=True
    ).to(device)
    pipe.enable_attention_slicing()
    ledger = evidence / "results.json"
    rows = []
    for site in sites:
        for camera in cameras:
            encoding = "binary semantic/depth edges"
            if site.startswith("registered-"):
                encoding = "proposal silhouette"
                if camera != "oblique":
                    continue
                layer = site.removeprefix("registered-")
                case = rd / "hybrid/evidence"
                native = Image.open(case / f"conditioning-{layer}.png").convert("RGB")
                dims = (384, max(8, round(native.height / native.width * 384 / 8) * 8))
                ref = native.resize(dims, Image.Resampling.LANCZOS)
                mask = (
                    Image.open(case / "conditioning-mask.png")
                    .convert("L")
                    .resize(dims, Image.Resampling.NEAREST)
                )
                locked = np.asarray(mask) < 128
                from scipy.ndimage import binary_erosion

                edges = ((~locked) ^ binary_erosion(~locked)).astype("uint8") * 255
                control = Image.fromarray(edges).convert("RGB")
            else:
                path = folder / site / camera
                if (path / "conditioning.json").is_file():
                    encoding = json.loads((path / "conditioning.json").read_bytes())[
                        "control_encoding"
                    ]
                ref = Image.open(path / "rgb.png").convert("RGB")
                shape = (ref.height, ref.width)
                edges = np.fromfile(path / "edges.u8", dtype=np.uint8).reshape(shape) * 255
                control = Image.fromarray(edges).convert("RGB")
                locked = np.asarray(Image.open(path / "edit-mask.png")) == 0
            if ref.width > max_width:
                dims = (max_width, max(8, round(ref.height / ref.width * max_width / 8) * 8))
                ref = ref.resize(dims, Image.Resampling.LANCZOS)
                control = control.resize(dims, Image.Resampling.NEAREST)
                locked = np.asarray(Image.fromarray(locked).resize(dims, Image.Resampling.NEAREST))
            inputs = {
                "size": ref.size,
                "source_rgb_sha256": hashlib.sha256(ref.tobytes()).hexdigest(),
                "control_rgb_sha256": hashlib.sha256(control.tobytes()).hexdigest(),
                "locked_u8_sha256": hashlib.sha256(locked.astype("uint8").tobytes()).hexdigest(),
                "control_encoding": encoding,
            }
            for seed in seeds:
                for scale in scales:
                    start = perf_counter()
                    result = pipe(
                        prompt=prompt,
                        image=ref,
                        control_image=control,
                        controlnet_conditioning_scale=scale,
                        strength=0.65,
                        num_inference_steps=15,
                        guidance_scale=7.0,
                        generator=torch.Generator("cpu").manual_seed(seed),
                        height=ref.height,
                        width=ref.width,
                    )
                    raw = result.images[0]
                    file = f"{site}-{camera}-{seed}-{int(scale)}.png"
                    raw.save(evidence / file)
                    a, b = np.asarray(ref), np.asarray(raw)
                    mixed = np.where(locked[:, :, None], a, b)
                    if not any(result.nsfw_content_detected or []):
                        Image.fromarray(mixed).save(evidence / ("localized-" + file))
                    rows.append(
                        dict(
                            inputs=inputs,
                            site=site,
                            camera=camera,
                            seed=seed,
                            explicit_edge_scale=scale,
                            seconds=perf_counter() - start,
                            image=file,
                            sha256=hashlib.sha256((evidence / file).read_bytes()).hexdigest(),
                            raw_locked_pixels_changed=int(np.any(a != b, axis=2)[locked].sum()),
                            locked_pixels=int(locked.sum()),
                            localized_locked_changed=int(np.any(a != mixed, axis=2)[locked].sum()),
                            filtered=result.nsfw_content_detected,
                        )
                    )
                    temporary = ledger.with_suffix(".tmp")
                    temporary.write_text(
                        json.dumps(
                            dict(
                                base=BASE,
                                base_commit=BASE_SHA,
                                model=CONTROL,
                                model_commit=CONTROL_SHA,
                                precision=precision,
                                device=device,
                                torch=torch.__version__,
                                prompt=prompt,
                                steps=15,
                                strength=0.65,
                                guidance_scale=7.0,
                                costs_usd=0,
                                external_inference_calls=0,
                                rows=rows,
                            ),
                            indent=2,
                        )
                        + "\n"
                    )
                    temporary.replace(ledger)


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("root", type=Path)
    p.add_argument("--sites", nargs="+", default=["moderate"])
    p.add_argument("--cameras", nargs="+", default=["oblique"])
    p.add_argument("--seeds", nargs="+", type=int, default=[11, 23, 37])
    p.add_argument("--precision", choices=["fp16", "fp32"], default="fp16")
    p.add_argument("--device", choices=["cpu", "mps"])
    p.add_argument("--output", type=Path, required=True, help="New directory for this run.")
    p.add_argument("--max-width", type=int, choices=[192, 384], default=384)
    p.add_argument("--prompt", default=PROMPT)
    p.add_argument("--scales", nargs="+", type=float, choices=[0.0, 1.0], default=[0.0, 1.0])
    args = p.parse_args()
    run(
        args.root,
        args.sites,
        args.cameras,
        args.seeds,
        args.precision,
        args.device,
        args.output,
        args.max_width,
        args.prompt,
        args.scales,
    )
