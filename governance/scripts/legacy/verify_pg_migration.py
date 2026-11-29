import os
# -*- coding: utf-8 -*-
"""迁移校验：行数比对、聚合校验、抽样比对、视图试跑"""
import sqlite3, psycopg2, random, sys

SQLITE_DB = '/data/projects/goods-info/reports/evidence/governance-legacy/goods_mdm.sqlite3'
PG_DSN = os.environ.get("GOODS_MDM_PG_DSN", "host=127.0.0.1 port=5432 dbname=goods_mdm user=goods_app")

sq = sqlite3.connect(SQLITE_DB)
pg = psycopg2.connect(PG_DSN)
pc = pg.cursor()
fail = 0

def log(msg):
    print(msg, flush=True)

# ---------- 1. 行数比对 ----------
tables = [r[0] for r in sq.execute("SELECT name FROM sqlite_master WHERE type='table' AND name!='sqlite_sequence'")]
log('=== 1. 行数比对 ===')
for t in tables:
    s = sq.execute(f'SELECT COUNT(*) FROM "{t}"').fetchone()[0]
    pc.execute(f'SELECT COUNT(*) FROM "{t}"')
    p = pc.fetchone()[0]
    ok = 'OK' if s == p else 'FAIL'
    if s != p:
        fail += 1
    log(f'  [{ok}] {t}: sqlite={s} pg={p}')

# ---------- 2. 聚合校验 ----------
log('=== 2. 聚合校验 ===')
def close(a, b):
    if a is None and b is None:
        return True
    if a is None or b is None:
        return False
    a, b = float(a), float(b)
    return abs(a - b) <= max(abs(a), abs(b)) * 1e-9 + 1e-6

checks = [
    ('mdm_goods', 'SUM(inprice)'),
    ('mdm_goods', 'SUM(outprice)'),
    ('mdm_goods', 'SUM(quality_score)'),
    ('mdm_goods', 'COUNT(DISTINCT category_id)'),
    ('dq_quarantine', 'COUNT(*) FILTER (WHERE status=\'OPEN\')'),
    ('dq_quarantine', 'SUM(CASE WHEN decision IS NULL THEN 1 ELSE 0 END)'),
    ('mdm_category', 'COUNT(*)'),
    ('mdm_category_map', 'SUM(row_count)'),
]
for t, expr in checks:
    a = sq.execute(f'SELECT {expr} FROM "{t}"').fetchone()[0]
    pc.execute(f'SELECT {expr} FROM "{t}"')
    b = pc.fetchone()[0]
    ok = 'OK' if close(a, b) else 'FAIL'
    if not close(a, b):
        fail += 1
    log(f'  [{ok}] {t}.{expr}: sqlite={a} pg={b}')

# 分组计数校验（mdm_goods 按状态+批次）
log('  --- 分组: mdm_goods 按 status ---')
for row in sq.execute('SELECT status, COUNT(*) FROM mdm_goods GROUP BY status ORDER BY status'):
    pc.execute('SELECT COUNT(*) FROM mdm_goods WHERE status=%s', (row[0],))
    p = pc.fetchone()[0]
    ok = 'OK' if row[1] == p else 'FAIL'
    if row[1] != p:
        fail += 1
    log(f'    [{ok}] {row[0]}: sqlite={row[1]} pg={p}')

# ---------- 3. 抽样比对（每表 1000 行逐列） ----------
log('=== 3. 抽样比对（每表 1000 行）===')
NUMERIC_COLS = {('mdm_goods','inprice'), ('mdm_goods','outprice'), ('mdm_goods','quality_score'),
                ('mdm_goods','category_confidence'), ('mdm_category_map','confidence'),
                ('sys_source_trust','trust_weight')}
for t in tables:
    cols = [(r[1], r[2]) for r in sq.execute(f'PRAGMA table_info("{t}")')]
    pk_cols = [r[1] for r in sq.execute(f'PRAGMA table_info("{t}")') if r[5] > 0]
    pk = pk_cols[0]
    n = sq.execute(f'SELECT COUNT(*) FROM "{t}"').fetchone()[0]
    if n == 0:
        log(f'  [SKIP] {t}: 空表')
        continue
    k = min(1000, n)
    keys = [r[0] for r in sq.execute(f'SELECT "{pk}" FROM "{t}" ORDER BY RANDOM() LIMIT {k}')]
    mism = 0
    for key in keys:
        srow = sq.execute(f'SELECT * FROM "{t}" WHERE "{pk}" = ?', (key,)).fetchone()
        pc.execute(f'SELECT * FROM "{t}" WHERE "{pk}" = %s', (key,))
        prow = pc.fetchone()
        for i, (cname, ctype) in enumerate(cols):
            sv, pv = srow[i], prow[i]
            if (t, cname) in NUMERIC_COLS:
                if sv is None and pv is None:
                    continue
                if sv is None or pv is None or abs(float(sv) - float(pv)) > 1e-9:
                    mism += 1
                    if mism <= 3:
                        log(f'    [MISMATCH] {t}.{pk}={key} 列{cname}: sqlite={sv!r} pg={pv!r}')
            else:
                if (sv or '') != (pv or ''):
                    mism += 1
                    if mism <= 3:
                        log(f'    [MISMATCH] {t}.{pk}={key} 列{cname}: sqlite={sv!r} pg={pv!r}')
    ok = 'OK' if mism == 0 else 'FAIL'
    if mism:
        fail += 1
    log(f'  [{ok}] {t}: 抽样{k}行 x {len(cols)}列, 不一致 {mism}')

# ---------- 4. 视图试跑 ----------
log('=== 4. 视图试跑 ===')
for v in ['v_goods_category_stat', 'v_category_quality', 'v_gov_process', 'v_catalog_lineage']:
    try:
        pc.execute(f'SELECT COUNT(*) FROM {v}')
        n = pc.fetchone()[0]
        pc.execute(f'SELECT * FROM {v} LIMIT 3')
        log(f'  [OK] {v}: {n} 行, 可查询')
    except Exception as e:
        fail += 1
        log(f'  [FAIL] {v}: {e}')
        pg.rollback()

log(f'=== 校验结论: {"全部通过" if fail==0 else str(fail)+" 项失败"} ===')
sys.exit(1 if fail else 0)
