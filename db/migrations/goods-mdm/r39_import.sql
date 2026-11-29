-- R39 迁移②: 商品码数据导入单事务
-- 路线A: 194,201 已有条码 UPDATE(使用频率4字段 + 名称择优录取)
-- 路线B: 122,008 新条码 INSERT(external_code直配, quality_grade=C, outprice=销额/销量)
-- 附: history 全量留痕 + gov_r39_snapshot 快照 + sys_gov_batch 台账
BEGIN;

INSERT INTO sys_gov_batch (batch_id, batch_type, rule_version, input_rows, started_at, status)
VALUES ('R39_IMPORT_USAGE_20261127', 'DATA_IMPORT', 'R39_USAGE_IMPORT_v1.2', 316209, now()::text, 'RUNNING');

-- ===== 路线A 决策中间表（频率分带 + 名称择优）=====
CREATE TEMP TABLE r39_route_a ON COMMIT DROP AS
SELECT g.barcode,
       g.goods_name AS old_name,
       CASE WHEN name_quality_score(s.goods_name) > name_quality_score(g.goods_name)
             OR (name_quality_score(s.goods_name) = name_quality_score(g.goods_name)
                 AND name_quality_score(s.goods_name) >= 40)
            THEN s.goods_name ELSE g.goods_name END AS new_name,
       s.sales_qty,
       s.customer_count,
       CASE WHEN s.sales_qty >= 163 THEN 'HIGH'
            WHEN s.sales_qty >= 29  THEN 'MID'
            WHEN s.sales_qty >= 2   THEN 'LOW'
            ELSE 'DORMANT' END AS freq
FROM gov_std_barcode s
JOIN mdm_goods g USING (barcode);

-- ===== 路线B 决策中间表（新条码 + 分类直配）=====
CREATE TEMP TABLE r39_route_b ON COMMIT DROP AS
SELECT s.*, c.category_id AS map_cat_id, c.category_path AS map_cat_path
FROM gov_std_barcode s
LEFT JOIN mdm_category c ON s.category_code = c.external_code
WHERE NOT EXISTS (SELECT 1 FROM mdm_goods g WHERE g.barcode = s.barcode)
  AND s.goods_name IS NOT NULL AND s.goods_name <> '';

-- ===== 快照（更新前状态全量留档）=====
CREATE TABLE gov_r39_snapshot (
  barcode text, action text, old_name text,
  old_usage_qty numeric(16,2), old_usage_customer_count integer,
  old_ver integer, snap_at text, governance_batch varchar(64)
);
INSERT INTO gov_r39_snapshot (action, barcode, old_name, old_usage_qty, old_usage_customer_count, old_ver, snap_at, governance_batch)
SELECT 'A', a.barcode, a.old_name, NULL, NULL, g.version, now()::text, 'R39_IMPORT_USAGE_20261127'
FROM r39_route_a a JOIN mdm_goods g USING (barcode);
INSERT INTO gov_r39_snapshot (action, barcode, old_name, old_usage_qty, old_usage_customer_count, old_ver, snap_at, governance_batch)
SELECT 'B', barcode, NULL, NULL, NULL, NULL, now()::text, 'R39_IMPORT_USAGE_20261127'
FROM r39_route_b;
CREATE UNIQUE INDEX idx_r39_snap_bc ON gov_r39_snapshot (barcode);

-- ===== 路线A UPDATE =====
UPDATE mdm_goods g SET
  goods_name           = a.new_name,
  usage_frequency      = a.freq,
  usage_qty            = a.sales_qty,
  usage_customer_count = a.customer_count,
  usage_stats_date     = DATE '2026-11-27',
  version              = g.version + 1,
  updated_at           = now()::text
FROM r39_route_a a
WHERE g.barcode = a.barcode;

-- ===== 路线B INSERT =====
INSERT INTO mdm_goods
  (barcode, goods_name, category_id, category_path, category_source, category_confidence,
   outprice, quality_grade, decision_trace, governance_batch, version, status,
   created_at, updated_at, usage_frequency, usage_qty, usage_customer_count, usage_stats_date)
