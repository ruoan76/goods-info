import os
# -*- coding: utf-8 -*-
"""A3 金样集构造（方案 v2.5 第 5 节 · 评审修正版）
- 分层抽样 620 条: S1 A1-CONFIRM 200 / S2 A1-REJECT 80 / S3 AMBIGUOUS边界 60
  / S4 对照组(高置信未涉疑) 160 / S5 C00 未分类 60 / S6 R12修复行 60
- 覆盖 12 个一级类 + C00 + 边界类目; 固定种子可复现
- 金样真值先验: S1=dest(AI裁定) S2=cur(AI裁定) S3/S4=cur(未核验先验)
  S5=无(UNCLASSIFIED) S6=R12已应用类(双会话一致性)
- 先验标签一律"待人工核验", 不得直接当真值(方案铁律)
- 盲判协议: judge 只见 name; 本脚本输出 judge_sheet 仅含 id+name
"""
import json, random, re
from collections import Counter, defaultdict

random.seed(20261123)
OUT = '/data/projects/goods-info/reports/evidence/governance-legacy/r13_a3_gold.json'
SHEET = '/data/projects/goods-info/reports/evidence/governance-legacy/r13_a3_judge_sheet.txt'
CJK = re.compile(r'[\u4e00-\u9fff]+')

verdict = json.load(open('/data/projects/goods-info/reports/evidence/governance-legacy/r13_verdict_A1_all.json', encoding='utf-8'))
ev = json.load(open('/data/projects/goods-info/reports/evidence/governance-legacy/r13_evidence.json', encoding='utf-8'))
suspect_rows = ev['suspect_rows']  # [barcode, name, cur, word, target, freq, purity]
vmap = {(v['word'], v['cur'], v['flow_target']): v for v in verdict}

# 分类行: barcode, name, cur, word, target, verdict, dest
rows_by_v = defaultdict(list)
for bc, name, cur, word, target, freq, purity in suspect_rows:
    v = vmap.get((word, cur, target))
    if not v: continue
    rows_by_v[v['verdict']].append([bc, name, cur, word, target])

def top(cid): return (cid or '')[:3]
gold, jid = [], 0
def add(stratum, bc, name, prior, ai_pred, ai_conf, needs_judge, note=''):
    global jid
    jid += 1
    gold.append(dict(id=jid, stratum=stratum, barcode=bc, name=name, prior_cat=prior,
                     ai_pred=ai_pred, ai_conf=ai_conf, needs_judge=needs_judge,
                     truth=None, note=note))

# S1 CONFIRM 200: 按 dest 一级类分层, 每类>=5
conf = rows_by_v['CONFIRM']
by_dest = defaultdict(list)
for bc, name, cur, word, target in conf: by_dest[top(target)].append([bc, name, cur, word, target])
s1_quota = 200
groups = sorted(by_dest.items(), key=lambda x: -len(x[1]))
alloc, remain = {}, s1_quota
for g, lst in groups: alloc[g] = max(5, min(len(lst), 5))
remain = s1_quota - sum(alloc.values())
for g, lst in groups:
    if remain <= 0: break
    extra = min(remain, len(lst) - alloc[g])
    if extra > 0: alloc[g] += extra; remain -= extra
for g, lst in groups:
    for bc, name, cur, word, target in random.sample(lst, min(alloc[g], len(lst))):
        add('S1_CONFIRM', bc, name, prior=cur, ai_pred=target, ai_conf=vmap[(word,cur,target)]['conf'], needs_judge=False)

# S2 REJECT 80: 按 cur 一级类分层
rej = rows_by_v['REJECT']
by_cur = defaultdict(list)
for bc, name, cur, word, target in rej: by_cur[top(cur)].append([bc, name, cur, word, target])
picked = 0
for g, lst in sorted(by_cur.items(), key=lambda x: -len(x[1])):
    take = min(len(lst), max(3, round(80 * len(lst) / len(rej))))
    for bc, name, cur, word, target in random.sample(lst, take):
        add('S2_REJECT', bc, name, prior=cur, ai_pred=cur, ai_conf=vmap[(word,cur,target)]['conf'], needs_judge=False)
        picked += 1
        if picked >= 80: break
    if picked >= 80: break

# S3 AMBIGUOUS/HUMAN 60: 边界行, 需盲判
amb = rows_by_v['AMBIGUOUS'] + rows_by_v['HUMAN']
for bc, name, cur, word, target in random.sample(amb, min(60, len(amb))):
    add('S3_BOUNDARY', bc, name, prior=cur, ai_pred=None, ai_conf=None, needs_judge=True)

