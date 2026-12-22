-- A Generation is now an image or a video. This adds the columns, Platform Presets
-- and checks video Generations need; existing Generations read as images.

CREATE TYPE generation_kind_t AS ENUM ('image', 'video');

-- tiktok_video is in the enum since 00001. The image Stories already use
-- instagram_story and facebook_story, so the video ones end in _video.
ALTER TYPE platform_preset_t ADD VALUE IF NOT EXISTS 'instagram_reel';
ALTER TYPE platform_preset_t ADD VALUE IF NOT EXISTS 'instagram_story_video';
ALTER TYPE platform_preset_t ADD VALUE IF NOT EXISTS 'tiktok_video';
ALTER TYPE platform_preset_t ADD VALUE IF NOT EXISTS 'youtube_short';
ALTER TYPE platform_preset_t ADD VALUE IF NOT EXISTS 'facebook_story_video';
ALTER TYPE platform_preset_t ADD VALUE IF NOT EXISTS 'youtube_video';
ALTER TYPE platform_preset_t ADD VALUE IF NOT EXISTS 'facebook_video';
ALTER TYPE platform_preset_t ADD VALUE IF NOT EXISTS 'linkedin_video';
ALTER TYPE platform_preset_t ADD VALUE IF NOT EXISTS 'x_video';

ALTER TABLE generations
  ADD COLUMN kind generation_kind_t NOT NULL DEFAULT 'image',
  ADD COLUMN length_seconds INT,
  -- No foreign key: the id outlives the Start Image, so the video can say that the
  -- image it was made from has since been deleted.
  ADD COLUMN start_image_generation_id UUID,
  ADD COLUMN cost_estimate_usd NUMERIC(6, 2),
  ADD COLUMN warnings TEXT[] NOT NULL DEFAULT '{}',
  ADD COLUMN video_path TEXT,
  ADD COLUMN poster_path TEXT,
  ADD COLUMN sent_at TIMESTAMPTZ;

ALTER TABLE generations
  -- Compared as text because Postgres refuses to use an enum value in the same
  -- transaction that added it.
  ADD CONSTRAINT chk_generations_preset_kind
    CHECK (
      (kind = 'video') = (platform_preset::text IN (
        'instagram_reel',
        'instagram_story_video',
        'tiktok_video',
        'youtube_short',
        'facebook_story_video',
        'youtube_video',
        'facebook_video',
        'linkedin_video',
        'x_video'
      ))
    ),
  ADD CONSTRAINT chk_generations_kind_fields
    CHECK (
      CASE kind
        WHEN 'image' THEN
          length_seconds IS NULL AND
          start_image_generation_id IS NULL AND
          cost_estimate_usd IS NULL AND
          video_path IS NULL AND
          poster_path IS NULL
        WHEN 'video' THEN
          length_seconds IS NOT NULL AND length_seconds > 0 AND
          cost_estimate_usd IS NOT NULL AND cost_estimate_usd >= 0 AND
          image_path IS NULL
      END
    );

-- The status checks from 00006 knew only image_path: a succeeded video has its clip
-- and first frame stored instead, and an unfinished or failed one has neither.
ALTER TABLE generations
  DROP CONSTRAINT chk_generations_status_succeeded,
  DROP CONSTRAINT chk_generations_status_failed,
  DROP CONSTRAINT chk_generations_status_pending_processing,
  ADD CONSTRAINT chk_generations_status_succeeded
    CHECK (
      status != 'succeeded' OR (
        CASE kind
          WHEN 'image' THEN image_path IS NOT NULL
          WHEN 'video' THEN video_path IS NOT NULL AND poster_path IS NOT NULL
        END AND
        error_code IS NULL AND
        error_message IS NULL AND
        completed_at IS NOT NULL
      )
    ),
  ADD CONSTRAINT chk_generations_status_failed
    CHECK (
      status != 'failed' OR (
        image_path IS NULL AND
        video_path IS NULL AND
        poster_path IS NULL AND
        error_code IS NOT NULL AND
        completed_at IS NOT NULL
      )
    ),
  ADD CONSTRAINT chk_generations_status_pending_processing
    CHECK (
      status NOT IN ('pending', 'processing') OR (
        image_path IS NULL AND
        video_path IS NULL AND
        poster_path IS NULL AND
        error_code IS NULL AND
        error_message IS NULL AND
        completed_at IS NULL
      )
    );

ALTER TABLE provider_keys ADD COLUMN no_video_access_at TIMESTAMPTZ;

COMMENT ON TABLE generations IS 'Image and video generation requests and outcomes';
COMMENT ON COLUMN generations.kind IS 'Whether this Generation makes an image or a video';
COMMENT ON COLUMN generations.length_seconds IS 'Video length in seconds; null for images';
COMMENT ON COLUMN generations.start_image_generation_id IS 'Image Generation the video begins from; null when made from the prompt alone, and may name a deleted Generation';
COMMENT ON COLUMN generations.cost_estimate_usd IS 'Expected cost of the video on the User''s own Provider bill; null for images';
COMMENT ON COLUMN generations.warnings IS 'Things the User should know about the result, such as a cropped Start Image';
COMMENT ON COLUMN generations.video_path IS 'Storage path to the finished MP4';
COMMENT ON COLUMN generations.poster_path IS 'Storage path to the first-frame JPEG of the MP4';
COMMENT ON COLUMN generations.sent_at IS 'When the request went to the Provider';
COMMENT ON COLUMN provider_keys.no_video_access_at IS 'When Basar learnt that this key cannot make videos; null when it can or is untried';
