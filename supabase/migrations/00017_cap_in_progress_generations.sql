-- A User may have only a few Generations pending or processing at once, counted
-- across all of their Brands. Generations have no owner column, so the count joins
-- brands. The check and the insert happen in one function under a per-owner lock,
-- so a burst of parallel starts cannot all see room and all insert.

-- Keeps the in-progress count cheap: it reads only in-progress rows. The owner's
-- Brands come from idx_brands_owner_created.
CREATE INDEX IF NOT EXISTS idx_generations_in_progress_brand_created
  ON generations (brand_id, created_at)
  WHERE status IN ('pending', 'processing');

-- Inserts a pending Generation for p_brand_id and returns it, unless the Brand's
-- owner already has p_limit Generations in progress; then it inserts nothing and
-- returns no row. In-progress rows created before p_stuck_before are stuck (their
-- work died with the process) and do not count.
CREATE OR REPLACE FUNCTION public.insert_pending_generation(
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
  p_stuck_before timestamptz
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
    AND g.created_at >= p_stuck_before;

  IF v_in_progress >= p_limit THEN
    RETURN;
  END IF;

  RETURN QUERY
  INSERT INTO generations (
    id, brand_id, prompt, provider, model, platform_preset, width, height, logo_mode, status
  )
  VALUES (
    p_id, p_brand_id, p_prompt, p_provider, p_model, p_platform_preset, p_width, p_height,
    p_logo_mode, 'pending'
  )
  RETURNING *;
END;
$$;

REVOKE EXECUTE ON FUNCTION public.insert_pending_generation(
  uuid, uuid, text, provider_t, text, platform_preset_t, int, int, logo_mode_t, int, timestamptz
) FROM public, anon, authenticated;
GRANT EXECUTE ON FUNCTION public.insert_pending_generation(
  uuid, uuid, text, provider_t, text, platform_preset_t, int, int, logo_mode_t, int, timestamptz
) TO service_role;
