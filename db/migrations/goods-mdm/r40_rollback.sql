-- R40 回滚脚本（整批可逆）
BEGIN;
DELETE FROM mdm_goods WHERE governance_batch = 'R40_IMPORT_JNYT_20261127';
UPDATE mdm_goods g SET
  goods_name = sn.old_name,
  usage_frequency = sn.old_usage_frequency,
  usage_qty = sn.old_usage_qty,
  version = g.version - 1,
  updated_at = now()::text
FROM gov_r40_snapshot sn
WHERE sn.action='A' AND g.barcode = sn.barcode;
DELETE FROM mdm_goods_history WHERE batch_id = 'R40_IMPORT_JNYT_20261127';
UPDATE sys_gov_batch SET status='ROLLED_BACK', finished_at=now()::text,
  remark = remark || ' [回滚]' WHERE batch_id='R40_IMPORT_JNYT_20261127';
COMMIT;
