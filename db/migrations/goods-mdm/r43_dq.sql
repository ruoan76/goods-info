-- R43 迁移: 质量检查功能基础设施
-- 1) GS1 校验位函数（8/12/13/14 位，纯数字之外一律 false）
-- 2) GS1 前缀分配表函数（3 位前缀，取自 gs1.org 现行分配清单）
-- 3) 限制流通段函数（020-029 / 040-049 / 200-299）
-- 4) dq_check_run 检查执行台账表
-- 5) gov_dq_void_snapshot 作废快照表（所有 DQ 作废动作共用）

-- ===== 1. GS1 校验位 =====
-- 规则: 各长度统一为"加权和对 10 取模为 0"，权重从左起交替:
--   8 位:  3,1,3,1,3,1,3,1   （EAN-8）
--   12 位: 3,1,3,...（隐含前导 0，UPC-A）
--   13 位: 1,3,1,...,1        （EAN-13/GTIN-13）
--   14 位: 3,1,3,...,3         （GTIN-14/ITF-14：数据位 13 个，自右起奇数位×3 → 自左起首位×3）
CREATE OR REPLACE FUNCTION gs1_check_ok(bc text) RETURNS boolean
LANGUAGE sql IMMUTABLE PARALLEL SAFE AS $$
SELECT CASE length(bc)
  WHEN 8 THEN (
      (substring(bc,1,1)::int*3 + substring(bc,2,1)::int + substring(bc,3,1)::int*3
     + substring(bc,4,1)::int + substring(bc,5,1)::int*3 + substring(bc,6,1)::int
     + substring(bc,7,1)::int*3 + substring(bc,8,1)::int) % 10 = 0)
  WHEN 12 THEN (
      (substring(bc,1,1)::int*3 + substring(bc,2,1)::int + substring(bc,3,1)::int*3
     + substring(bc,4,1)::int + substring(bc,5,1)::int*3 + substring(bc,6,1)::int
     + substring(bc,7,1)::int*3 + substring(bc,8,1)::int + substring(bc,9,1)::int*3
     + substring(bc,10,1)::int + substring(bc,11,1)::int*3 + substring(bc,12,1)::int) % 10 = 0)
  WHEN 13 THEN (
      (substring(bc,1,1)::int + substring(bc,2,1)::int*3 + substring(bc,3,1)::int
     + substring(bc,4,1)::int*3 + substring(bc,5,1)::int + substring(bc,6,1)::int*3
     + substring(bc,7,1)::int + substring(bc,8,1)::int*3 + substring(bc,9,1)::int
     + substring(bc,10,1)::int*3 + substring(bc,11,1)::int + substring(bc,12,1)::int*3
     + substring(bc,13,1)::int) % 10 = 0)
  WHEN 14 THEN (
      (substring(bc,1,1)::int*3 + substring(bc,2,1)::int + substring(bc,3,1)::int*3
     + substring(bc,4,1)::int + substring(bc,5,1)::int*3 + substring(bc,6,1)::int
     + substring(bc,7,1)::int*3 + substring(bc,8,1)::int + substring(bc,9,1)::int*3
     + substring(bc,10,1)::int + substring(bc,11,1)::int*3 + substring(bc,12,1)::int
     + substring(bc,13,1)::int*3 + substring(bc,14,1)::int) % 10 = 0)
  ELSE false
END
$$;

COMMENT ON FUNCTION gs1_check_ok(text) IS
  'GTIN 校验位验证: 8/12/13/14 位数字码加权和对 10 取模为 0; 其他长度/非纯数字返回 false';

-- ===== 2. GS1 前缀分配表（现行, 来源 gs1.org Company Prefix 页, 2026-11 取用） =====
CREATE OR REPLACE FUNCTION gs1_prefix_allocated(p3 text) RETURNS boolean
LANGUAGE sql IMMUTABLE PARALLEL SAFE AS $$
SELECT EXISTS (
  SELECT 1 FROM (VALUES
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
  ) t(lo,hi)
  WHERE p3 BETWEEN t.lo AND t.hi
)
$$;

COMMENT ON FUNCTION gs1_prefix_allocated(text) IS
  '3位前缀是否在 GS1 官方分配表内（不含 020-029/040-049/200-299 限制段与 050-059 保留段）';

-- ===== 3. 限制流通段（店内码/公司内部码，非全球流通商品码） =====
CREATE OR REPLACE FUNCTION barcode_prefix_restricted(p3 text) RETURNS boolean
LANGUAGE sql IMMUTABLE PARALLEL SAFE AS $$
SELECT p3 BETWEEN '020' AND '029'
    OR p3 BETWEEN '040' AND '049'
    OR p3 BETWEEN '200' AND '299'
$$;

COMMENT ON FUNCTION barcode_prefix_restricted(text) IS
  'GS1 限制流通段前缀（店内自编码）: 020-029 / 040-049 / 200-299';

-- ===== 4. 检查执行台账 =====
CREATE TABLE IF NOT EXISTS dq_check_run (
  run_id       text PRIMARY KEY,
  check_id     text NOT NULL,
  issue_count  bigint NOT NULL,
  scanned_rows bigint NOT NULL,
  operator     text NOT NULL,
  status       text NOT NULL DEFAULT 'SUCCESS',
  error        text,
  duration_ms  int NOT NULL DEFAULT 0,
  started_at   text NOT NULL DEFAULT CURRENT_TIMESTAMP::text
);
CREATE INDEX IF NOT EXISTS idx_dq_check_run_check ON dq_check_run (check_id, started_at DESC);

-- ===== 5. DQ 作废快照（所有 DQ 作废动作共用） =====
CREATE TABLE IF NOT EXISTS gov_dq_void_snapshot (
  barcode    text NOT NULL,
  goods_name text,
  category_id text,
  status     text,
  version    int,
  check_id   text NOT NULL,
  batch_id   text NOT NULL,
  snap_at    text NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_gov_dq_void_batch ON gov_dq_void_snapshot (batch_id);

GRANT SELECT, INSERT, UPDATE, DELETE ON dq_check_run TO goods_app;
GRANT SELECT, INSERT, UPDATE, DELETE ON gov_dq_void_snapshot TO goods_app;
GRANT SELECT ON dq_check_run, gov_dq_void_snapshot TO goods_ro;
