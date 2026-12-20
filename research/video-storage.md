# Where do video files live, and what does that cost?

Research for [#20](https://github.com/Fetchrs/basarai/issues/20) on the map [#17 Video Generations for Brands](https://github.com/Fetchrs/basarai/issues/17). Facts and options only, no product decisions. Sources were read on 2026-12-20.

## Premise check: the named Providers have changed

The map assumes clips come from OpenAI Sora or Google Veo. As of December 2026, the first-party docs say:

- **OpenAI Sora is gone from the API.** The Sora 2 models and the Videos API shut down on September 24, 2026, with "no one-to-one replacement" ([Sora guide banner](https://developers.openai.com/api/docs/guides/video-generation); [deprecations table](https://developers.openai.com/api/docs/deprecations), rows for `Videos API`, `sora-2`, `sora-2-pro`, announced 2026-03-24).
- **Veo 3.1 Preview is gone from the Gemini API** (AI Studio keys). It shut down on October 22, 2026. Google points to **Gemini Omni Flash** (`gemini-omni-1.2-flash`) in the Gemini API, or to the GA Veo models on Google Cloud's Gemini Enterprise Agent Platform ([Gemini API video page](https://ai.google.dev/gemini-api/docs/video)).
- **Gemini Omni Flash** makes 3 to 15 s clips (10 s by default) with native audio, at 360p, 720p (the default) or 1080p, where 1080p is upscaled ([Omni docs](https://aistudio.google.com/docs/omni.md), "Output resolution" and duration sections).
- **Veo 3.1 GA on Google Cloud** (`veo-3.1-generate-001`, `-fast-`, `-lite-`) makes 4, 6 or 8 s clips at 24 fps as `video/mp4`, at 720p or 1080p, plus 4K on the full model. It runs in `us-central1` and is retired no earlier than May 4, 2027 ([Veo 3.1 model page](https://docs.cloud.google.com/gemini-enterprise-agent-platform/models/veo/3-1-generate)). It is a Google Cloud product, so it uses Cloud authentication, not a Gemini API key.

This matters for storage only through file size and retention, covered below. Which Provider and model v1 uses is a separate question for the map.

## How long each Provider keeps the file

| Provider / surface | How the clip is delivered | How long it can be fetched | Source |
| --- | --- | --- | --- |
| OpenAI Sora (retired) | `GET /videos/{id}/content` streamed the MP4 | "Download URLs are valid for a maximum of 1 hour after generation"; batch outputs 24 h | [Sora guide](https://developers.openai.com/api/docs/guides/video-generation), "Download the MP4" and Batch sections |
| Gemini Omni Flash, inline | base64 bytes in `interaction.output_video.data` | Only in that response | [Omni docs](https://aistudio.google.com/docs/omni.md), text-to-video examples |
| Gemini Omni Flash, `delivery: "uri"` | A Files API URI, polled until `ACTIVE`, then downloaded. The docs advise URI delivery for videos "larger than 4MB" | Files "are automatically deleted after 48 hours" | [Omni docs](https://aistudio.google.com/docs/omni.md), "Retrieving videos with an URI"; [Files API](https://aistudio.google.com/docs/files.md) |
| Gemini Interactions records | The stored Interaction object | 55 days on the paid tier, 1 day on the free tier. The docs don't say the video bytes stay fetchable through it | [Interactions overview](https://aistudio.google.com/docs/interactions-overview.md), "Data storage and retention" |
| Veo 3.1 on Google Cloud | base64 bytes in the response, or written to a Cloud Storage bucket the caller owns (`storageUri` / `gcs_uri`) | Inline: only in that response. GCS: until the bucket owner deletes it. Stored or async interactions are kept "up to 7 days" | [Veo text-to-video](https://docs.cloud.google.com/gemini/platform/models/video/generate-videos-from-text.md) |

**Linking instead of copying doesn't work on any surface.** The links last 1 hour (Sora, historical) or 48 hours (Gemini Files), or there is no link at all (inline bytes). The one durable option, Veo writing into a GCS bucket, needs a bucket owned by the caller. That is the Brand's Google Cloud project, not Basar's. So every surface needs Basar to copy the bytes into its own storage when the job finishes. Images already work that way: the backend downloads the Provider's result and uploads it to Storage (`_store_image` in `backend/app/services/generations.py`).

## Typical MP4 sizes

No Provider publishes bitrates. The estimates below use YouTube's recommended H.264 upload bitrates as a stand-in for a clean 24 to 30 fps encode: 5 Mbps at 720p, 8 Mbps at 1080p, 35 to 45 Mbps at 4K, plus up to 384 kbps of stereo audio ([YouTube encoding settings](https://support.google.com/youtube/answer/1722171)). The formula is size in MB = (video Mbps + 0.384) × seconds / 8.

| Resolution | 4 s | 8 s | 10 s | 12 s | 15 s |
| --- | --- | --- | --- | --- | --- |
| 720p (~5.4 Mbps) | 2.7 MB | 5.4 MB | 6.7 MB | 8.1 MB | 10 MB |
| 1080p (~8.4 Mbps) | 4.2 MB | 8.4 MB | 10.5 MB | 12.6 MB | 15.7 MB |
| 4K (~40 Mbps, Veo GA only) | 20 MB | 40 MB | n/a | n/a | n/a |

One real data point: Google's own sample Omni clips linked from the docs are 5,680,995 bytes (`omni_misty_mountains_1080p.mp4`) and 5,438,374 bytes (`omni_keyframe_interpolation.mp4`), read from the `Content-Length` of a HEAD request. Their durations weren't measured. They sit inside the 720p to 1080p range above, which suggests real outputs can run below YouTube-grade bitrates.

**Planning figure:** at most about 13 MB per clip for v1 (≤12 s, ≤1080p), and about 16 MB if 15 s Omni clips are allowed. Today's PNGs are capped at 5 MB.

## Supabase Storage limits and prices (December 2026)

| | Free | Pro ($25/mo) | Source |
| --- | --- | --- | --- |
| Max file size (global limit, set in dashboard Storage Settings) | 50 MB | up to 500 GB | [File limits](https://supabase.com/docs/guides/storage/uploads/file-limits) |
| File storage included | 1 GB | 100 GB, then $0.0213 per GB | [Pricing](https://supabase.com/pricing) |
| Uncached egress included | 5 GB | 250 GB, then $0.09 per GB | [Egress](https://supabase.com/docs/guides/platform/manage-your-usage/egress) |
| Cached egress (CDN hits) included | 5 GB | 250 GB, then $0.03 per GB | same |
| CDN | Basic CDN | Smart CDN | [Pricing](https://supabase.com/pricing) |
| Over quota | Grace period, then restrictions (Fair Use Policy) | Spend cap on by default, which behaves like Free; with the cap off, you pay overage | [Egress, "Exceeding Quotas"](https://supabase.com/docs/guides/platform/manage-your-usage/egress) |
| Other | Paused after 1 week of inactivity | | [Pricing](https://supabase.com/pricing) |

What counts as egress: any bytes Storage sends to a client, including SDK downloads from the backend ([Egress](https://supabase.com/docs/guides/platform/manage-your-usage/egress), "Storage Egress"). Uploads into Storage aren't egress. The uncached and cached egress quotas are counted and priced separately.

### What that means per clip (using the 12.6 MB, 12 s, 1080p figure)

- **Storage:** Free holds about 80 clips (1 GB), or about 185 at 720p 8 s (5.4 MB). Pro holds about 7,900 clips (100 GB). Beyond that, each clip costs about $0.00027 per month.
- **Egress per full play or download:** 12.6 MB. Pro's 250 GB of uncached egress covers about 19,800 full plays a month, and the 250 GB of cached egress covers about as many again. Past quota, a play costs about $0.0011 uncached or $0.0004 cached. Free's 5 GB + 5 GB covers about 400 + 400 plays a month.
- **Download button:** `frontend/lib/download.ts` fetches the whole public URL into a blob. A download after a play is a second full transfer, unless the browser cache serves it. Uploads get a default `cache-control` of `3600` from `storage3` (`storage3/constants.py`), so the browser cache lasts an hour.
- **Playback** uses HTTP Range requests. Supabase Storage forwards `Range` to the backend and answers `206` ([supabase/storage#322](https://github.com/supabase/storage/issues/322), fixed by [#358](https://github.com/supabase/storage/issues/358)), so seeking works. A viewer who stops early may pull less than the full file, though browsers often buffer ahead.
- **Backend reads count too.** `read_image` downloads the stored object for MCP previews, and that is Storage egress.

### Caching: public vs private

- A public bucket caches one copy per object for all viewers. A private bucket checks authorization per user, so the next user still gets a cache miss ([CDN fundamentals](https://supabase.com/docs/guides/storage/cdn/fundamentals.md)).
- Signed URLs are cached per token. A fresh signed URL on every response means every play reaches the origin, so all of it is billed as uncached egress ([Smart CDN](https://supabase.com/docs/guides/storage/cdn/smart-cdn.md), "Signed URLs and CDN caching").
- On Pro, Smart CDN invalidates the cache within about 60 s when an object is deleted ([Smart CDN](https://supabase.com/docs/guides/storage/cdn/smart-cdn.md)).

## Which Supabase plan this project is on

The repo doesn't say. `supabase/config.toml` configures only the local CLI stack; its `[storage] file_size_limit = "52428800"` (50 MB) is the local default, not the hosted project's setting. `backend/.env.example` and `README.md` only say "a Supabase project". No secrets were read. The plan and the hosted global file-size limit are on the dashboard's billing page and Storage Settings page.

## What the current bucket and upload code would need to change

Current state:

- `00009_create_storage_bucket.sql` creates one public bucket, `brand-assets`, with `file_size_limit = 5242880` (5 MB).
- `00011_remove_svg_from_storage_bucket.sql` narrows `allowed_mime_types` to PNG, JPEG and WebP.
- The bucket holds Logos (`brands/{id}/logo...`) and Generation images (`brands/{id}/generations/{generation_id}.png`).
- Storage RLS policies are keyed on `bucket_id = 'brand-assets'` and a brand-folder owner check. The backend uses the secret key (`get_service_client`), so those policies don't gate its writes.

Storage rejects uploads over a bucket's `file_size_limit` or outside its `allowed_mime_types` ([Creating buckets, restricting uploads](https://supabase.com/docs/guides/storage/buckets/creating-buckets#restricting-uploads)). As configured today, an MP4 upload fails on both counts.

### Option A: reuse `brand-assets`

- Add `video/mp4` to `allowed_mime_types`.
- Raise `file_size_limit` to cover the largest clip, for example 20 to 50 MB. The Free plan caps this at 50 MB.
- Logos keep their 5 MB check in the backend (`routers/brands.py` rejects larger Logos itself), so raising the bucket limit doesn't loosen Logo uploads made through the API.
- Nothing else changes: `public_url()`, the CDN behavior and the delete path all stay as they are.

### Option B: a separate public bucket for clips

- For example, a `generation-videos` bucket with `video/mp4` only and its own size limit.
- The image bucket keeps its tight limit.
- Needs a new migration and a second bucket setting next to `STORAGE_BUCKET`.
- `public_url(path)` in `backend/app/core/supabase.py` hard-codes `settings.STORAGE_BUCKET`, so it would need a bucket argument.
- `frontend/next.config.mjs` already allows any path under `/storage/v1/object/public/**`, though that only matters for `next/image`, not for `<video>`.

### Option C: a private bucket with signed URLs

- Clip URLs would no longer be guessable.
- It costs cache hits (see above), means generating URLs on every API and MCP response, and gives Agents links that expire.
- The images live in a public bucket today, so this would be a departure from the current model.

Not researched: hosting outside Supabase, such as R2, Bunny or Mux.

### Code that assumes PNG today (any option)

- `_store_image` hard-codes the `.png` path and `content-type: image/png`.
- `resize_to_preset` and `apply_watermark` are image operations.
- The `generations.image_path` / `image_url` naming assumes an image.
- `build_download_filename` ends in `.png` (`backend/app/services/presets.py`).
- The MCP preview (`read_image` → `shrink_to_fit`) expects image bytes.

### Upload mechanics for about 5 to 16 MB

- Supabase says standard uploads "suit files up to 6 MB" and recommends resumable (TUS) uploads above that. A standard upload still accepts up to 5 GB, or the project limit if lower ([Standard uploads](https://supabase.com/docs/guides/storage/uploads/standard-uploads.md)).
- The Python `storage3` client (2.28.0, checked locally) has no resumable or TUS support, so the backend would send each clip as a single standard upload of up to about 16 MB.
- `get_service_client` sets `storage_client_timeout=30`. A 16 MB upload inside 30 s needs about 4.3 Mbps of sustained upload bandwidth from the backend host to Supabase.
- The backend holds the whole clip in memory, as it does for images today. With inline Provider delivery, the base64 body is about a third larger than the MP4.

## Sources

- Supabase: [File limits](https://supabase.com/docs/guides/storage/uploads/file-limits), [Pricing](https://supabase.com/pricing), [Egress](https://supabase.com/docs/guides/platform/manage-your-usage/egress), [Standard uploads](https://supabase.com/docs/guides/storage/uploads/standard-uploads), [CDN fundamentals](https://supabase.com/docs/guides/storage/cdn/fundamentals), [Smart CDN](https://supabase.com/docs/guides/storage/cdn/smart-cdn), [Storage optimizations](https://supabase.com/docs/guides/storage/production/scaling), [Range support: supabase/storage#322](https://github.com/supabase/storage/issues/322)
- OpenAI: [Video generation with Sora (retired)](https://developers.openai.com/api/docs/guides/video-generation), [Deprecations](https://developers.openai.com/api/docs/deprecations)
- Google: [Gemini API video](https://ai.google.dev/gemini-api/docs/video), [Gemini Omni Flash](https://aistudio.google.com/docs/omni.md), [Files API](https://aistudio.google.com/docs/files.md), [Interactions retention](https://aistudio.google.com/docs/interactions-overview.md), [Veo 3.1 on Google Cloud](https://docs.cloud.google.com/gemini-enterprise-agent-platform/models/veo/3-1-generate), [Veo text-to-video output options](https://docs.cloud.google.com/gemini/platform/models/video/generate-videos-from-text.md)
- Bitrate reference: [YouTube recommended upload encoding settings](https://support.google.com/youtube/answer/1722171)
- Repo: `supabase/migrations/00009_create_storage_bucket.sql`, `supabase/migrations/00011_remove_svg_from_storage_bucket.sql`, `supabase/config.toml`, `backend/app/core/supabase.py`, `backend/app/services/generations.py`, `backend/app/services/presets.py`, `backend/app/routers/brands.py`, `frontend/lib/download.ts`, `frontend/next.config.mjs`
