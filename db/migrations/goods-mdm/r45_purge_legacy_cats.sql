-- R45 迁移: 清理 9 个遗留废弃分类 (C0001~C0009, 老系统编码 0300xxxx 当名称)
-- 依据: status 全为 DEPRECATED; 商品挂入 0; 子分类 0; 历史零记录;
--       mdm_category_map 中 18 条对应映射 row_count 全 0 (即当初建类的导入映射)
-- 动作: 快照 gov_r45_snapshot -> 删 18 条映射 -> 删 9 个分类 -> 台账留痕
BEGIN;

CREATE TEMP TABLE r45_targets ON COMMIT DROP AS
SELECT category_id FROM mdm_category
WHERE category_id IN ('C0001','C0002','C0003','C0004','C0005','C0006','C0007','C0008','C0009')
  AND status='DEPRECATED';

-- 安全校验: 若目标状态不符或仍有商品挂入, 直接报错中断
DO $$
DECLARE n_cat int; n_goods int; n_child int;
BEGIN
  SELECT count(*) INTO n_cat FROM r45_targets;
  IF n_cat <> 9 THEN
    RAISE EXCEPTION '目标分类数量异常: 期望9个DEPRECATED, 实际 %', n_cat;
  END IF;
  SELECT count(*) INTO n_goods FROM mdm_goods
   WHERE category_id IN (SELECT category_id FROM r45_targets);
  IF n_goods > 0 THEN
    RAISE EXCEPTION '仍有 % 条商品挂入目标分类, 禁止删除', n_goods;
  END IF;
  SELECT count(*) INTO n_child FROM mdm_category
   WHERE parent_id IN (SELECT category_id FROM r45_targets);
  IF n_child > 0 THEN
    RAISE EXCEPTION '目标分类仍有 % 个子分类, 禁止删除', n_child;
  END IF;
END $$;

INSERT INTO sys_gov_batch (batch_id, batch_type, rule_version, input_rows, started_at, status)
SELECT 'R45_PURGE_LEGACY_CATS_20261130', 'DATA_FIX', 'R45_PURGE_LEGACY_CATS_v1',
       (SELECT count(*) FROM r45_targets), now()::text, 'RUNNING';

-- 快照留档 (分类 + 关联映射)
DROP TABLE IF EXISTS gov_r45_snapshot;
CREATE TABLE gov_r45_snapshot AS
SELECT 'CATEGORY' AS entity_type, c.category_id AS entity_id, c.category_name,
       c.parent_id, c.external_code, c.status, now()::text AS snap_at
FROM mdm_category c WHERE c.category_id IN (SELECT category_id FROM r45_targets)
UNION ALL
SELECT 'CATEGORY_MAP', m.map_id::text, m.source_system, m.source_code,
       m.target_category_id, m.map_type, now()::text
FROM mdm_category_map m WHERE m.target_category_id IN (SELECT category_id FROM r45_targets);

DELETE FROM mdm_category_map
WHERE target_category_id IN (SELECT category_id FROM r45_targets);

DELETE FROM mdm_category
WHERE category_id IN (SELECT category_id FROM r45_targets);

UPDATE sys_gov_batch SET
  finished_at = now()::text,
  valid_rows = (SELECT count(*) FROM r45_targets),
  output_rows = 27,   -- 9 分类 + 18 映射
  excluded_rows = 0,
  status = 'SUCCESS',
  remark = '清理9个遗留废弃分类(C0001~C0009,老编码0300xxxx当名称,DEPRECATED,零商品零子类)及18条导入映射(row_count全0)。快照gov_r45_snapshot(27条)留档。'
WHERE batch_id = 'R45_PURGE_LEGACY_CATS_20261130';

-- 试跑核对无误, 正式提交 (2026-11-30)
COMMIT;
