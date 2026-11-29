-- R40 迁移: 济南烟台商品销售数据导入（单事务）
-- 路线A: 418,774 已有条码 UPDATE(usage_freq/usage_qty/usage_stats_date + 名称择优)
-- 路线B: 19,462 新条码 INSERT(无分类列 -> UNCLASSIFIED, quality_grade=C)
-- 频率分带锚点(济南口径): P10=1/P75=21/P90=103 -> HIGH>=103/MID>=21/LOW>=2/DORMANT<2
-- 沿用: 名称择优 name_quality_score (分高者胜, 平分>=40取在用台账名, 双低不动)
BEGIN;

INSERT INTO sys_gov_batch (batch_id, batch_type, rule_version, input_rows, started_at, status)
VALUES ('R40_IMPORT_JNYT_20261127', 'DATA_IMPORT', 'R40_JNYT_IMPORT_v1', 438607, now()::text, 'RUNNING');

-- ===== 路线A 决策中间表 =====
CREATE TEMP TABLE r40_route_a ON COMMIT DROP AS
SELECT g.barcode,
       g.goods_name AS old_name,
       g.usage_frequency AS old_freq,
       g.usage_qty AS old_qty,
       CASE WHEN name_quality_score(j.goods_name) > name_quality_score(g.goods_name)
             OR (name_quality_score(j.goods_name) = name_quality_score(g.goods_name)
                 AND name_quality_score(j.goods_name) >= 40)
            THEN j.goods_name ELSE g.goods_name END AS new_name,
       j.sale_num,
       CASE WHEN j.sale_num >= 103 THEN 'HIGH'
            WHEN j.sale_num >= 21  THEN 'MID'
            WHEN j.sale_num >= 2   THEN 'LOW'
            ELSE 'DORMANT' END AS freq
FROM gov_jn_yt_sales j
JOIN mdm_goods g USING (barcode)
WHERE g.goods_name IS DISTINCT FROM j.goods_name OR TRUE;

-- ===== 路线B 决策中间表（排除空名）=====
CREATE TEMP TABLE r40_route_b ON COMMIT DROP AS
SELECT j.barcode, j.goods_name, j.sale_num,
       CASE WHEN j.sale_num >= 103 THEN 'HIGH'
            WHEN j.sale_num >= 21  THEN 'MID'
            WHEN j.sale_num >= 2   THEN 'LOW'
            ELSE 'DORMANT' END AS freq
FROM gov_jn_yt_sales j
WHERE NOT EXISTS (SELECT 1 FROM mdm_goods g WHERE g.barcode = j.barcode)
  AND j.goods_name <> '';

-- ===== 快照 =====
CREATE TABLE gov_r40_snapshot (
  barcode text, action text, old_name text,
  old_usage_frequency text, old_usage_qty numeric(16,2),
  snap_at text, governance_batch varchar(64)
);
INSERT INTO gov_r40_snapshot (action, barcode, old_name, old_usage_frequency, old_usage_qty, snap_at, governance_batch)
SELECT 'A', a.barcode, a.old_name, a.old_freq, a.old_qty, now()::text, 'R40_IMPORT_JNYT_20261127'
FROM r40_route_a a;
INSERT INTO gov_r40_snapshot (action, barcode, old_name, old_usage_frequency, old_usage_qty, snap_at, governance_batch)
SELECT 'B', barcode, NULL, NULL, NULL, now()::text, 'R40_IMPORT_JNYT_20261127'
FROM r40_route_b;
CREATE UNIQUE INDEX idx_r40_snap_bc ON gov_r40_snapshot (barcode);

-- ===== 路线A UPDATE =====
UPDATE mdm_goods g SET
  goods_name       = a.new_name,
  usage_frequency  = a.freq,
  usage_qty        = a.sale_num,
  usage_stats_date = DATE '2026-11-27',
  version          = g.version + 1,
  updated_at       = now()::text
FROM r40_route_a a
WHERE g.barcode = a.barcode;

