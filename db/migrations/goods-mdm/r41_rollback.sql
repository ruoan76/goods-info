-- R41 回滚脚本
BEGIN;
UPDATE mdm_goods g SET
  status = sn.status,
  version = g.version - 1,
  updated_at = now()::text
FROM gov_r41_snapshot sn
WHERE g.barcode = sn.barcode;
DELETE FROM mdm_goods_history WHERE batch_id = 'R41_VOID_INVALID_20261128';
UPDATE sys_gov_batch SET status='ROLLED_BACK', finished_at=now()::text,
  remark = remark || ' [回滚]' WHERE batch_id='R41_VOID_INVALID_20261128';
COMMIT;
