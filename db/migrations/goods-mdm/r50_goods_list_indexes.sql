-- Run with psql autocommit. Concurrent builds allow normal product writes.
SET lock_timeout = '5s';
CREATE EXTENSION IF NOT EXISTS pg_trgm;
CREATE INDEX CONCURRENTLY IF NOT EXISTS idx_goods_updated_barcode
    ON public.mdm_goods (updated_at DESC, barcode DESC);
CREATE INDEX CONCURRENTLY IF NOT EXISTS idx_goods_category_updated_barcode
    ON public.mdm_goods (category_id, updated_at DESC, barcode DESC);
CREATE INDEX CONCURRENTLY IF NOT EXISTS idx_goods_name_trgm
    ON public.mdm_goods USING gin (goods_name gin_trgm_ops);
CREATE INDEX CONCURRENTLY IF NOT EXISTS idx_goods_active_sale_pending
    ON public.mdm_goods (updated_at DESC, barcode DESC)
    WHERE status='ACTIVE' AND (outprice IS NULL OR outprice=0);