-- ===== 路线B INSERT =====
INSERT INTO mdm_goods
  (barcode, goods_name, category_source, quality_grade, decision_trace, governance_batch,
   version, status, created_at, updated_at, usage_frequency, usage_qty, usage_stats_date)
SELECT
  barcode, goods_name, 'UNCLASSIFIED', 'C',
  'R40 jnyt_import; no category column in source -> UNCLASSIFIED pending classification project',
  'R40_IMPORT_JNYT_20261127', 1, 'ACTIVE', now()::text, now()::text,
  freq, sale_num, DATE '2026-11-27'
FROM r40_route_b;

-- ===== history 留痕 =====
INSERT INTO mdm_goods_history (barcode, field_name, old_value, new_value, rule_code, batch_id)
SELECT barcode, 'usage_frequency', old_freq, freq, 'R40_USAGE_REFRESH(JNYT band P10/P75/P90=1/21/103)', 'R40_IMPORT_JNYT_20261127'
FROM r40_route_a WHERE freq IS DISTINCT FROM old_freq;
INSERT INTO mdm_goods_history (barcode, field_name, old_value, new_value, rule_code, batch_id)
SELECT barcode, 'usage_qty', old_qty::text, sale_num::text, 'R40_USAGE_REFRESH', 'R40_IMPORT_JNYT_20261127'
FROM r40_route_a WHERE sale_num::text IS DISTINCT FROM old_qty::text;
INSERT INTO mdm_goods_history (barcode, field_name, old_value, new_value, rule_code, batch_id)
SELECT barcode, 'usage_stats_date', NULL, '2026-11-27', 'R40_USAGE_REFRESH', 'R40_IMPORT_JNYT_20261127' FROM r40_route_a;
INSERT INTO mdm_goods_history (barcode, field_name, old_value, new_value, rule_code, batch_id)
SELECT barcode, 'goods_name', old_name, new_name, 'R40_NAME_BEST(score_jnyt vs score_mdm, tie>=40 take source)', 'R40_IMPORT_JNYT_20261127'
FROM r40_route_a WHERE new_name IS DISTINCT FROM old_name;
INSERT INTO mdm_goods_history (barcode, field_name, old_value, new_value, rule_code, batch_id)
SELECT barcode, 'NEW_RECORD', NULL, goods_name, 'R40_JNYT_IMPORT(UNCLASSIFIED pending; no category source col)', 'R40_IMPORT_JNYT_20261127'
FROM r40_route_b;

-- ===== 台账收尾 =====
UPDATE sys_gov_batch SET
  finished_at = now()::text,
  valid_rows   = (SELECT count(*) FROM r40_route_a) + (SELECT count(*) FROM r40_route_b),
  excluded_rows = 371 + (SELECT count(*) FROM gov_jn_yt_sales j WHERE NOT EXISTS (SELECT 1 FROM mdm_goods g WHERE g.barcode = j.barcode) AND j.goods_name = ''),
  output_rows  = (SELECT count(*) FROM r40_route_a) + (SELECT count(*) FROM r40_route_b),
  status = 'SUCCESS',
  remark = '济南烟台商品销售数据导入(单sheet 438,607行: BARCODE/GODS_NAME/SALE_NUM)。排除非标371(196个5位店内码/95含字母/3校验错13位等)+空名新条码。路线A 418,774条UPDATE: usage_qty=SALE_NUM、频率按济南口径重锚定(P10/P75/P90=1/21/103: HIGH>=103/MID>=21/LOW>=2/DORMANT<2)、usage_customer_count保留R39大连值(本源无客户数列)、名称择优(更新16,360: A类3,759+平分12,601; 保留70,410; 双差666不动)。路线B 新条码INSERT category_source=UNCLASSIFIED(本源无分类列, 待分类专项)、quality_grade=C、outprice=NULL。快照gov_r40_snapshot、history逐字段留痕。与R39大连数据条码重叠110,931。'
WHERE batch_id = 'R40_IMPORT_JNYT_20261127';

COMMIT;
