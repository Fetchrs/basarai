-- Every Generation is an image or a video. This adds the columns and Platform
-- Presets a video needs; existing Generations are images and don't change.

CREATE TYPE generation_kind_t AS ENUM ('image', 'video');

-- The ninth video preset, tiktok_video, has been in the enum since 00001.
ALTER TYPE platform_preset_t ADD VALUE IF NOT EXISTS 'instagram_reel';
ALTER TYPE platform_preset_t ADD VALUE IF NOT EXISTS 'instagram_story_video';
ALTER TYPE platform_preset_t ADD VALUE IF NOT EXISTS 'youtube_short';
ALTER TYPE platform_preset_t ADD VALUE IF NOT EXISTS 'facebook_story_video';
ALTER TYPE platform_preset_t ADD VALUE IF NOT EXISTS 'youtube_video';
ALTER TYPE platform_preset_t ADD VALUE IF NOT EXISTS 'facebook_video';
ALTER TYPE platform_preset_t ADD VALUE IF NOT EXISTS 'linkedin_video';
ALTER TYPE platform_preset_t ADD VALUE IF NOT EXISTS 'x_video';

ALTER TABLE generations
  ADD COLUMN kind generation_kind_t NOT NULL DEFAULT 'image',
  ADD COLUMN length_seconds INT,
  ADD COLUMN start_image_generation_id UUID,
  ADD COLUMN cost_estimate_usd NUMERIC(10, 4),
  ADD COLUMN warnings TEXT[] NOT NULL DEFAULT '{}',
  ADD COLUMN video_path TEXT,
  ADD COLUMN poster_path TEXT,
  ADD COLUMN sent_at TIMESTAMPTZ;

ALTER TABLE generations
  -- Compared as text: a transaction can't use enum values it has just added.
  ADD CONSTRAINT chk_generations_preset_kind
    CHECK ((kind = 'video') = (platform_preset::text IN (
      'instagram_reel',
      'instagram_story_video',
      'tiktok_video',
      'youtube_short',
      'facebook_story_video',
      'youtube_video',
      'facebook_video',
      'linkedin_video',
      'x_video'
    ))),
  ADD CONSTRAINT chk_generations_kind_columns
    CHECK (
      CASE kind
        WHEN 'image' THEN
          length_seconds IS NULL AND
          start_image_generation_id IS NULL AND
          cost_estimate_usd IS NULL AND
          video_path IS NULL AND
          poster_path IS NULL
        WHEN 'video' THEN
          length_seconds IS NOT NULL AND
          cost_estimate_usd IS NOT NULL AND
          image_path IS NULL
      END
    ),
  -- The status checks from 00006, which knew only image_path.
  DROP CONSTRAINT chk_generations_status_succeeded,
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
  DROP CONSTRAINT chk_generations_status_failed,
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
  DROP CONSTRAINT chk_generations_status_pending_processing,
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

ALTER TABLE provider_keys
  ADD COLUMN no_video_access_at TIMESTAMPTZ;

COMMENT ON TABLE generations IS 'Image and video generation requests and outcomes';
COMMENT ON COLUMN generations.kind IS 'Whether this makes an image or a video; must match the kind of platform_preset';
COMMENT ON COLUMN generations.length_seconds IS 'Clip length; null for images';
COMMENT ON COLUMN generations.start_image_generation_id IS 'Image generation the video begins from; null when made from the prompt alone. No foreign key, so the ID outlives a deleted image';
COMMENT ON COLUMN generations.cost_estimate_usd IS 'Expected cost on the user''s own provider bill; null for images';
COMMENT ON COLUMN generations.warnings IS 'Notes for the user about this generation';
COMMENT ON COLUMN generations.video_path IS 'Storage path to the generated MP4; null for images';
COMMENT ON COLUMN generations.poster_path IS 'Storage path to the video''s first frame as a JPEG; null for images';
COMMENT ON COLUMN generations.sent_at IS 'When the request was sent to the provider';
COMMENT ON COLUMN provider_keys.no_video_access_at IS 'When a video attempt showed this key has no video access; null if not known to lack it';
