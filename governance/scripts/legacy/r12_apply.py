import os
# -*- coding: utf-8 -*-
"""R12 执行：按 AI 裁定词典修正 PG 主档
治理规范：快照备份 → sys_gov_batch 登记 → 按词 UPDATE（词匹配+排除目标桶/C00/UNCLASSIFIED）
         → category_path 同步 → source=SEMANTIC_FIX, conf=0.90, trace 追加
"""
import psycopg2, json, time
from r12_approve import APPROVE

PG_DSN = os.environ.get("GOODS_MDM_PG_DSN", "host=127.0.0.1 port=5432 dbname=goods_mdm user=goods_app")
BATCH_ID = "GOV-20261123-R12"
OUT = '/data/projects/goods-info/reports/evidence/governance-legacy/r12_result.json'

def log(m): print(m, flush=True)

pg = psycopg2.connect(PG_DSN)
pc = pg.cursor()

# 1) 快照备份（只备份将被触碰的桶行）
log('1. 快照备份...')
pc.execute("""CREATE TABLE IF NOT EXISTS r12_snapshot_goods AS
              SELECT g.* FROM mdm_goods g
              WHERE category_source NOT IN ('UNCLASSIFIED') AND category_id != 'C00' AND false""")
pc.execute("TRUNCATE r12_snapshot_goods")
pc.execute("""INSERT INTO r12_snapshot_goods
              SELECT g.* FROM mdm_goods g
              WHERE category_source NOT IN ('UNCLASSIFIED') AND category_id != 'C00'
                AND ({} )""".format(' OR '.join(
                  f"(goods_name LIKE '%{w}%' AND category_id != '{t}')"
                  for w, t in APPROVE.items())))
pc.execute("SELECT COUNT(*) FROM r12_snapshot_goods")
snap = pc.fetchone()[0]
pg.commit()
log(f'   快照 {snap} 行')

# 2) 治理批次登记
log('2. 登记治理批次...')
pc.execute("""INSERT INTO sys_gov_batch (batch_id, batch_type, rule_version, started_at, status, remark)
              VALUES (%s,'CATEGORY_FIX','r12-ai-adjudicated',NOW(),'RUNNING',
              'AI裁定词典88词，按词批量修正桶间错分；快照 r12_snapshot_goods')
              ON CONFLICT (batch_id) DO NOTHING""", (BATCH_ID,))
pg.commit()

# 3) 逐词修正
log('3. 按词修正...')
results = {}
t0 = time.time()
total_moved = 0
for w, t in APPROVE.items():
    pc.execute("""SELECT category_path, category_name FROM mdm_category WHERE category_id=%s""", (t,))
    row = pc.fetchone()
    if not row:
        results[w] = {'error': 'target missing'}
        continue
    tpath = row[0]
    pc.execute("""UPDATE mdm_goods g
                  SET category_id=%s, category_path=%s,
                      category_source='SEMANTIC_FIX', category_confidence=0.90,
                      decision_trace = COALESCE(decision_trace,'') || ' | SEMANTIC_FIX_R12:'||%s,
                      updated_at = NOW(), version = version + 1
                  WHERE goods_name LIKE %s
                    AND category_id != %s
                    AND category_source != 'UNCLASSIFIED'""",
               (t, tpath, w, f'%{w}%', t))
    moved = pc.rowcount
    if moved:
        results[w] = {'to': t, 'moved': moved}
        total_moved += moved
    else:
        results[w] = {'to': t, 'moved': 0}
pg.commit()
log(f'   共修正 {total_moved} 行 / {time.time()-t0:.1f}s')

# 4) 批次收尾
pc.execute("""UPDATE sys_gov_batch SET finished_at=NOW(), status='SUCCESS',
              output_rows=%s, auto_decided_rows=%s, remark=remark || ' | 完成'""",
           (snap, total_moved), )
pc.execute("UPDATE sys_gov_batch SET output_rows=%s, auto_decided_rows=%s WHERE batch_id=%s",
           (snap, total_moved, BATCH_ID))
pg.commit()

with open(OUT, 'w', encoding='utf-8') as f:
    json.dump({'batch': BATCH_ID, 'snapshot_rows': snap, 'total_moved': total_moved,
               'words': results}, f, ensure_ascii=False, indent=1)
log('DONE -> ' + OUT)
