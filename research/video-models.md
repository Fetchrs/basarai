# Video models reachable with a Brand's OpenAI or Gemini Provider Key

Research for [#18](https://github.com/Fetchrs/basarai/issues/18) (map [#17](https://github.com/Fetchrs/basarai/issues/17)). Checked 2026-12-20 against the providers' own docs. Facts only; no Basar decisions.

## Headline

As of 2026-12-20, **one** video model is callable with the kind of key Basar stores: Google's **`gemini-omni-1.2-flash`**, through the Gemini API's **Interactions API**, and only on a **paid-tier** Gemini project.

- **OpenAI: no video model.** OpenAI shut down the Videos API and every Sora 2 model on **2026-09-24** (notice 2026-03-24) and lists "No one-to-one replacement". The current models catalog has no video-generation model. [OpenAI deprecations][oai-dep], [OpenAI video guide (archived banner)][oai-guide], [OpenAI models][oai-models]
- **Gemini: Veo is gone from the Gemini API.** Veo 2.0 and 3.0 shut down 2026-06-30. Veo 3.1, 3.1 Fast and 3.1 Lite (all `-preview`) shut down 2026-10-22. Google names `gemini-omni-1.2-flash` as the replacement, or "the GA models on the Gemini Enterprise Agent Platform". [Gemini deprecations][g-dep], [Veo page][g-veo]
- **Veo 3.1 GA still exists, but on Google Cloud, not the Gemini API.** `veo-3.1-generate-001` and `veo-3.1-fast-generate-001` are GA on Gemini Enterprise Agent Platform (formerly Vertex AI), `us-central1` only, retirement "May 4, 2027 or later". That platform authenticates with a Google Cloud project; whether an Agent Platform express-mode API key can call Veo is not documented. It is a different key from the Gemini API (AI Studio) key Basar validates against `generativelanguage.googleapis.com`. [Agent Platform Veo 3.1][gcp-veo], [express mode overview][gcp-express]

How Basar calls providers today, for context: the Gemini key is validated against `https://generativelanguage.googleapis.com/v1beta/models` and images go through the `google-genai` SDK (`backend/app/services/provider_validation.py`, `backend/app/services/providers/gemini_image.py`). The OpenAI key is validated against `https://api.openai.com/v1/models` and images go through `/v1/images/generations`.

## Comparison table

| | `gemini-omni-1.2-flash` (Gemini API) | Veo 3.1 / 3.1 Fast GA (Agent Platform, *not* a Gemini API key) | `sora-2` / `sora-2-pro` (OpenAI) |
|---|---|---|---|
| Status 2026-12-20 | GA since 2026-11-05; no shutdown date announced | GA since 2025-11-17; retirement "May 4, 2027 or later" | **Shut down 2026-09-24** |
| Reachable with Basar's stored key | Yes, if the key's project is on a paid tier | No (Google Cloud project auth; express-mode support for Veo undocumented) | No |
| Clip length | 3–15 s, whole seconds, default 10 s. 3–10 s when using first+last frame | 4, 6 or 8 s (8 s only for reference-image-to-video) | Historical only |
| Resolution | 360p, 720p (default), 1080p (upscaled), 4k (upscaled) | 720p, 1080p, 4K (4K on 3.1 only, not Fast) | Historical only |
| Aspect ratio | 16:9 (default), 9:16 | 16:9, 9:16 | Historical only |
| Frame rate | 24 fps | 24 fps | — |
| Start frame (image-to-video) | Yes. One image plus prompt; "the model will decide how to use the image". `video_config.task: "image_to_video"` forces the mode | Yes | — |
| First + last frame | Yes, 3–10 s | Yes | — |
| Reference images (logo/product) | Up to 6 per request (max 3 per character, 2 characters). Products and logos aren't mentioned | "Asset images" on 3.1 and Fast, not on Lite | — |
| Native sound | Yes, always: "synchronized video and native audio". Audio is steered by prompt. No audio inputs. English "fully supported"; other languages "have not been evaluated" | Yes | — |
| Edit / extend | Multi-turn edit via `previous_interaction_id`; extend 3–10 s per turn, up to 30 s total | Extend supported | — |
| Call shape | `POST /v1beta/interactions`. Synchronous by default; `background: true` for async | `predictLongRunning` operation (Agent Platform) | — |
| Webhooks | Yes (preview): `interaction.completed` / `interaction.failed` / `video.generated` | Not researched | — |
| Typical time to finish | Not published ("vary based on duration, resolution, and current API load") | Not on the GA page; the retired Gemini API Veo page said 11 s to 6 min at peak | — |
| Rate limits | Free: not supported. Tier 1: 8 RPM / 40 RPD. Tier 2: 16 / 200. Tier 3: 40 / 2,000. Per project | Not researched beyond the model page | — |
| Price (paid tier) | About $0.023/s at 360p, $0.07/s at 720p, $0.104/s at 1080p, $0.209/s at 4K | Not researched | — |
| Output kept by provider | Interaction (with video) stored 55 days on paid tier by default; Files API copies deleted after 48 h | — | — |
| Watermark | SynthID on all output | SynthID | — |

## Gemini Omni 1.2 Flash in detail

Primary sources: [Omni guide][g-omni], [model page][g-omni-model], [changelog 2026-11-05][g-changelog], [pricing][g-pricing], [rate limits][g-rl], [billing][g-billing], [background execution][g-bg], [webhooks][g-wh], [Files API][g-files], [create interaction reference][g-create].

### Model IDs and lifecycle
- `gemini-omni-1.2-flash`: stable/GA, released 2026-11-05, "No shutdown date announced". [deprecations][g-dep], [changelog][g-changelog]
- `gemini-omni-1.1-flash`: deprecated; since 2026-12-10, requests to it route to 1.2 at 1.2 prices. `gemini-omni-flash-preview`: shut down 2026-10-22. [deprecations][g-dep]
- The model went from preview (2026-06-30) to 1.1 (2026-08-27) to 1.2 (2026-11-05). That is three IDs in about five months.

### Request shape
- Endpoint: `POST https://generativelanguage.googleapis.com/v1beta/interactions` with the same Gemini API key (`?key=` or `x-goog-api-key`). [Omni guide][g-omni], [create interaction][g-create]
- `input` is a string, or a list of `{"type":"text"|"image"|"video", ...}` parts. Images go in as base64 `data` plus `mime_type` (the examples use `image/jpeg` and `image/png`), or as Files API URIs.
- `response_format`: `{"type":"video", "aspect_ratio":"16:9"|"9:16", "resolution":"360p"|"720p"|"1080p"|"4k", "duration":"3s".."15s", "delivery":"uri"}`. A set `duration` overrides any length named in the prompt. Over 15 s returns an invalid-argument error.
- `generation_config.video_config.task`: `text_to_video`, `image_to_video`, `reference_to_video`, `edit` or `extend`. Google says to try plain natural-language prompting first and use `task` only as a fallback, because it "adds strict constraints". Control tags like `<FIRST_FRAME>` are deprecated.
- Not supported: system instructions, temperature, `top_p`, stop sequences, negative prompts ("put your negatives in the regular prompt"), audio inputs or references, voice editing, provisioned throughput, YouTube URLs as input. [Omni limitations][g-omni]
- Default behaviour: Omni tends to make "a video with a few different shots" and build a narrative. A single unbroken scene has to be asked for in the prompt. [Omni prompt guide][g-omni]
- Text in video: the guide says Omni renders prompted on-screen text "correct and readable". [Omni prompt guide][g-omni]

### Output and delivery
- The output is MP4 (`video/mp4`) inside a `model_output` step of the interaction's `steps` array. REST callers read `steps`; `output_video` is SDK-only.
- Inline base64 is the default. For outputs over 4 MB ("&gt;720p when available"), set `delivery: "uri"`. That returns a `files/...` URI: poll `GET /v1beta/files/{id}` until `state` is `ACTIVE`, then download `files/{id}:download?alt=media`. Service-hosted URI delivery needs `store=true`, unless you write to your own `gcs_uri`.
- Known quirk (documented): `GET /v1beta/interactions/{id}` returns the video as inline base64 even if it was created with `delivery: "uri"`. The URI is only guaranteed in the creation response or the SSE stream.

### Async job model: job id, polling, restart, webhooks
- **Default is synchronous.** The guide's examples hold one HTTP request open until the video comes back. For speed it recommends `background=false`, `store=false`, `stream=false`. [Omni best practices][g-omni]
- **Background mode:** with `background: true`, the call returns an interaction `id` straight away with status `in_progress`. Poll `GET /interactions/{id}` (the docs' loop sleeps 5 s) until `completed`, `failed` or `cancelled` (`requires_action` also exists, for tools). Cancel with `POST /interactions/{id}/cancel`. `background=true` requires `store=true` and returns 400 otherwise. The doc's reason for background mode is that "standard HTTP requests typically close after 60 seconds". [background execution][g-bg]
  - The Omni guide never shows a `background: true` video example, and the background-execution page's supported-model list (text and agent models) doesn't name Omni. The Omni guide does treat `background` as a setting you can choose. **Confirm with one real call before relying on it.**
- **Picking a job up after a restart:** polling needs only the interaction `id` and a key on the same project. Stored interactions are kept for **55 days** on the paid tier (configurable to 7, 14, 28 or 55 days in AI Studio) and **1 day** on the free tier. The docs don't say "resume after client restart" in so many words, but nothing in the flow depends on the original connection. Streams can also be resumed with `GET /interactions/{id}?stream=true` and `last_event_id`. [background execution][g-bg]
- **Quota errors can arrive late:** in background mode, `create` can return 200 / `in_progress` and the interaction later turns `failed` with `RESOURCE_EXHAUSTED`. [background execution][g-bg]
- **Webhooks (preview):** static (project-level, registered via WebhookService, signed per Standard Webhooks) or dynamic (per request: `webhook_config.uris` plus `user_metadata`; requires `background: true`; signed Ed25519 with keys from a JWKS endpoint). Events: `interaction.completed` (`data.id`), `interaction.failed` (`id`, `error_code`, `error_message`), `interaction.cancelled`, and `video.generated` ("Video generation LRO completed", with `id`, `output_file_uri`, `file_name`). Payloads are thin: ids and pointers, not the video. Delivery is at-least-once (dedupe on the `webhook-id` header). Failed deliveries are retried for 24 h with backoff, and there is a 5-minute timestamp tolerance. [webhooks][g-wh]

### Time to finish
- Not published for Omni: "Video generation times vary based on duration, resolution, and current API load. Longer and higher-resolution videos take more time to generate." [Omni technical details][g-omni]
- For comparison only: the retired Gemini API Veo page gave 11 s minimum and 6 min maximum at peak. [Veo page][g-veo]
- Basar's current image path uses a 120 s provider timeout and marks a job stuck at 240 s (per map #17). Nothing in Google's docs says an Omni clip fits inside 120 s. Measure it.

### Rate limits and concurrency
- Free tier: Omni is "Not supported" (no free quota; pricing shows "Not available"). **A free-tier Gemini key cannot make videos.** [rate limits][g-rl], [pricing][g-pricing]
- Paid tiers, per project, not per key: Tier 1 is **8 RPM / 40 RPD**, Tier 2 is **16 RPM / 200 RPD**, Tier 3 is **40 RPM / 2,000 RPD**. RPD resets at midnight Pacific. No concurrent-job limit is published for Omni. [rate limits][g-rl]
- Spend-based limit per rolling 10 minutes: Tier 1 $10, Tier 2 $200, Tier 3 $200, returned as `429 RESOURCE_EXHAUSTED`. Monthly tier spend caps: Tier 1 $250, Tier 2 $2,000, Tier 3 $20k–$100k+. Owners can also set project spend caps in AI Studio. [rate limits][g-rl], [billing][g-billing]
- Tier rules: Tier 1 needs billing set up (prepay minimum, usually $5). Tier 2 needs $100 paid (+3 days on postpay). Tier 3 needs $1,000 paid (+30 days on postpay). [billing][g-billing]

### Price (paid tier)
- Input $1.50 per 1M tokens (text, image, video). Output $12.00 per 1M video tokens and $9.00 per 1M text tokens, thinking included. Video output is billed at 5,792 tokens per second at 720p. [model page][g-omni-model], [pricing][g-pricing]
- Google's per-second figures: 360p ≈ $0.023/s, 720p ≈ $0.07/s, 1080p ≈ $0.104/s, 4K ≈ $0.209/s. Its examples: 720p 10 s ≈ $0.70, 720p 15 s ≈ $1.04. Derived from those: 1080p 10 s ≈ $1.04, 1080p 15 s ≈ $1.56. [model page][g-omni-model]
- Derived: on Tier 1, the $10 per 10 min spend limit allows about 14 ten-second 720p clips per 10 minutes, below the 8 RPM ceiling over that window. The 40 RPD cap binds first over a day.
- Paid-tier content is not used to improve Google's products. Free-tier content is. [model page][g-omni-model]

### Access gating and regions
- Paid tier required (above). There is no OpenAI-style organization verification.
- The Gemini API only serves listed countries and territories. Egypt, Saudi Arabia, the UAE, Switzerland and others are on the list. For Colab, the instance's location decides, not the user's. [available regions][g-regions]
- Omni features limited in the **EEA, Switzerland and the UK**: no editing or extending of *uploaded* videos (model-generated videos are fine), and no uploading or editing images containing minors. [Omni limitations][g-omni]
- The old Veo `personGeneration` restriction for EU/UK/CH/MENA (`allow_adult` only) belonged to the retired Veo API. Omni has no `personGeneration` parameter. [Veo page][g-veo], [Omni guide][g-omni]

### Content policy
- "Omni applies content safety filters to both input prompts and generated video (which vary by region). Prompts that violate usage policies are blocked." [Omni technical details][g-omni]
- "Uploading and editing images containing certain recognizable people is not supported." Minors are limited in the EEA, CH and UK (above). [Omni limitations][g-omni]
- **Brands, logos, trademarks:** the Omni docs say nothing specific. The governing texts are the Gemini API terms and Google's Generative AI Prohibited Use Policy. Abuse monitoring keeps prompts and outputs for 55 days. [usage policies][g-usage]
- The Interactions API has a `safety_settings` field (categories: hate speech, dangerous content, harassment, sexually explicit, jailbreak; thresholds down to `off`). The docs don't say whether it applies to Omni video. [create interaction][g-create]
- The error shape for a blocked video is not documented on the Omni page. Capture it from a real call.
- Every output carries an invisible SynthID watermark.

### How long Google keeps the finished file
- Stored interaction: 55 days by default on the paid tier (configurable to 7, 14, 28 or 55), 1 day on the free tier. `GET /interactions/{id}` returns the video inline during that window. `DELETE /interactions/{id}` removes it early. [background execution][g-bg], [Omni guide][g-omni]
- Files API objects (where `delivery: "uri"` puts the video) "are automatically deleted after 48 hours". There is a 20 GB per-project store and a 2 GB per-file maximum. The Files page states the 48 h rule for files in general; it doesn't say whether URI-delivered video files are an exception. [Files API][g-files]
- `store=false` means nothing is kept to fetch later, and the clip can't be edited in later turns.

## OpenAI Sora 2 (historical, unreachable)

- Shut down 2026-09-24: Videos API, `sora-2`, `sora-2-pro`, `sora-2-2025-10-06`, `sora-2-2025-12-08`, `sora-2-pro-2025-10-06`. Notice date 2026-03-24, replacement "No one-to-one replacement". [OpenAI deprecations][oai-dep]
- The guide is kept "for historical reference" and says its cURL examples no longer work. [OpenAI video guide][oai-guide]
- OpenAI's current models page has no video-generation model. Its "Video understanding" guide covers video *input* only. [OpenAI models][oai-models]
- Consequence for a stored OpenAI Provider Key: any call to `/v1/videos` fails. No OpenAI model can make a Generation that is a video.
- Archived facts, in case OpenAI ships a successor with a similar shape: async `POST /v1/videos`, then poll `GET /videos/{id}` (`queued`, `in_progress`, `completed`, `failed`), then `GET /videos/{id}/content` (plus `thumbnail` and `spritesheet` variants). Webhooks `video.completed` and `video.failed`. `input_reference` was the first frame and had to match `size`; images with human faces were rejected. Download URLs lasted at most 1 hour. No real people, copyrighted characters or music; under-18-suitable content only. [OpenAI video guide][oai-guide]

## Open items a real call would settle

These are not in any doc. One paid-tier test key would answer them:
1. Does `gemini-omni-1.2-flash` accept `background: true` and `webhook_config`, and which event fires: `interaction.completed` or `video.generated`?
2. Wall-clock time for a 720p 8–10 s clip, and for 1080p.
3. The error or status shape when a prompt or a start-frame image is blocked by safety filters.
4. What a free-tier key gets back when it calls Omni (the error code to map to "this key has no video access").
5. How Omni treats a supplied image without `task`: as the literal first frame, or as a loose reference.

## Sources

All accessed 2026-12-20.

[oai-dep]: https://developers.openai.com/api/docs/deprecations
[oai-guide]: https://developers.openai.com/api/docs/guides/video-generation
[oai-models]: https://developers.openai.com/api/docs/models
[g-dep]: https://aistudio.google.com/docs/deprecations
[g-veo]: https://aistudio.google.com/docs/veo
[g-video]: https://aistudio.google.com/docs/video
[g-omni]: https://aistudio.google.com/docs/omni
[g-omni-model]: https://aistudio.google.com/docs/models/gemini-omni-flash
[g-changelog]: https://aistudio.google.com/docs/changelog#11-05-2026
[g-pricing]: https://aistudio.google.com/docs/pricing#gemini-omni-1.2-flash
[g-rl]: https://aistudio.google.com/docs/rate-limits#gemini-omni-flash-rate-limits
[g-billing]: https://aistudio.google.com/docs/billing
[g-bg]: https://aistudio.google.com/docs/background-execution
[g-wh]: https://aistudio.google.com/docs/webhooks
[g-files]: https://aistudio.google.com/docs/files
[g-create]: https://aistudio.google.com/api-reference/interactions-api/create-interaction
[g-regions]: https://aistudio.google.com/docs/available-regions
[g-usage]: https://aistudio.google.com/docs/usage-policies
[gcp-veo]: https://docs.cloud.google.com/gemini-enterprise-agent-platform/models/veo/3-1-generate
[gcp-express]: https://docs.cloud.google.com/gemini-enterprise-agent-platform/models/start/express-mode/overview

- OpenAI deprecations: https://developers.openai.com/api/docs/deprecations
- OpenAI video generation guide (archived): https://developers.openai.com/api/docs/guides/video-generation
- OpenAI models: https://developers.openai.com/api/docs/models
- Gemini API deprecations: https://aistudio.google.com/docs/deprecations
- Gemini API Veo page: https://aistudio.google.com/docs/veo
- Gemini API video overview: https://aistudio.google.com/docs/video
- Gemini Omni Flash guide: https://aistudio.google.com/docs/omni
- Gemini Omni Flash model page: https://aistudio.google.com/docs/models/gemini-omni-flash
- Gemini API changelog: https://aistudio.google.com/docs/changelog
- Gemini API pricing: https://aistudio.google.com/docs/pricing
- Gemini API rate limits: https://aistudio.google.com/docs/rate-limits
- Gemini API billing: https://aistudio.google.com/docs/billing
- Interactions API background execution: https://aistudio.google.com/docs/background-execution
- Gemini API webhooks: https://aistudio.google.com/docs/webhooks
- Gemini Files API: https://aistudio.google.com/docs/files
- Interactions API create reference: https://aistudio.google.com/api-reference/interactions-api/create-interaction
- Gemini API available regions: https://aistudio.google.com/docs/available-regions
- Gemini API usage policies: https://aistudio.google.com/docs/usage-policies
- Agent Platform Veo 3.1: https://docs.cloud.google.com/gemini-enterprise-agent-platform/models/veo/3-1-generate
- Agent Platform express mode: https://docs.cloud.google.com/gemini-enterprise-agent-platform/models/start/express-mode/overview
