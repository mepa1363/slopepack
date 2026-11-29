"""Make an annotated, slowed viewing copy from the original public interaction recording."""

import subprocess
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont, ImageOps

root = Path(__file__).resolve().parents[3]
source = root / "research/rd-v3/canvas/evidence"
output = root / "docs/rd-v3/evidence/canvas-walkthrough.mp4"
width, height, fps = 1200, 848, 15
# Preserve frame content, including the source attribution visible in hybrid mode.
video_height = 768
regular = ImageFont.load_default(size=21)
bold = ImageFont.load_default(size=30)


def layout(image, title, note):
    frame = Image.new("RGB", (width, height), (23, 33, 32))
    visible = ImageOps.contain(image, (width, video_height), method=Image.Resampling.LANCZOS)
    frame.paste(visible, ((width - visible.width) // 2, (video_height - visible.height) // 2))
    draw = ImageDraw.Draw(frame)
    draw.text((22, video_height + 6), title, font=bold, fill=(250, 249, 242))
    draw.text((23, video_height + 45), note, font=regular, fill=(214, 223, 217))
    return frame.tobytes()


def hold(writer, path, title, note, seconds):
    with Image.open(path) as still:
        data = layout(still.convert("RGB"), title, note)
    for _ in range(seconds * fps):
        writer.write(data)


def main():
    args = [
        "ffmpeg",
        "-v",
        "error",
        "-y",
        "-f",
        "rawvideo",
        "-pix_fmt",
        "rgb24",
        "-s",
        f"{width}x{height}",
        "-r",
        str(fps),
        "-i",
        "-",
        "-c:v",
        "libx264",
        "-preset",
        "fast",
        "-crf",
        "22",
        "-pix_fmt",
        "yuv420p",
        "-movflags",
        "+faststart",
        "-metadata",
        (
            "comment=Houseplant by Marcel Padilla, rotated, positioned and scaled in the yard. "
            "https://github.com/marcelpadilla/splats/tree/"
            "c3e5ec0a8ddb3ab26f28a067a29d272fe1a23411/data/plant "
            "https://creativecommons.org/licenses/by/4.0/ | Material maps https://polyhaven.com/"
        ),
        str(output),
    ]
    with subprocess.Popen(args, stdin=subprocess.PIPE) as encoder:
        writer = encoder.stdin
        hold(
            writer,
            source / "shared-orbit.jpg",
            "SlopePack yard study",
            "Synthetic moderate-grade yard. The recorded interaction that "
            "follows plays at one-third speed.",
            3,
        )
        raw = subprocess.check_output(
            [
                "ffmpeg",
                "-v",
                "error",
                "-i",
                str(source / "homeowner.webm"),
                "-vf",
                "scale=800:512:force_original_aspect_ratio=decrease,pad=800:512:(ow-iw)/2:(oh-ih)/2",
                "-f",
                "rawvideo",
                "-pix_fmt",
                "rgb24",
                "-",
            ]
        )
        stride = 800 * 512 * 3
        assert len(raw) % stride == 0
        for offset in range(0, len(raw), stride):
            still = Image.frombytes("RGB", (800, 512), raw[offset : offset + stride])
            data = layout(
                still, "Draw and review a design", "Scripted browser replay on synthetic terrain."
            )
            for _ in range(3):
                writer.write(data)
        for filename, title, note in [
            (
                "registered-returns.jpg",
                "Inspect the observations",
                "The cloud retains 3,934 registered synthetic returns and their "
                "original elevations.",
            ),
            (
                "walk-deck.jpg",
                "Walk onto the proposed deck",
                "Eye-level inspection follows supported ground and the reviewed conceptual treads.",
            ),
            (
                "rejected-registration.jpg",
                "Recover from a misplaced source",
                "Rejecting an appearance source keeps the accepted ground and "
                "proposed deck visible.",
            ),
            (
                "branch-evening.jpg",
                "Compare the alternative in evening light",
                "The alternative has its own saved revision. The original remains "
                "available on the board.",
            ),
        ]:
            hold(writer, source / filename, title, note, 4)
        hold(
            writer,
            root / "docs/rd-v3/evidence/offline/moderate-eye-se-CYCLES.png",
            "Inspect a deterministic offline view",
            "Blender Cycles, moderate benchmark. This fixed-camera rendering "
            "uses the shared benchmark revision.",
            5,
        )
        hold(
            writer,
            source / "shared-orbit.jpg",
            "Source credits",
            "Houseplant by Marcel Padilla (CC BY 4.0). Materials from Poly Haven (CC0).",
            4,
        )
        writer.close()
        if encoder.wait():
            raise SystemExit("ffmpeg failed to encode the public demo")


if __name__ == "__main__":
    main()
