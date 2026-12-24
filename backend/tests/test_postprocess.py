import io
import subprocess

import pytest
from PIL import Image

from app.services.postprocess import first_frame_jpeg, resize_to_preset, stamp_logo
from app.services.presets import PLATFORM_PRESETS
from tests.fakes import mp4, png


def _make_image(width: int, height: int, color: tuple[int, int, int] = (255, 0, 0)) -> bytes:
    image = Image.new("RGB", (width, height), color)
    out = io.BytesIO()
    image.save(out, format="PNG")
    return out.getvalue()


def test_resize_same_aspect_downscales_correctly():
    src = _make_image(2048, 2048)
    result = resize_to_preset(src, 1080, 1080)
    out = Image.open(io.BytesIO(result))
    assert out.size == (1080, 1080)


def test_resize_wider_source_crops_to_square():
    src = _make_image(2000, 1000)
    result = resize_to_preset(src, 1080, 1080)
    out = Image.open(io.BytesIO(result))
    assert out.size == (1080, 1080)


def test_resize_taller_source_crops_to_square():
    src = _make_image(1000, 2000)
    result = resize_to_preset(src, 1080, 1080)
    out = Image.open(io.BytesIO(result))
    assert out.size == (1080, 1080)


def test_resize_tiny_source_upscales():
    src = _make_image(100, 100)
    result = resize_to_preset(src, 1080, 1080)
    out = Image.open(io.BytesIO(result))
    assert out.size == (1080, 1080)


def test_resize_every_image_preset_reaches_exact_dimensions():
    src = _make_image(1024, 1024)
    for key, preset in PLATFORM_PRESETS.items():
        if preset.kind != "image":
            continue
        result = resize_to_preset(src, preset.width, preset.height)
        out = Image.open(io.BytesIO(result))
        assert out.size == (preset.width, preset.height), f"{key} produced {out.size}"


def test_resize_output_is_png():
    src = _make_image(2000, 2000)
    result = resize_to_preset(src, 1080, 1080)
    assert Image.open(io.BytesIO(result)).format == "PNG"


def test_first_frame_of_a_clip_is_a_jpeg_of_its_size():
    frame = Image.open(io.BytesIO(first_frame_jpeg(mp4(72, 128))))
    assert (frame.format, frame.size) == ("JPEG", (72, 128))


def _ffmpeg(clip: bytes, tmp_path, *args: str) -> bytes:
    path = tmp_path / "clip.mp4"
    path.write_bytes(clip)
    return subprocess.run(
        ["ffmpeg", "-v", "error", "-i", str(path), *args, "pipe:1"],
        check=True, capture_output=True,
    ).stdout


def _frames(clip: bytes, tmp_path) -> list[Image.Image]:
    size = Image.open(io.BytesIO(first_frame_jpeg(clip))).size
    raw = _ffmpeg(clip, tmp_path, "-fps_mode", "passthrough", "-pix_fmt", "rgb24", "-f", "rawvideo")
    length = size[0] * size[1] * 3
    return [Image.frombytes("RGB", size, raw[i : i + length]) for i in range(0, len(raw), length)]


def _green_box(frame: Image.Image) -> tuple[int, int, int, int]:
    """Left, top, right and bottom of the green area of a red frame."""
    return frame.getchannel("G").point(lambda level: 255 if level > 60 else 0).getbbox()


@pytest.mark.parametrize(
    ("logo_size", "box"),
    [
        # 15% of 400 is 60; the frame ends at 400 x 200, less the 20 px margin.
        ((120, 60), (320, 150, 380, 180)),
        # As tall as the frame allows, 160, since 15% of the width would be 240 tall.
        ((50, 200), (340, 20, 380, 180)),
    ],
    ids=["wide", "tall"],
)
def test_the_logo_is_stamped_bottom_right_on_every_frame(tmp_path, logo_size, box):
    clip = mp4(400, 200)

    frames = _frames(stamp_logo(clip, png(*logo_size, "lime")), tmp_path)

    assert len(frames) == len(_frames(clip, tmp_path))
    for frame in (frames[0], frames[-1]):
        assert frame.size == (400, 200)
        # Video colors are stored at half size, so an edge can be off by a pixel or two.
        assert _green_box(frame) == pytest.approx(box, abs=2)


def test_the_stamped_logo_is_70_percent_opaque(tmp_path):
    stamped = stamp_logo(mp4(400, 200), png(120, 60, "lime"))

    red, green, blue = _frames(stamped, tmp_path)[0].getpixel((350, 165))

    assert (red, green, blue) == pytest.approx((0.3 * 255, 0.7 * 255, 0), abs=12)


def test_stamping_leaves_the_sound_exactly_as_it_was(tmp_path):
    clip = mp4(400, 200, sound=True)

    def sound(video: bytes) -> bytes:
        return _ffmpeg(video, tmp_path, "-map", "0:a", "-c", "copy", "-f", "framemd5")

    before = sound(clip)
    assert before.count(b"\n") > 40
    assert sound(stamp_logo(clip, png(120, 60, "lime"))) == before
