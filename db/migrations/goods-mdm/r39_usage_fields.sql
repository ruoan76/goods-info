-- R39 迁移①: 使用频率字段 DDL
-- 方案: 商品码数据导入与使用频率字段方案 v1.2
-- 内容: mdm_goods 加 4 个 usage_* 字段 + CHECK 约束 + 索引; 单事务可回滚
BEGIN;

ALTER TABLE mdm_goods
  ADD COLUMN usage_frequency      text DEFAULT 'UNKNOWN',
  ADD COLUMN usage_qty            numeric(16,2),
  ADD COLUMN usage_customer_count integer,
  ADD COLUMN usage_stats_date     date;

ALTER TABLE mdm_goods ADD CONSTRAINT ck_goods_usage_freq
  CHECK (usage_frequency IN ('HIGH','MID','LOW','DORMANT','UNKNOWN'));

CREATE INDEX idx_g_usage_freq ON mdm_goods (usage_frequency);

COMMENT ON COLUMN mdm_goods.usage_frequency      IS '使用频率等级 HIGH/MID/LOW/DORMANT/UNKNOWN, R39 锚定 P90=163/P75=29/P10=1';
COMMENT ON COLUMN mdm_goods.usage_qty            IS '统计期销售数量原值(含负值冲账), 来源: 大连烟草销售台账';
COMMENT ON COLUMN mdm_goods.usage_customer_count IS '统计期调货客户数';
COMMENT ON COLUMN mdm_goods.usage_stats_date     IS '使用频率数据口径日期';

COMMIT;
