-- The 2026-11-30 02:30 backup restored on PostgreSQL 14 contains 1,129,250
-- VOIDED products and no R46 ledger row. R46 recorded that exact target count.
BEGIN;
SET LOCAL lock_timeout = '5s';
DO $reconcile$
DECLARE
    prior public.sys_gov_batch%ROWTYPE;
BEGIN
    SELECT * INTO STRICT prior FROM public.sys_gov_batch
    WHERE batch_id = 'R46_PURGE_VOIDED_20261130' FOR UPDATE;

    IF (prior.rule_version, prior.status, prior.input_rows)
         IS DISTINCT FROM ('R46_PURGE_VOIDED_v1', 'SUCCESS', 1129250) THEN
        RAISE EXCEPTION 'R46 batch identity or input count differs from the restored backup';
    END IF;
    IF (prior.valid_rows, prior.output_rows) IS NOT DISTINCT FROM (1129250, 1129250) THEN
        RETURN;
    END IF;
    IF (prior.valid_rows, prior.output_rows) IS DISTINCT FROM (1129283, 1129283) THEN
        RAISE EXCEPTION 'R46 ledger counts differ from the reviewed values';
    END IF;

    UPDATE public.sys_gov_batch SET valid_rows = prior.input_rows, output_rows = prior.input_rows
    WHERE batch_id = prior.batch_id;

    INSERT INTO public.sys_change_log
        (batch_id, entity_type, entity_key, action, operator, before_data, after_data)
    VALUES
        ('R46_RECONCILE_20261203', 'GOV_BATCH', prior.batch_id, 'RECONCILE_COUNTS', current_user,
         jsonb_build_object('valid_rows', prior.valid_rows, 'output_rows', prior.output_rows),
         jsonb_build_object('valid_rows', prior.input_rows, 'output_rows', prior.input_rows,
                            'evidence', 'goods_mdm_daily_20261130_023001.sql.gz'));
END
$reconcile$;
COMMIT;
