-- The admin dashboard shows how videos are used: how many, what they cost Users, how
-- they fail and how long they take. New columns go last, because CREATE OR REPLACE VIEW
-- can only append; replacing also keeps the grants from 00014.
--
-- Every 30-day figure picks Generations by created_at, like generations_last_30d.

CREATE OR REPLACE VIEW admin_stats AS
SELECT
  (SELECT count(*) FROM profiles) AS total_accounts,
  (SELECT count(*) FROM brands) AS total_brands,
  (SELECT count(*) FROM generations) AS total_generations,
  (SELECT count(*) FROM generations WHERE status = 'pending') AS generations_pending,
  (SELECT count(*) FROM generations WHERE status = 'processing') AS generations_processing,
  (SELECT count(*) FROM generations WHERE status = 'succeeded') AS generations_succeeded,
  (SELECT count(*) FROM generations WHERE status = 'failed') AS generations_failed,
  (SELECT count(*) FROM generations WHERE provider = 'openai') AS generations_openai,
  (SELECT count(*) FROM generations WHERE provider = 'gemini') AS generations_gemini,
  (SELECT count(*) FROM generations WHERE created_at >= now() - interval '7 days') AS generations_last_7d,
  (SELECT count(*) FROM generations WHERE created_at >= now() - interval '30 days') AS generations_last_30d,
  (SELECT count(*) FROM brand_kits WHERE status = 'complete') AS brand_kits_complete,
  (SELECT count(*) FROM provider_keys WHERE is_active) AS active_provider_keys,
  (SELECT count(*) FROM generations WHERE kind = 'image') AS generations_image,
  (SELECT count(*) FROM generations WHERE kind = 'video') AS generations_video,
  -- By length and not in dollars, because the price per second lives in the backend.
  (
    SELECT COALESCE(
      jsonb_agg(
        jsonb_build_object('length_seconds', length_seconds, 'count', videos)
        ORDER BY length_seconds
      ),
      '[]'::jsonb
    )
    FROM (
      SELECT length_seconds, count(*) AS videos
      FROM generations
      WHERE kind = 'video'
        AND status = 'succeeded'
        AND created_at >= now() - interval '30 days'
      GROUP BY length_seconds
    ) AS lengths
  ) AS videos_succeeded_by_length_last_30d,
  -- The most common codes first.
  (
    SELECT COALESCE(
      jsonb_agg(
        jsonb_build_object('error_code', error_code, 'images', images, 'videos', videos)
        ORDER BY images + videos DESC, error_code
      ),
      '[]'::jsonb
    )
    FROM (
      SELECT
        error_code,
        count(*) FILTER (WHERE kind = 'image') AS images,
        count(*) FILTER (WHERE kind = 'video') AS videos
      FROM generations
      WHERE status = 'failed'
        AND created_at >= now() - interval '30 days'
      GROUP BY error_code
    ) AS failures
  ) AS failures_last_30d,
  durations.median AS video_seconds_median_last_30d,
  durations.p90 AS video_seconds_p90_last_30d,
  -- Active keys only: a replaced key keeps its marker but no longer blocks anyone.
  (
    SELECT count(*)
    FROM provider_keys
    WHERE provider = 'gemini'
      AND is_active
      AND no_video_access_at IS NOT NULL
  ) AS gemini_keys_without_video_access
FROM (
  -- Both are null when no video succeeded.
  SELECT
    percentile_cont(0.5) WITHIN GROUP (ORDER BY seconds) AS median,
    percentile_cont(0.9) WITHIN GROUP (ORDER BY seconds) AS p90
  FROM (
    SELECT extract(epoch FROM completed_at - sent_at)::double precision AS seconds
    FROM generations
    WHERE kind = 'video'
      AND status = 'succeeded'
      AND created_at >= now() - interval '30 days'
  ) AS succeeded_videos
) AS durations;

CREATE OR REPLACE VIEW admin_brand_overview AS
SELECT
  b.id,
  b.name,
  b.owner_user_id,
  p.full_name AS owner_full_name,
  COALESCE(bk.status::text, 'not_started') AS kit_status,
  (SELECT count(*) FROM generations g WHERE g.brand_id = b.id) AS generation_count,
  EXISTS (
    SELECT 1
    FROM provider_keys pk
    WHERE pk.brand_id = b.id
      AND pk.is_active
  ) AS has_active_key,
  b.created_at,
  (SELECT count(*) FROM generations g WHERE g.brand_id = b.id AND g.kind = 'video') AS video_count
FROM brands b
LEFT JOIN profiles p ON p.user_id = b.owner_user_id
LEFT JOIN brand_kits bk ON bk.brand_id = b.id;
