-- R46 迁移: 物理删除全部已作废商品 (status='VOIDED')
-- 前置核查 (2026-11-30): VOIDED 共 1,129,250 条, 集合级校验 100% 有快照覆盖 --
--   gov_r41_snapshot 14 / gov_r42_snapshot 199,336 / gov_dq_void_snapshot 929,933
--   (含用户 2026-11-29 19:37 自助执行 DQ-name_lowquality-20261129193734, 929,757 条, SUCCESS)
-- 留痕策略: 各作废快照表已含 barcode/名称/原因 全量留档, 可回溯重灌;
--           mdm_goods_history 的作废 history 记录保留 (审计链不断)
BEGIN;

-- 安全校验: 所有 VOIDED 必须有快照覆盖, 否则中断
DO $$
DECLARE n_void int; n_uncovered int;
BEGIN
  SELECT count(*) INTO n_void FROM mdm_goods WHERE status='VOIDED';
  SELECT count(*) INTO n_uncovered FROM mdm_goods g
   WHERE g.status='VOIDED'
     AND NOT EXISTS (SELECT 1 FROM gov_r42_snapshot s WHERE s.barcode=g.barcode)
     AND NOT EXISTS (SELECT 1 FROM gov_r41_snapshot s41 WHERE s41.barcode=g.barcode)
     AND NOT EXISTS (SELECT 1 FROM gov_dq_void_snapshot d WHERE d.barcode=g.barcode);
  IF n_uncovered > 0 THEN
    RAISE EXCEPTION '有 % 条 VOIDED 无快照覆盖, 禁止删除', n_uncovered;
  END IF;
  IF n_void < 100000 THEN
    RAISE EXCEPTION 'VOIDED 数量异常(%), 疑似误判, 禁止删除', n_void;
  END IF;
  RAISE NOTICE '待删除 VOIDED: % 条, 快照覆盖完整', n_void;
END $$;

INSERT INTO sys_gov_batch (batch_id, batch_type, rule_version, input_rows, started_at, status)
SELECT 'R46_PURGE_VOIDED_20261130', 'DATA_FIX', 'R46_PURGE_VOIDED_v1',
       count(*), now()::text, 'RUNNING'
FROM mdm_goods WHERE status='VOIDED';

DELETE FROM mdm_goods WHERE status='VOIDED';

UPDATE sys_gov_batch SET
  finished_at = now()::text,
  valid_rows = (SELECT count(*) FROM mdm_goods_history
                WHERE field_name='status' AND new_value='VOIDED'
                  AND batch_id IN ('R41_VOID_INVALID_20261128','R42_VOID_SELFCODE_20261129')
                   OR rule_code LIKE 'DQ_VOID(%'),
  output_rows = (SELECT count(*) FROM mdm_goods_history
                 WHERE field_name='status' AND new_value='VOIDED'),
  excluded_rows = 0,
  status = 'SUCCESS',
  remark = '物理删除全部已作废商品1,129,250条(100%有快照覆盖: r41=14/r42=199336/dq=929933)。history审计记录保留。'
WHERE batch_id = 'R46_PURGE_VOIDED_20261130';

-- 试跑核对无误, 正式提交 (2026-11-30)
COMMIT;
