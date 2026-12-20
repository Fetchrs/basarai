# Stamping a Brand's Logo onto a video clip

Research for [#21](https://github.com/Fetchrs/basarai/issues/21) (map [#17](https://github.com/Fetchrs/basarai/issues/17)). Checked 2026-12-20. Facts, measurements and options only; no product decisions.

## Headline

- Stamping a Logo onto a clip means decoding and re-encoding every frame. Pillow can't do it. The usual tool is the `ffmpeg` CLI with an `overlay` filter, run as a subprocess.
- Debian's `ffmpeg` package on our `python:3.13-slim` base adds **~585 MB uncompressed and ~163 MB compressed** to the image (measured). The current image is ~560 MB ([docs/docker.md](../docs/docker.md)). Every ready-made build with an H.264 encoder is a **GPL** build (Debian, BtbN `gpl`, PyAV wheels), because the encoder is libx264.
- Cost per clip is small. An 8 s 1080p overlay takes **~7.5 s wall on 1 CPU** at `-preset veryfast` (~280 MiB peak) and **~22 s on 1 CPU** at `-preset medium` (~470 MiB). 720p takes about half that. Each extra thread roughly halves wall time. The host is Bunny Magic Containers, which gives **8 CPUs / 32 GiB per pod** (1 CPU / 4 GiB on trial accounts).
- At CRF 18, quality loss is small: **VMAF 97.5–98.7** against a lossless reference. Audio comes through **bit-exact** with `-c:a copy` (MD5 match).
- The only clip model reachable today is `gemini-omni-1.2-flash`, which takes up to 6 reference images or a start frame. Google says "the model will decide how to use the image", so a Logo sent to the Provider is not a pixel-exact stamp. Overlaying at playback costs nothing, but the downloaded file and the URL an Agent receives carry no Logo.

## How images get a Logo today

- `backend/app/services/watermark.py` `apply_watermark()` composites the Logo with Pillow. The Logo is scaled to at most **15% of image width** (`WATERMARK_SCALE`), set to **70% opacity** (`WATERMARK_OPACITY`) and placed at the **bottom-right with a 20 px margin** (`WATERMARK_MARGIN_PX`). The result is saved as PNG.
- `backend/app/services/generations.py` `_store_image()` calls it after `resize_to_preset`, when `logo_mode` is `watermark` or `both` (`_LOGO_STAMP_MODES`). It downloads the Logo from Storage each time (`bucket.download(brand.logo_path)`). `_store_image` runs in `asyncio.to_thread` inside the background task that `run_in_background` starts. `start_generation` raises `LogoRequiredError` up front if a stamp mode is asked for and the Brand has no Logo.
- The `prompt` Logo Mode only describes the Logo in the prompt (`compose_full_prompt(... logo_mode=..., brand_has_logo=...)`). It stamps nothing.

## The ffmpeg equivalent of `apply_watermark`

```sh
ffmpeg -threads N -i clip.mp4 -i logo.png \
  -filter_complex "[1:v]format=rgba,scale=<0.15*W>:-2:flags=lanczos,colorchannelmixer=aa=0.7[l];[0:v][l]overlay=W-w-20:H-h-20,format=yuv420p[v]" \
  -filter_complex_threads N -map "[v]" -map 0:a? \
  -c:v libx264 -preset <veryfast|medium> -crf 18 -threads N -pix_fmt yuv420p \
  -c:a copy -movflags +faststart out.mp4
```

- `scale` on the Logo input stands in for the LANCZOS resize, and `colorchannelmixer=aa=0.7` for the alpha multiply. `overlay=W-w-20:H-h-20` gives the same bottom-right 20 px position. The video itself is never scaled.
- `-c:a copy` passes the audio packets through untouched. `-movflags +faststart` puts the index at the front of the file so browsers can start playing before the download finishes.
- The Logo is still a PNG (or other uploaded format) in Storage. ffmpeg reads it as a second input. The clip and the Logo need to be on local disk or piped in. Ephemeral disk on Bunny is 10 GiB per container ([Bunny limits][bunny-limits]).

## ffmpeg in our Docker image

### Size (measured, linux/arm64, 2026-12-20)

| Image | Uncompressed | gzip of `docker save` |
|---|---|---|
| `python:3.13-slim` (Debian 13.8 "trixie") | 202 MB | 43 MB |
| same + `apt-get install --no-install-recommends ffmpeg` | 787 MB | 206 MB |
| **Delta** | **+585 MB** | **+163 MB** |

- Debian ships `ffmpeg 7.1.6-0+deb13u1` and pulls in 289 installed packages in total. The biggest are `libllvm19` (~120 MB), `mesa-libgallium`, `libflite1`, `libz3-4` and `libcodec2`. They come in through Debian's broad configure line (`--enable-opencl`, `--enable-libplacebo`, `--enable-libflite`, `--enable-sdl2`, …), not through anything the overlay needs.
- Smaller options, sizes from release metadata (not installed or measured in our image):
  - BtbN static builds, n8.1, as `.tar.xz`: `linux64-gpl` 62.4 MB, `linux64-lgpl` 56.5 MB, `linuxarm64-gpl` 52.2 MB ([BtbN releases][btbn-rel]). These are self-contained static executables, which avoids the Debian dependency tree.
  - PyAV wheels (`av` 19.1.0, abi3): 29.6 MB for x86_64 and 27.9 MB for aarch64 ([PyPI][pypi-av]). PyAV is a Python binding, so there's no subprocess, but per-frame work goes through Python.
  - A custom ffmpeg build with only the h264/png decoders, the overlay/scale/format filters, libx264 and the mp4 muxer would be much smaller. Not measured.

### Licence

- FFmpeg is LGPL 2.1+ by default. It has optional parts under GPL v2, and "If those parts get used the GPL applies to all of FFmpeg". The LGPL checklist says to build "without "--enable-gpl"" and to make sure you aren't "using any GPL libraries (notably libx264)" ([FFmpeg legal][ff-legal]).
- **Debian's package is a GPL build.** Its configure line includes `--enable-gpl --enable-libx264 --enable-libx265`, with no `--enable-version3`, which makes it GPL v2+ (read from `ffmpeg -version` in the container).
- **BtbN `lgpl` builds lack** "libraries that are GPL-only. Most prominently libx264 and libx265" ([BtbN README][btbn]). FFmpeg has no software H.264 encoder of its own. An LGPL build therefore produces H.264 only through `libopenh264` (Cisco, BSD-licensed) or a hardware encoder, if either was enabled at build time. Bunny containers have no hardware encoder documented.
- **PyAV wheels bundle x264 and x265** ("x264 … (except armv7l)", "x265 4.4"), so the bundled FFmpeg is also a GPL build ([pyav-ffmpeg README][pyav-ffmpeg]).
- What GPL means here: the FFmpeg legal page's checklist is written for programs that *link* FFmpeg and *distribute* it ("Distribute the source code of FFmpeg…"). The page says nothing about running the `ffmpeg` binary on a server you operate. Today the image goes to a private registry for our own Bunny deployment ([docs/docker.md](../docs/docker.md)). The Basar repo is public with no licence file (`gh repo view`), but the Dockerfile only installs packages and doesn't vendor ffmpeg into the repo. This is not legal advice. Publishing the image, or shipping it to others, is where GPL source obligations would come into play.
- Patents: FFmpeg's legal page warns that H.264 "may involve the use of a claimed Intellectual Property Right", and for commercial products says "You might have a problem here" ([FFmpeg legal][ff-legal]). That applies to any H.264 encoder whatever its licence. Re-encoding to a royalty-free codec such as AV1 (`libsvtav1`) or VP9 avoids H.264, at higher CPU cost and with weaker social-platform and browser support.

## CPU time and memory per clip (measured)

Method: a synthetic clip from `testsrc2` with light temporal noise, 8 s, 24 fps, H.264 High, ~10 Mbps (1080p) or ~5 Mbps (720p), plus a 128 kbps AAC sine-wave track. The Logo is a 600×200 RGBA PNG scaled to 15% of width. Encode settings are `-crf 18 -c:a copy` with threads pinned to the CPU cap. Runs used Debian ffmpeg 7.1.6 in a `python:3.13-slim` container with `docker run --cpus=N` on an Apple M4 Max (arm64 VM). Peak memory is cgroup `memory.peak`, which includes page cache. Scripts and media are in the scratchpad, not the repo.

| Clip | CPUs (= threads) | `-preset veryfast` wall / peak mem | `-preset medium` wall / peak mem |
|---|---|---|---|
| 1080p 8 s | 1 | 7.5 s / 279 MiB | 21.8 s / 469 MiB |
| 1080p 8 s | 2 | 4.1 s / 335 MiB | 11.3 s / 523 MiB |
| 1080p 8 s | 4 | 2.1 s / 391 MiB | 6.5 s / 585 MiB |
| 720p 8 s | 1 | 4.0 s / 145 MiB | 10.8 s / 230 MiB |
| 720p 8 s | 2 | 2.0 s / 169 MiB | 6.1 s / 255 MiB |

- Total CPU work is roughly constant per clip: ~7 CPU-s at veryfast and ~20 CPU-s at medium for 1080p 8 s (native macOS run with `/usr/bin/time`). A 12 s clip is about 1.5× that. 1080×1920 portrait has the same pixel count as 1920×1080.
- **Thread count matters.** ffmpeg sizes its thread pools from the cores it can see, not the cgroup quota. Unpinned under `--cpus=1`, the 1080p veryfast run took **13.7 s and 865 MiB** instead of 7.5 s and 279 MiB. Bunny's docs warn about the same thing: apps "may still detect the total number of CPU cores available on the host machine (which can be 32 or more cores)", and they advise setting thread counts explicitly ([Bunny limits][bunny-limits]).
- These numbers are from Apple silicon. Bunny's CPU model isn't published, and server cores may be slower per thread, so treat the table as an order of magnitude.
- **Host:** the repo deploys to **Bunny Magic Containers** ([docs/docker.md](../docs/docker.md), [specs/002-dockerization/research.md](../specs/002-dockerization/research.md)). There's no Railway, Render or Fly config in the repo. Each pod gets **8 CPUs and 32 GiB** on standard accounts, and "each instance runs with 1 CPU and 4 GiB of memory" on trial accounts ([Bunny limits][bunny-limits]). CPU is "$0.02 per CPU per hour", billed "per second of CPU time consumed" ([Bunny pricing][bunny-pricing]), so ~20 CPU-s comes to about **$0.0001 per clip**.
- Concurrency: uvicorn runs one worker (`scripts/container-entrypoint.sh`), and each Generation is an asyncio task. An ffmpeg subprocess runs outside the GIL. Several Users finishing clips at once could each take N threads of the pod's 8 CPUs, and today the only cap is 3 in progress per User (`IN_PROGRESS_LIMIT`).

## Re-encoding quality loss, and how to keep it small

The table compares each output against a **lossless** encode of the same overlay (`-qp 0`), so it measures only the cost of the re-encode. 1080p 8 s, 2 threads:

| Preset / CRF | Output size | VMAF | SSIM | PSNR |
|---|---|---|---|---|
| veryfast / 18 | 14.6 MiB | 97.5 | 0.986 | 45.3 dB |
| veryfast / 20 | 10.7 MiB | 96.6 | 0.983 | 44.1 dB |
| veryfast / 23 | 6.2 MiB | 94.9 | 0.976 | 41.9 dB |
| medium / 18 | 14.7 MiB | 98.7 | 0.986 | 46.6 dB |
| medium / 20 | 11.8 MiB | 98.0 | 0.984 | 45.5 dB |
| medium / 23 | 8.1 MiB | 96.8 | 0.979 | 43.8 dB |

- The source was 9.7 MiB. At CRF 18 the output came out **~50% larger** than the source, because the grain makes the synthetic clip hard to compress. Real Provider clips may behave differently. The storage research ([#20](https://github.com/Fetchrs/basarai/issues/20)) plans ~8 MB per 8 s 1080p clip, and a CRF 18 re-encode can exceed that.
- Ways to keep loss small: re-encode only once (the overlay is the only step, and the video is not scaled), use a low CRF (18–20), prefer a slower preset, keep the source's resolution, frame rate and `yuv420p`, and copy audio. H.264 has no practical way to re-encode only the Logo's corner, so the whole frame is always re-encoded.
- Not checked: the Provider's real codec, bitrate and colour tags. The Omni docs only say `video/mp4` ([Omni docs][g-omni]). Colour metadata (e.g. bt709 tags) should be checked on a real clip and carried over if ffmpeg drops it. Also not checked: whether re-encoding affects Google's invisible SynthID mark.
- Omni's 1080p is itself "upscaled" ([Omni docs][g-omni]). Stamping at 1080p re-encodes an upscaled frame, and stamping a 720p clip costs about half as much.

## Audio

- With `-c:a copy` the audio stream is **bit-exact**. Its packet MD5 matched the source in the test (`4cc066d4…` both times). Nothing touches the audio unless the command re-encodes it.
- Omni clips always carry native audio ("synchronized video and native audio", [Omni docs][g-omni]). `-map 0:a?` keeps the audio, and doesn't fail on a clip that has none.

## Alternatives

### 1. Send the Logo to the Provider (reference image or start frame)

- **OpenAI:** not available. The Sora 2 models and Videos API "were shut down on September 24, 2026", with "No one-to-one replacement API" ([OpenAI video guide][oai-guide]). When it existed, `input_reference` was used as "the first frame of your video" and had to "match the target video's resolution (`size`)".
- **Gemini, `gemini-omni-1.2-flash` (the only clip model on a Gemini API key, per [#18](https://github.com/Fetchrs/basarai/issues/18)):**
  - It takes "up to 6 reference images" per request, max 3 per character for 2 characters. The images can show characters or objects.
  - A single image can serve as the start of an image-to-video clip. First plus last frame is supported for 3–10 s clips. "You can prompt to include text in your video and Gemini Omni will render in a way that is correct and readable" ([Omni docs][g-omni]).
  - The docs say nothing about logos, brands or trademarks. #18 found that the model "will decide how to use the image".
  - So a Brand's existing image Generation that is already stamped could serve as the start frame. The Logo would appear at frame 0, but nothing guarantees it stays put, keeps its shape, or survives camera motion.
- **Veo 3.1 GA** (Google Cloud, not a Gemini API key) supports "asset" reference images on 3.1 and Fast ([#18 research][r18]). It isn't reachable with a stored Gemini key.
- Cost: no extra compute on our side. A pixel-exact, fixed-position Logo can't be guaranteed.

### 2. Overlay only at playback in the web player

- A CSS-positioned `<img>` over the `<video>` element, using the same 15% / 70% / bottom-right / 20 px rule. There's no `<video>` player in the frontend yet.
- Zero server CPU and no image-size or licence change. The stored clip stays the Provider's original.
- But the downloaded file has no Logo, and neither does the public Storage URL. The MCP tool returns that URL to Agents (`image_url` in `backend/app/mcp_server/generation_tools.py`), so a clip an Agent or a User posts to social media wouldn't carry the Logo either. A canvas-based download (decode and re-encode in the browser with WebCodecs/MediaRecorder) would move the re-encode to the User's device instead.

### 3. No Logo on video

- Video Generations would accept only `none` or `prompt` Logo Modes. `prompt` already exists and only describes the Logo in text.
- `start_generation` already rejects the stamp modes when the Brand has no Logo (`LogoRequiredError`). A similar check would reject `watermark` and `both` for video.

### 4. Stamp on our server (ffmpeg, above)

- Image grows +163 MB compressed with Debian's package, or ~50–60 MB with a static build. The H.264 encoder means a GPL build.
- ~2–22 s of CPU per clip, depending on preset and threads, and 150–600 MiB peak memory.
- Small, controllable quality loss. Audio untouched.
- Fits the existing `_store_image` flow: download clip → overlay → upload. The 240 s stuck window (`STUCK_AFTER`) covers it.

## Sources

- Repo: `backend/app/services/watermark.py`, `backend/app/services/generations.py`, `backend/app/mcp_server/generation_tools.py`, `Dockerfile`, `docs/docker.md`, `scripts/container-entrypoint.sh`, `specs/002-dockerization/research.md`.
- Measurements: local ffmpeg 8.1.1 (Homebrew, macOS arm64) and Debian ffmpeg 7.1.6 in `python:3.13-slim` (Docker 29.1, linux/arm64), 2026-12-20.
- [bunny-limits]: https://bunny.net/docs/magic-containers/limits
- [bunny-pricing]: https://bunny.net/docs/magic-containers/pricing
- [ff-legal]: https://ffmpeg.org/legal.html
- [btbn]: https://github.com/BtbN/FFmpeg-Builds
- [btbn-rel]: https://github.com/BtbN/FFmpeg-Builds/releases/tag/latest (asset sizes via `gh api`)
- [pypi-av]: https://pypi.org/pypi/av/json
- [pyav-ffmpeg]: https://github.com/PyAV-Org/pyav-ffmpeg
- [oai-guide]: https://developers.openai.com/api/docs/guides/video-generation
- [g-omni]: https://aistudio.google.com/docs/omni
- [r18]: https://github.com/Fetchrs/basarai/blob/research/video-models/research/video-models.md

[bunny-limits]: https://bunny.net/docs/magic-containers/limits
[bunny-pricing]: https://bunny.net/docs/magic-containers/pricing
[ff-legal]: https://ffmpeg.org/legal.html
[btbn]: https://github.com/BtbN/FFmpeg-Builds
[btbn-rel]: https://github.com/BtbN/FFmpeg-Builds/releases/tag/latest
[pypi-av]: https://pypi.org/pypi/av/json
[pyav-ffmpeg]: https://github.com/PyAV-Org/pyav-ffmpeg
[oai-guide]: https://developers.openai.com/api/docs/guides/video-generation
[g-omni]: https://aistudio.google.com/docs/omni
[r18]: https://github.com/Fetchrs/basarai/blob/research/video-models/research/video-models.md
