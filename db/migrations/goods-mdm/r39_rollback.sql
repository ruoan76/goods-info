-- R39 回滚脚本（整批可逆）
-- 回滚迁移②: 删除本批新增 + 恢复存量 usage_* 与名称
BEGIN;
-- 1) 删除路线B新增
DELETE FROM mdm_goods WHERE governance_batch = 'R39_IMPORT_USAGE_20261127';
-- 2) 恢复路线A: 名称回旧值 + usage_* 清空 + version 回退
UPDATE mdm_goods g SET
  goods_name = sn.old_name,
  usage_frequency = 'UNKNOWN',
  usage_qty = NULL,
  usage_customer_count = NULL,
  usage_stats_date = NULL,
  version = g.version - 1,
  updated_at = now()::text
FROM gov_r39_snapshot sn
WHERE sn.action='A' AND g.barcode = sn.barcode;
-- 3) 清 history
DELETE FROM mdm_goods_history WHERE batch_id = 'R39_IMPORT_USAGE_20261127';
-- 4) 台账标记
UPDATE sys_gov_batch SET status='ROLLED_BACK', finished_at=now()::text,
  remark = remark || ' [回滚]' WHERE batch_id='R39_IMPORT_USAGE_20261127';
COMMIT;
-- 回滚迁移①(如需完全撤销): ALTER TABLE mdm_goods DROP COLUMN usage_frequency, DROP COLUMN usage_qty, DROP COLUMN usage_customer_count, DROP COLUMN usage_stats_date;
