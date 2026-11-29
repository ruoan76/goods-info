-- R41 迁移: 不合格商品作废（单事务）
-- 范围: 全零条码 2 条 (000000000000/00000000, GS1校验对全零无防御导致入库)
--       空白名称 12 条 (goods_name 为纯空格, GOV-20261122-01 初始批次遗留)
-- 动作: status -> VOIDED, 快照 + history + 台账
BEGIN;

INSERT INTO sys_gov_batch (batch_id, batch_type, rule_version, input_rows, started_at, status)
VALUES ('R41_VOID_INVALID_20261128', 'DATA_FIX', 'R41_VOID_INVALID_v1', 14, now()::text, 'RUNNING');

-- 快照（更新前状态）
CREATE TABLE gov_r41_snapshot AS
SELECT barcode, goods_name, status, version, now()::text AS snap_at
FROM mdm_goods
WHERE barcode ~ '^0+$' OR (goods_name IS NOT NULL AND btrim(goods_name) = '' AND status = 'ACTIVE');

-- 作废
UPDATE mdm_goods SET
  status = 'VOIDED',
  version = version + 1,
  updated_at = now()::text
WHERE barcode ~ '^0+$'
   OR (goods_name IS NOT NULL AND btrim(goods_name) = '' AND status = 'ACTIVE');

-- history 留痕
INSERT INTO mdm_goods_history (barcode, field_name, old_value, new_value, rule_code, batch_id)
SELECT s.barcode, 'status', s.status, 'VOIDED',
  'R41_VOID_INVALID(zero-barcode pseudo-code / whitespace-only name)', 'R41_VOID_INVALID_20261128'
FROM gov_r41_snapshot s;

UPDATE sys_gov_batch SET
  finished_at = now()::text,
  valid_rows = (SELECT count(*) FROM gov_r41_snapshot),
  output_rows = (SELECT count(*) FROM gov_r41_snapshot),
  excluded_rows = 0,
  status = 'SUCCESS',
  remark = '不合格商品作废14条: 全零条码2条(000000000000原味烤肠/00000000一次性四件套, R39导入时GS1校验位对全零码无防御) + 空白名称12条(goods_name为1-4个纯空格, GOV-20261122-01初始批次TIE_CASE/merged_csv规则遗留)。status->VOIDED, version+1, 快照gov_r41_snapshot留档。判定口径: barcode ~ ^0+$ 或 btrim(goods_name)=''''。分类字典比对(dim_分类清单_供比对.csv 48个二级分类)与重新导出另行处理。'
WHERE batch_id = 'R41_VOID_INVALID_20261128';

COMMIT;