# 以下需查库: S4 对照组 / S5 C00 / S6 R12
import psycopg2
pg = psycopg2.connect(os.environ.get("GOODS_MDM_PG_DSN", "host=127.0.0.1 port=5432 dbname=goods_mdm user=goods_app"))
cur = pg.cursor()
suspect_bcs = set(r[0] for r in suspect_rows)

# S4 对照组 160: 12 一级类 * 13-14, MAPPING>=0.95, 未在疑似集
cur.execute("""SELECT barcode, goods_name, category_id, category_source, category_confidence
               FROM mdm_goods
               WHERE (category_source='MAPPING' AND category_confidence>=0.95)
                  OR (category_source IN ('SEMANTIC_FIX','AI_FILLBACK') AND category_confidence>=0.90)""")
by_top = defaultdict(list)
for bc, name, cid, csrc, conf in cur.fetchall():
    if bc in suspect_bcs or not name: continue
    if not CJK.search(name): continue
    by_top[top(cid)].append((bc, name, cid))
per = 160 // 12
n_s4 = 0
for g in [f'C{i:02d}' for i in range(1, 13)]:
    lst = by_top.get(g, [])
    for bc, name, cid in random.sample(lst, min(per, len(lst))):
        add('S4_CONTROL', bc, name, prior=cid, ai_pred=None, ai_conf=None, needs_judge=True)
        n_s4 += 1
# 补齐未覆盖一级类(C08/C10/C11/C12 若仍缺, 从该类任意来源行补)
covered = {top(g['prior_cat']) for g in gold if g['stratum']=='S4_CONTROL'}
cur.execute("SELECT DISTINCT substr(category_id,1,3) FROM mdm_category WHERE category_level=1")
tops1 = [r[0] for r in cur.fetchall()]
for g in tops1:
    if g in covered: continue
    cur.execute("SELECT barcode, goods_name, category_id FROM mdm_goods WHERE substr(category_id,1,3)=%s LIMIT 200", (g,))
    lst = [(bc, name, cid) for bc, name, cid in cur.fetchall() if name and CJK.search(name)]
    if not lst: continue
    for bc, name, cid in random.sample(lst, min(per, len(lst))):
        add('S4_CONTROL', bc, name, prior=cid, ai_pred=None, ai_conf=None, needs_judge=True)
        n_s4 += 1

# S5 C00 60: 语义名
cur.execute("SELECT barcode, goods_name FROM mdm_goods WHERE category_id='C00'")
c00 = []
for bc, name in cur.fetchall():
    if not name or not CJK.search(name): continue
    if re.fullmatch(r'[\d\W_]+', name.strip()): continue
    c00.append((bc, name))
for bc, name in random.sample(c00, min(60, len(c00))):
    add('S5_C00', bc, name, prior='C00', ai_pred=None, ai_conf=None, needs_judge=True)

# S6 R12 修复行 60
cur.execute("""SELECT s.barcode, s.goods_name, m.category_id
               FROM r12_snapshot_goods s JOIN mdm_goods m USING(barcode) LIMIT 200000""")
r12rows = [(bc, name, cid) for bc, name, cid in cur.fetchall() if name and CJK.search(name)]
for bc, name, cid in random.sample(r12rows, min(60, len(r12rows))):
    add('S6_R12', bc, name, prior=sid if False else cid, ai_pred=cid, ai_conf=0.9, needs_judge=False,
        note='R12已应用类(另一会话AI裁定规则化), 检验双会话一致性')

json.dump(gold, open(OUT, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)

# 盲判 sheet: 仅 id+name, 不含任何先验/裁定信息
with open(SHEET, 'w', encoding='utf-8') as f:
    for g in gold:
        if g['needs_judge']:
            f.write(f"#{g['id']}|{g['name']}\n")

cnt = Counter(g['stratum'] for g in gold)
print('gold total:', len(gold), dict(cnt))
print('needs_judge (fresh blind):', sum(1 for g in gold if g['needs_judge']))
print('S1 dest coverage:', sorted(Counter(top(g['ai_pred']) for g in gold if g['stratum']=='S1_CONFIRM').items()))
print('S4 control coverage:', sorted(Counter(top(g['prior_cat']) for g in gold if g['stratum']=='S4_CONTROL').items()))
print('c00 pool:', len(c00), 'r12 pool:', len(r12rows))
