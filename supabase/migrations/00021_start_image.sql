-- A video can begin from one of the Brand's images. Its pending row carries that image's
-- id and the warnings about it, such as the crop of an image in another shape.

-- Dropped rather than overloaded: with two versions PostgREST could not tell which
-- one a call means. The new parameters have defaults, so a backend from before this
-- migration keeps starting Generations.
DROP FUNCTION public.insert_pending_generation(
  uuid, uuid, text, provider_t, text, platform_preset_t, int, int, logo_mode_t, int, timestamptz,
  generation_kind_t, int, numeric, timestamptz
);

-- As in 00020: inserts a pending Generation for p_brand_id and returns it, unless the
-- Brand's owner already has p_limit Generations in progress; then it inserts nothing
-- and returns no row. Images created before p_stuck_before do not count, nor do videos
-- sent to the Provider (or, when not sent yet, created) before p_video_expired_before.
-- The caller checks that the Start Image is a succeeded image of the same Brand.
CREATE FUNCTION public.insert_pending_generation(
  p_id uuid,
  p_brand_id uuid,
  p_prompt text,
  p_provider provider_t,
  p_model text,
  p_platform_preset platform_preset_t,
  p_width int,
  p_height int,
  p_logo_mode logo_mode_t,
  p_limit int,
  p_stuck_before timestamptz,
  p_kind generation_kind_t DEFAULT 'image',
  p_length_seconds int DEFAULT NULL,
  p_cost_estimate_usd numeric DEFAULT NULL,
  p_video_expired_before timestamptz DEFAULT NULL,
  p_start_image_generation_id uuid DEFAULT NULL,
  p_warnings text[] DEFAULT '{}'
)
RETURNS SETOF generations
LANGUAGE plpgsql
SET search_path = public
AS $$
DECLARE
  v_owner uuid;
  v_in_progress int;
BEGIN
  SELECT owner_user_id INTO v_owner FROM brands WHERE id = p_brand_id;
  IF v_owner IS NULL THEN
    RAISE EXCEPTION 'brand % not found', p_brand_id USING ERRCODE = 'no_data_found';
  END IF;

  -- Held until the calling transaction ends, so the next start for this owner
  -- counts after this insert is committed.
  PERFORM pg_advisory_xact_lock(hashtextextended('generation_cap:' || v_owner::text, 0));

  SELECT count(*) INTO v_in_progress
  FROM generations g
  JOIN brands b ON b.id = g.brand_id
  WHERE b.owner_user_id = v_owner
    AND g.status IN ('pending', 'processing')
    AND CASE g.kind
      WHEN 'image' THEN g.created_at >= p_stuck_before
      WHEN 'video' THEN
        COALESCE(g.sent_at, g.created_at) >= COALESCE(p_video_expired_before, p_stuck_before)
    END;

  IF v_in_progress >= p_limit THEN
    RETURN;
  END IF;

  RETURN QUERY
  INSERT INTO generations (
    id, brand_id, kind, prompt, provider, model, platform_preset, width, height, logo_mode,
    length_seconds, cost_estimate_usd, start_image_generation_id, warnings, status
  )
  VALUES (
    p_id, p_brand_id, p_kind, p_prompt, p_provider, p_model, p_platform_preset, p_width,
    p_height, p_logo_mode, p_length_seconds, p_cost_estimate_usd, p_start_image_generation_id,
    p_warnings, 'pending'
  )
  RETURNING *;
END;
$$;

REVOKE EXECUTE ON FUNCTION public.insert_pending_generation(
  uuid, uuid, text, provider_t, text, platform_preset_t, int, int, logo_mode_t, int, timestamptz,
  generation_kind_t, int, numeric, timestamptz, uuid, text[]
) FROM public, anon, authenticated;
GRANT EXECUTE ON FUNCTION public.insert_pending_generation(
  uuid, uuid, text, provider_t, text, platform_preset_t, int, int, logo_mode_t, int, timestamptz,
  generation_kind_t, int, numeric, timestamptz, uuid, text[]
) TO service_role;
