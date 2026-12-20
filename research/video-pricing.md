# What does one video clip cost on each Provider?

Research for [#19](https://github.com/Fetchrs/basarai/issues/19) (map [#17](https://github.com/Fetchrs/basarai/issues/17)). Facts only, no product decisions. Every page below was read on **2026-12-20** unless a different date is given.

## Short answer

- **OpenAI has no video model on its API.** OpenAI shut down `sora-2`, `sora-2-pro` and the Videos API on **2026-09-24** and lists "no one-to-one replacement". The current OpenAI models list and pricing page show no video-generation model. [S1, S2, S3]
- **Gemini API: the only clip model is `gemini-omni-1.2-flash`.** All Veo models on the Gemini API are shut down: Veo 3.1 Preview (standard, Fast and Lite) on **2026-10-22**, and Veo 3.0 / 3.0 Fast / 2.0 on 2026-06-30. Google names `gemini-omni-1.2-flash` as the replacement. [S4, S5]
- **Omni price:** $12.00 per 1M video output tokens. At the default 720p a clip uses 5,792 tokens per second, which is about $0.0695/s, so an 8s clip costs about **$0.56**. At the highest resolution (4K, upscaled) it costs about **$1.67**. Audio is generated natively, and no separate audio charge is listed. [S6, S7]
- **Failed or blocked jobs (Gemini):** Google's general billing FAQ says HTTP errors and blocked prompts are not billed. A response that ends with `finishReason: SAFETY` bills the input tokens but not the output tokens. The FAQ is written for `generateContent`. Nothing in the docs says how a blocked Omni video on the Interactions API is billed. [S8, S7]
- **Both image models Basar calls today are retired or retiring** (`MODEL_FOR_PROVIDER` in `backend/app/services/presets.py`):
  - `gemini-3-pro-image-preview` was shut down on 2026-06-25. Its replacement, `gemini-3-pro-image`, costs $0.134 per 2K image. [S5, S4]
  - `gpt-image-2` is marked Deprecated (notice 2026-11-10). At Basar's sizes it costs $0.005–$0.211 per image, depending on quality. [S2, S9]

## 1. Price tables (per model, resolution, length, audio)

### Gemini API: `gemini-omni-1.2-flash` (live)

Omni is billed in tokens. The rates below are the paid-tier Standard rates. The free tier is "Not available". [S4]

| Item | Rate | Source |
| --- | --- | --- |
| Input (text / image / video) | $1.50 per 1M tokens | S4 |
| Output, text (including thinking tokens) | $9.00 per 1M tokens | S4 |
| Output, video | $12.00 per 1M tokens | S4 |

Video output tokens per second of clip, and the per-second price this works out to (tokens/s × $12 / 1M):

| Resolution | Tokens per second | $ per second | Notes | Source |
| --- | --- | --- | --- | --- |
| 360p | 1,931 | $0.0232 | lowest | S4 |
| **720p** | **5,792** | **$0.0695** | **default resolution** | S4, S6 |
| 1080p | 8,688 | $0.1043 | "upscaled" / "with upsampling" | S4, S6 |
| **4K** | **17,376** | **$0.2085** | **highest; upscaled** | S4, S6 |

Other parameters (from the Omni guide [S6]):

- **Length:** `duration` takes any whole second from 3s to 15s. The default is 10s, and anything over 15s returns an invalid-argument error. First/last-frame interpolation and per-turn extension allow only 3–10s.
- **Aspect ratio:** 16:9 (default) or 9:16.
- **Audio:** "native audio" is generated with every clip. The guide documents no setting to turn audio off; you steer the audio through the prompt. Neither the pricing page nor the guide lists an audio surcharge or a silent-video discount. For Omni, the pricing page bills only "video" output tokens [S4].
- **API surface:** Omni runs on the Interactions API (`client.interactions.create`, with `response_format={"type": "video", ...}`). This is a different surface from the `generate_content` call Basar's Gemini image adapter uses today.
- The pricing page's own examples match the table: "~$0.70 for a 10s clip, ~$1.04 for a 15s clip" at 720p [S4].

Not a clip model: `genie-4` (real-time interactive world streaming, about $0.10/s) is also on the Gemini API video page. It streams a live session and does not produce a fixed-length clip [S4, S7].

### OpenAI: none live

| Model | Status (2026-12-20) | Source |
| --- | --- | --- |
| `sora-2`, `sora-2-2025-10-06`, `sora-2-2025-12-08` | Shut down 2026-09-24 (notice 2026-03-24), "No one-to-one replacement" | S1, S2 |
| `sora-2-pro`, `sora-2-pro-2025-10-06` | Shut down 2026-09-24, "No one-to-one replacement" | S1, S2 |
| Videos API (`/v1/videos`) | Shut down 2026-09-24 | S1, S2 |
| Any newer OpenAI video model | None listed on the models page or the pricing page | S3, S10 |

For reference only, here are the **last published Sora prices**, taken from an archived OpenAI pricing page captured 2026-09-21, three days before shutdown. These models can no longer be called. [S11]

| Model | Resolution (landscape / portrait) | Standard $/s | Batch $/s |
| --- | --- | --- | --- |
| `sora-2` | 720p (1280x720 / 720x1280) | $0.10 | $0.05 |
| `sora-2-pro` | 720p (1280x720 / 720x1280) | $0.30 | $0.15 |
| `sora-2-pro` | 1024p (1792x1024 / 1024x1792) | $0.50 | $0.25 |
| `sora-2-pro` | 1080p (1920x1080 / 1080x1920) | $0.70 | $0.35 |

Sora clips included audio, and that pricing page listed no separate audio charge [S11, S1].

### Gemini API: Veo (shut down)

| Model | Shutdown date | Replacement | Source |
| --- | --- | --- | --- |
| `veo-3.1-generate-preview` | 2026-10-22 | `gemini-omni-1.2-flash` | S5 |
| `veo-3.1-fast-generate-preview` | 2026-10-22 | `gemini-omni-1.2-flash` | S5 |
| `veo-3.1-lite-generate-preview` | 2026-10-22 | `gemini-omni-1.2-flash` | S5 |
| `veo-3.0-generate-001`, `veo-3.0-fast-generate-001`, `veo-2.0-generate-001` | 2026-06-30 | `gemini-omni-1.2-flash`, or the GA Veo models on the Gemini Enterprise Agent Platform | S5 |

The current Gemini pricing page lists no Veo prices [S4]. I could not retrieve an archived copy of the Gemini pricing page from before 2026-10-22: the Wayback captures redirect to a Google sign-in page. So the last Veo prices are not recorded here. The GA Veo 3.1 models live on the Gemini Enterprise Agent Platform (Google Cloud), which has its own pricing and billing. Its prices were not researched here [S5, S7].

## 2. Worked figures: 4s, 8s and 12s clips

All figures count **video output tokens only**. They leave out input tokens (the prompt at $1.50/1M, about $0.0015 per 1,000 prompt tokens) and any thinking/text output tokens ($9.00/1M), whose count per clip is not documented.

### Live: `gemini-omni-1.2-flash` (price page read 2026-12-20 [S4])

| Resolution | 4s | 8s | 12s | (default 10s) |
| --- | --- | --- | --- | --- |
| 360p (lowest) | $0.093 | $0.185 | $0.278 | $0.232 |
| **720p (default)** | **$0.278** | **$0.556** | **$0.834** | $0.695 |
| 1080p (upscaled) | $0.417 | $0.834 | $1.251 | $1.043 |
| **4K (highest, upscaled)** | **$0.834** | **$1.668** | **$2.502** | $2.085 |

Arithmetic: seconds × tokens/s × $12 / 1,000,000. For example, 8 × 5,792 × 12 / 1e6 = $0.556.

### Historical only: Sora (archived price page captured 2026-09-21 [S11]; not callable since 2026-09-24)

| Model, resolution | 4s | 8s | 12s |
| --- | --- | --- | --- |
| `sora-2` 720p | $0.40 | $0.80 | $1.20 |
| `sora-2-pro` 720p | $1.20 | $2.40 | $3.60 |
| `sora-2-pro` 1080p (highest) | $2.80 | $5.60 | $8.40 |

The retained Sora guide's examples use `seconds` values of 8, 16 and 20 [S1]. I did not confirm from a primary source that 4 and 12 were accepted values at shutdown. The Sora figures are per-second arithmetic. The retained guide does not state a default resolution [S1].

## 3. Is a blocked, failed or cancelled job billed?

### Gemini API

From Google's billing FAQ, "Am I charged for failed, blocked, or canceled requests?" [S8]:

| How the request ends | Input tokens | Output and thinking tokens |
| --- | --- | --- |
| HTTP 4xx or 5xx error (still counts against quota) | Not billed | Not billed |
| HTTP 200, prompt blocked (`promptFeedback.blockReason`, no candidates) | Not billed | Not billed |
| HTTP 200, `finishReason: SAFETY` | Billed | Not billed (or only earlier streamed chunks) |
| HTTP 200, other non-standard `finishReason` (unary, or first streamed chunk) | Not billed | Not billed |
| HTTP 200, other non-standard `finishReason` after earlier streamed chunks | Billed | Only tokens from earlier chunks |
| Stream cancelled before first chunk | Not billed | Not billed |
| Stream cancelled after one or more chunks | May be billed | May be billed up to the last delivered chunk |

Caveats:

- The FAQ uses `generateContent` field names (`promptFeedback`, `finishReason`). Omni runs on the Interactions API, and neither the Omni guide [S6] nor the Omni pricing entry [S4] says how a blocked or failed Omni video is billed. The Omni guide says only that Omni filters both the input prompt and the generated video, and that prompts violating usage policy are blocked [S6].
- The same pricing page says "Blocked requests aren't billed" for the Lyria music models [S4]. It makes no such statement for Omni.
- For Genie 4 (not a clip model), the page lists failed setup as $0 [S4].

### OpenAI

Not applicable: there is no OpenAI video API to bill. The retained Sora guide [S1] does not state how failed or blocked Sora jobs were billed.

## 4. Comparison: per-image price of the models Basar uses today

`backend/app/services/presets.py` sets `MODEL_FOR_PROVIDER = {"openai": "gpt-image-2", "gemini": "gemini-3-pro-image-preview"}`.

### OpenAI `gpt-image-2`

The OpenAI adapter (`backend/app/services/providers/openai_image.py`) sends `size` 1024x1024, 1536x1024 or 1024x1536. It sends no `quality`, so the API default `auto` applies, and OpenAI says the cost of `auto` "depends on the generated image" [S9].

Image output cost per image (excluding input tokens) [S9]:

| Quality | 1024×1024 | 1024×1536 | 1536×1024 |
| --- | --- | --- | --- |
| Low | $0.006 | $0.005 | $0.005 |
| Medium | $0.053 | $0.041 | $0.041 |
| High | $0.211 | $0.165 | $0.165 |

Status:

- `gpt-image-2` and `gpt-image-2-2026-04-21` are **Deprecated**. The notice date is 2026-11-10, and the replacements are `gpt-image-2.6-sunburst` or `gpt-image-2.6-flare` [S2, S12].
- The deprecations page shows no shutdown date for it. OpenAI's stated minimum notice for image-generation models is 3 months [S2]. That would put shutdown no earlier than about 2027-02-10; this is an inference, not a published date.
- The current pricing page no longer lists `gpt-image-2`. It lists only the 2.6 models at $30 per 1M image output tokens [S10].

### Gemini `gemini-3-pro-image-preview`

The Gemini adapter (`backend/app/services/providers/gemini_image.py`) requests `image_size="2K"`.

- `gemini-3-pro-image-preview` was **shut down on 2026-06-25**. Its replacement is `gemini-3-pro-image` [S5].
- `gemini-3-pro-image` (live, no shutdown announced) costs $120 per 1M image output tokens. A 1K–2K image uses 1,120 tokens, so **$0.134 per image**; a 4K image costs $0.24. Image input costs about $0.0011 per image (560 tokens at $2.00/1M) [S4].

### Side by side (8s clip vs one image)

| | Price |
| --- | --- |
| One image, `gemini-3-pro-image` at 2K | $0.134 |
| One image, `gpt-image-2` at Basar's sizes | $0.005 (low) to $0.211 (high) |
| One 8s clip, Omni 720p default | $0.556 (about 4.1× the Gemini 2K image) |
| One 8s clip, Omni 4K highest | $1.668 (about 12.4× the Gemini 2K image) |

## Sources

All read 2026-12-20 except S11. Where a docs URL redirected, the final URL is shown.

- **S1** OpenAI, "Video generation with Sora" (retained guide with shutdown banner): https://developers.openai.com/api/docs/guides/video-generation
- **S2** OpenAI, Deprecations (Sora rows; `gpt-image-2` row; notice periods): https://developers.openai.com/api/docs/deprecations
- **S3** OpenAI, Models (no video model listed): https://developers.openai.com/api/docs/models
- **S4** Google, Gemini Developer API pricing (Omni, Genie 4, Gemini 3 Pro Image, Lyria): https://ai.google.dev/gemini-api/docs/pricing → https://aistudio.google.com/docs/pricing
- **S5** Google, Gemini deprecations (Veo, Nano Banana, Omni tables): https://ai.google.dev/gemini-api/docs/deprecations → https://aistudio.google.com/docs/deprecations
- **S6** Google, "Generate and edit videos with Gemini Omni Flash": https://aistudio.google.com/docs/omni
- **S7** Google, "Video generation in the Gemini API": https://ai.google.dev/gemini-api/docs/video → https://aistudio.google.com/docs/video
- **S8** Google, Gemini API Billing FAQ, "Am I charged for failed, blocked, or canceled requests?": https://aistudio.google.com/docs/billing
- **S9** OpenAI, Image generation guide ("Cost and latency", "Historical output costs", GPT-Image-2 settings): https://developers.openai.com/api/docs/guides/image-generation
- **S10** OpenAI, Pricing (current; no video section; image models are 2.6 only): https://platform.openai.com/docs/pricing → https://developers.openai.com/api/docs/pricing
- **S11** OpenAI, Pricing, Wayback capture 2026-09-21 ("Video generation models" table): https://web.archive.org/web/20260921100522/https://developers.openai.com/api/docs/pricing
- **S12** OpenAI, GPT-Image-2 model page ("Deprecated"): https://developers.openai.com/api/docs/models/gpt-image-2
