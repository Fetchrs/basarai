import io
import subprocess
import tempfile
from pathlib import Path

from PIL import Image

from app.services.watermark import fit_logo

FFMPEG_TIMEOUT_SECONDS = 60


def resize_to_preset(
    image_bytes: bytes, target_width: int, target_height: int
) -> bytes:
    image = Image.open(io.BytesIO(image_bytes))
    if image.mode not in ("RGB", "RGBA"):
        image = image.convert("RGBA" if "A" in image.mode else "RGB")

    img_w, img_h = image.size
    scale = max(target_width / img_w, target_height / img_h)
    new_w = round(img_w * scale)
    new_h = round(img_h * scale)
    image = image.resize((new_w, new_h), Image.Resampling.LANCZOS)

    left = (new_w - target_width) // 2
    top = (new_h - target_height) // 2
    image = image.crop((left, top, left + target_width, top + target_height))

    out = io.BytesIO()
    image.save(out, format="PNG")
    return out.getvalue()


def shrink_to_fit(image_bytes: bytes, long_side: int) -> bytes:
    """A PNG copy no longer than `long_side` on either side, keeping the shape."""
    image = Image.open(io.BytesIO(image_bytes))
    image.thumbnail((long_side, long_side), Image.Resampling.LANCZOS)
    out = io.BytesIO()
    image.save(out, format="PNG", optimize=True)
    return out.getvalue()


def first_frame_jpeg(video_bytes: bytes) -> bytes:
    """The first frame of a video, as a JPEG of the video's own size."""
    # A file, not a pipe: an MP4 may keep its index at the end, so ffmpeg must seek.
    with tempfile.NamedTemporaryFile(suffix=".mp4") as clip:
        clip.write(video_bytes)
        clip.flush()
        return subprocess.run(
            [
                "ffmpeg", "-v", "error", "-i", clip.name,
                "-frames:v", "1", "-q:v", "2", "-f", "image2pipe", "-c:v", "mjpeg", "pipe:1",
            ],
            check=True,
            capture_output=True,
            timeout=FFMPEG_TIMEOUT_SECONDS,
        ).stdout


def stamp_logo(video_bytes: bytes, logo_bytes: bytes) -> bytes:
    """The video with the Logo stamped on every frame, as `apply_watermark` does for images.

    The picture is encoded again; the sound is copied as it is.
    """
    frame_size = Image.open(io.BytesIO(first_frame_jpeg(video_bytes))).size
    logo, (x, y) = fit_logo(logo_bytes, frame_size)
    with tempfile.TemporaryDirectory() as folder:
        clip, stamp, stamped = (Path(folder, name) for name in ("in.mp4", "logo.png", "out.mp4"))
        clip.write_bytes(video_bytes)
        logo.save(stamp)
        subprocess.run(
            [
                "ffmpeg", "-v", "error", "-i", str(clip), "-i", str(stamp),
                "-filter_complex", f"[0:v][1:v]overlay={x}:{y}[v]",
                "-map", "[v]", "-map", "0:a?", "-c:a", "copy",
                "-c:v", "libx264", "-preset", "veryfast", "-crf", "18", "-pix_fmt", "yuv420p",
                # The index goes first, so a browser can start playing before it has it all.
                "-movflags", "+faststart", str(stamped),
            ],
            check=True,
            capture_output=True,
            timeout=FFMPEG_TIMEOUT_SECONDS,
        )
        return stamped.read_bytes()
