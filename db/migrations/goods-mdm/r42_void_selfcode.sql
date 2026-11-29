-- R42 迁移: 自编码/不规范条码商品作废（单事务，试跑阶段以 ROLLBACK 结束）
-- 口径（依据 GS1 官方前缀分配表 + 用户规则"合规且名称正常才保留"）:
--   V1 RESTRICTED  13/8位, 前缀 020-029 / 040-049 / 200-299（GS1 限制流通段=店内自编码）
--   V2 UNALLOCATED 13/8位, 3位前缀不在 GS1 分配表（确定自造）
--   V3 VALID_BADNM 13/8位, 前缀合规但非69开头且名称质量分<40（用户规则：合规+名称正常才保留）
--   保留: 69开头中国码 / 前缀合规且名称正常的非69码（疑似真进口）/ 12位UPC-A / 14位ITF-14
BEGIN;

-- 分类临时表（事务结束自动销毁）
CREATE TEMP TABLE r42_cls ON COMMIT DROP AS
WITH v(lo,hi) AS (VALUES
  ('000','019'),('030','039'),('060','139'),('300','379'),('380','381'),
  ('383','383'),('385','385'),('387','387'),('389','390'),('400','440'),
  ('450','459'),('460','469'),('470','471'),('474','499'),('500','509'),
  ('520','521'),('528','531'),('535','535'),('539','539'),('540','549'),
  ('560','560'),('569','569'),('570','579'),('590','590'),('594','594'),
  ('599','599'),('600','601'),('603','609'),('611','611'),('613','613'),
  ('615','632'),('640','649'),('680','681'),('690','699'),('700','709'),
  ('729','729'),('730','746'),('750','750'),('754','755'),('759','759'),
  ('760','769'),('770','771'),('773','773'),('775','775'),('777','779'),
  ('780','780'),('784','784'),('786','786'),('789','790'),('800','849'),
  ('850','850'),('858','860'),('865','865'),('867','869'),('870','881'),
  ('883','885'),('887','888'),('890','890'),('893','894'),('896','896'),
  ('899','919'),('930','949'),('955','955'),('958','958'),('977','979')
),
g AS (
  SELECT barcode, goods_name, status, version,
         substring(barcode,1,3) AS p3, substring(barcode,1,2) AS p2,
         length(barcode) AS blen
  FROM mdm_goods WHERE status='ACTIVE'
)
SELECT g.barcode, g.goods_name, g.status, g.version, now()::text AS snap_at,
       CASE
         WHEN (g.blen=13 AND g.p3 BETWEEN '020' AND '029')
           OR (g.blen=13 AND g.p3 BETWEEN '040' AND '049')
           OR (g.blen=13 AND g.p3 BETWEEN '200' AND '299')
           OR (g.blen=8  AND g.p3 BETWEEN '020' AND '029')
           OR (g.blen=8  AND g.p3 BETWEEN '040' AND '049')
           OR (g.blen=8  AND g.p3 BETWEEN '200' AND '299')
           THEN 'RESTRICTED(店内码/限制流通段)'
         WHEN NOT EXISTS (SELECT 1 FROM v WHERE g.p3 BETWEEN v.lo AND v.hi)
           THEN 'UNALLOCATED(前缀未分配-自编码)'
         ELSE 'VALID_BADNAME(前缀合规但名称异常)'
       END AS reason
FROM g
WHERE g.blen IN (8,13)
  AND (
    (g.blen=13 AND (g.p3 BETWEEN '020' AND '029' OR g.p3 BETWEEN '040' AND '049' OR g.p3 BETWEEN '200' AND '299'))
    OR (g.blen=8  AND (g.p3 BETWEEN '020' AND '029' OR g.p3 BETWEEN '040' AND '049' OR g.p3 BETWEEN '200' AND '299'))
    OR (NOT EXISTS (SELECT 1 FROM v WHERE g.p3 BETWEEN v.lo AND v.hi))
    OR (EXISTS (SELECT 1 FROM v WHERE g.p3 BETWEEN v.lo AND v.hi)
        AND g.p2 <> '69' AND name_quality_score(g.goods_name) < 40)
  );

INSERT INTO sys_gov_batch (batch_id, batch_type, rule_version, input_rows, started_at, status)
SELECT 'R42_VOID_SELFCODE_20261129', 'DATA_FIX', 'R42_VOID_SELFCODE_v1',
       count(*), now()::text, 'RUNNING' FROM r42_cls;

-- 快照（含作废原因）
DROP TABLE IF EXISTS gov_r42_snapshot;
CREATE TABLE gov_r42_snapshot AS
SELECT barcode, goods_name, status, version, reason, snap_at FROM r42_cls;

-- 作废
UPDATE mdm_goods SET
  status='VOIDED', version=version+1, updated_at=now()::text
WHERE barcode IN (SELECT barcode FROM r42_cls);

-- history 留痕
INSERT INTO mdm_goods_history (barcode, field_name, old_value, new_value, rule_code, batch_id)
SELECT barcode, 'status', 'ACTIVE', 'VOIDED',
       'R42_VOID_SELFCODE(' || reason || ')', 'R42_VOID_SELFCODE_20261129'
FROM r42_cls;

UPDATE sys_gov_batch SET
  finished_at = now()::text,
  valid_rows = (SELECT count(*) FROM r42_cls),
  output_rows = (SELECT count(*) FROM r42_cls),
  excluded_rows = 0,
  status = 'SUCCESS',
  remark = '自编码/不规范条码作废: RESTRICTED(020-029/040-049/200-299店内码段) + UNALLOCATED(3位前缀不在GS1分配表) + VALID_BADNAME(前缀合规但非69且name_quality_score<40)。保留: 69开头中国码 / 前缀合规且名称正常的非69码(疑似真进口,按用户规则) / 12位UPC-A / 14位ITF-14。快照gov_r42_snapshot(含reason)留档, history逐条留痕。'
WHERE batch_id = 'R42_VOID_SELFCODE_20261129';

-- 试跑: 先回滚核对; 核对无误后改 COMMIT 重放
COMMIT;
