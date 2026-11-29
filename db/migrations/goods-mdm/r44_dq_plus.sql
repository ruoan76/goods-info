-- R44 迁移: 质量检查能力扩展
-- 1) ref_category_dict: 冻结分类字典参考表（业务确认的 49 个二级分类组合，dim_分类清单_供比对.csv）
-- 2) gov_dq_repair_snapshot: DQ 修复动作快照（字段级 before/after）
-- 3) dq_quarantine 关闭动作权限（goods_app UPDATE）

CREATE TABLE IF NOT EXISTS ref_category_dict (
  l1_id   text NOT NULL,
  l1_name text NOT NULL,
  l2_id   text NOT NULL,
  l2_name text NOT NULL,
  PRIMARY KEY (l2_id)
);

CREATE TABLE IF NOT EXISTS gov_dq_repair_snapshot (
  barcode    text NOT NULL,
  field_name text NOT NULL,
  old_value  text,
  new_value  text,
  check_id   text NOT NULL,
  batch_id   text NOT NULL,
  snap_at    text NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_gov_dq_repair_batch ON gov_dq_repair_snapshot (batch_id);

GRANT SELECT, INSERT, UPDATE, DELETE ON ref_category_dict TO goods_app;
GRANT SELECT ON ref_category_dict TO goods_ro;
GRANT SELECT, INSERT, UPDATE, DELETE ON gov_dq_repair_snapshot TO goods_app;
GRANT SELECT ON gov_dq_repair_snapshot TO goods_ro;
