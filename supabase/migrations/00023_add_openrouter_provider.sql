-- OpenRouter is the third Provider, for images only. On its own in this file, because
-- Postgres can't use a new enum value in the transaction that adds it.
ALTER TYPE provider_t ADD VALUE IF NOT EXISTS 'openrouter';
