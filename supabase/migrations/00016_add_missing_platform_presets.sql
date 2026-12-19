-- The backend offers these Platform Presets, but the enum rejected them, so a
-- Generation using any of them failed on insert. The database-only values
-- (pinterest_pin, tiktok_video, snapchat_story) stay: Postgres can't easily drop
-- enum values, and the backend's list decides what is offered.
ALTER TYPE platform_preset_t ADD VALUE IF NOT EXISTS 'instagram_reel_cover';
ALTER TYPE platform_preset_t ADD VALUE IF NOT EXISTS 'facebook_cover';
ALTER TYPE platform_preset_t ADD VALUE IF NOT EXISTS 'tiktok_video_cover';