SELECT
  barcode, goods_name, map_cat_id, map_cat_path,
  CASE WHEN map_cat_id IS NOT NULL THEN 'MAPPING' ELSE 'UNCLASSIFIED' END,
  CASE WHEN map_cat_id IS NOT NULL THEN 1.0 END,
  CASE WHEN sales_qty > 0 THEN round(sales_amount / sales_qty, 2) END,
  'C',
  'R39 ledger_import; outprice=sales_amount/sales_qty; freq_band anchor P90=163/P75=29/P10=1; name=ledger(goods_name)',
  'R39_IMPORT_USAGE_20261127', 1, 'ACTIVE', now()::text, now()::text,
  CASE WHEN sales_qty >= 163 THEN 'HIGH'
       WHEN sales_qty >= 29  THEN 'MID'
       WHEN sales_qty >= 2   THEN 'LOW'
       ELSE 'DORMANT' END,
  sales_qty, customer_count, DATE '2026-11-27'
FROM r39_route_b;

-- ===== history 留痕（路线A: 4 usage 字段 + 名称变更; 路线B: 新增记录）=====
INSERT INTO mdm_goods_history (barcode, field_name, old_value, new_value, rule_code, batch_id)
SELECT barcode, 'usage_frequency', NULL, freq, 'R39_USAGE_IMPORT', 'R39_IMPORT_USAGE_20261127' FROM r39_route_a;
INSERT INTO mdm_goods_history (barcode, field_name, old_value, new_value, rule_code, batch_id)
SELECT barcode, 'usage_qty', NULL, sales_qty::text, 'R39_USAGE_IMPORT', 'R39_IMPORT_USAGE_20261127' FROM r39_route_a;
INSERT INTO mdm_goods_history (barcode, field_name, old_value, new_value, rule_code, batch_id)
SELECT barcode, 'usage_customer_count', NULL, customer_count::text, 'R39_USAGE_IMPORT', 'R39_IMPORT_USAGE_20261127' FROM r39_route_a;
INSERT INTO mdm_goods_history (barcode, field_name, old_value, new_value, rule_code, batch_id)
SELECT barcode, 'usage_stats_date', NULL, '2026-11-27', 'R39_USAGE_IMPORT', 'R39_IMPORT_USAGE_20261127' FROM r39_route_a;
INSERT INTO mdm_goods_history (barcode, field_name, old_value, new_value, rule_code, batch_id)
SELECT barcode, 'goods_name', old_name, new_name, 'R39_NAME_BEST(score_ledger vs score_mdm, tie>=40 take ledger)', 'R39_IMPORT_USAGE_20261127'
FROM r39_route_a WHERE new_name IS DISTINCT FROM old_name;
INSERT INTO mdm_goods_history (barcode, field_name, old_value, new_value, rule_code, batch_id)
SELECT barcode, 'NEW_RECORD', NULL, goods_name, 'R39_LEDGER_IMPORT(quality_grade=C pending; category via external_code)', 'R39_IMPORT_USAGE_20261127'
FROM r39_route_b;

-- ===== 台账收尾 =====
UPDATE sys_gov_batch SET
  finished_at = now()::text,
  valid_rows   = (SELECT count(*) FROM r39_route_a) + (SELECT count(*) FROM r39_route_b),
  output_rows  = (SELECT count(*) FROM r39_route_a) + (SELECT count(*) FROM r39_route_b),
  excluded_rows = 6,
  status = 'SUCCESS',
  remark = '商品码数据导入+使用频率字段(方案v1.2)。316,209条标准条码(排除6条空名留待人工, valid=316,203): 路线A 194,201条UPDATE(4个usage_*字段+名称择优录取), 路线B 122,002条INSERT(空名6条excluded)(external_code直配category_source=MAPPING置信1.0/UNCLASSIFIED, quality_grade=C待治理, outprice=销额/销量参考价)。名称择优: name_quality_score六维评分双方独立打分, 分高者胜, 平分(>=40)取在用台账名, 双低(<40)不改动。频率四带HIGH>=163/MID>=29/LOW>=2/DORMANT<2(锚定实测P90/P75/P10)。usage_stats_date=2026-11-27(台账整理日口径)。快照gov_r39_snapshot(31.6万), history逐字段留痕。迁移①r39_usage_fields.sql先行DDL。'
WHERE batch_id = 'R39_IMPORT_USAGE_20261127';

COMMIT;
