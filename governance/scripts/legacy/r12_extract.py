import os
# -*- coding: utf-8 -*-
"""R12 证据提取：导出全部疑似错分行 + 判据词聚合 + 分类树，供 AI 裁定"""
import psycopg2, json, re, time
from collections import defaultdict, Counter

PG_DSN = os.environ.get("GOODS_MDM_PG_DSN", "host=127.0.0.1 port=5432 dbname=goods_mdm user=goods_app")
OUT = '/data/projects/goods-info/reports/evidence/governance-legacy/r12_evidence.json'
MIN_WORD_FREQ = 12
MIN_PURITY = 0.93
CJK = re.compile(r'[\u4e00-\u9fff]+')
STOP = set("""年级 爱好 正带 品质 正品 专用 正品行 包装 散装 袋装 盒装 礼盒 套装 组合
一包 一件 一只 一瓶 一箱 大号 小号 中号 加大 加厚 新款 特价 促销 批发 零售
儿童 成人 学生 宝宝 婴儿 女士 男士 男女 通用 家用 办公 便携 迷你 简约 时尚
食品 零食 小吃 特产 进口 国产 品牌 优选 精选 经典 升级 味道 口味 香味 原味 精装 简装""".split())

def grams(name, nmin=2, nmax=5):
    out = set()
    for seg in CJK.findall(name or ''):
        L = len(seg)
        if L < nmin: continue
        for n in range(nmin, nmax+1):
            for i in range(L-n+1):
                g = seg[i:i+n]
                if g not in STOP:
                    out.add(g)
    return out

def name_quality(n):
    if not n: return 'EMPTY'
    s = n.strip()
    if re.fullmatch(r'[\d\W_]+', s): return 'NUMERIC'
    if not CJK.search(s): return 'NO_CJK'
    if max((len(x) for x in CJK.findall(s)), default=0) <= 1: return 'ONE_CHAR'
    return 'SEMANTIC'

def log(m): print(m, flush=True)

pg = psycopg2.connect(PG_DSN)
pc = pg.cursor()

# 分类树
pc.execute("SELECT category_id, category_name, category_path, category_level, parent_id FROM mdm_category ORDER BY category_id")
cats = [{'id': r[0], 'name': r[1], 'path': r[2], 'level': r[3], 'parent': r[4]} for r in pc.fetchall()]
log(f'分类树 {len(cats)} 节点')

# 词典
log('构建词典...')
w2c = defaultdict(Counter)
with pg.cursor(name='dc') as cur:
    cur.itersize = 50000
    cur.execute("""SELECT goods_name, category_id FROM mdm_goods
                   WHERE category_source='MAPPING' AND category_confidence>=0.95
                     AND category_id NOT IN ('C0101','C0409','C00')""")
    for name, cid in cur:
        if not name or not cid: continue
        for g in grams(name):
            w2c[g][cid] += 1
cand = {}
for w, cnt in w2c.items():
    tot = sum(cnt.values())
    if tot < MIN_WORD_FREQ: continue
    top_cid, top_n = cnt.most_common(1)[0]
    if top_n/tot >= MIN_PURITY:
        cand[w] = (top_cid, top_n/tot, tot)
bylen = sorted(cand.keys(), key=len, reverse=True)
strong = {}
for w in bylen:
    cid = cand[w][0]
    if not any((w in kept and cand[kept][0]==cid) for kept in strong):
        strong[w] = cand[w]
log(f'强词 {len(strong)}')

# 全量回检，收集所有疑似错分行（聚合到 词x当前桶x目标桶）
log('回检收集疑似错分...')
suspect_rows = []          # 全量行级（barcode,name,cur,word,target,freq,purity）
agg = Counter()            # (word,cur,target) -> n
with pg.cursor(name='bc') as cur:
    cur.itersize = 50000
    cur.execute("""SELECT barcode, goods_name, category_id FROM mdm_goods
                   WHERE category_source!='UNCLASSIFIED' AND category_id!='C00'""")
    for bc, name, cid in cur:
        if name_quality(name) != 'SEMANTIC': continue
        hits = [(strong[g][2], strong[g][0], strong[g][1], g) for g in grams(name) if g in strong]
        if not hits: continue
        hits.sort(reverse=True)
        freq, target, purity, word = hits[0]
        if target != cid:
            suspect_rows.append([bc, name, cid, word, target, freq, round(purity, 4)])
            agg[(word, cid, target)] += 1

log(f'疑似错分行 {len(suspect_rows)}, (词,当前桶,目标桶) 组合 {len(agg)}')
flows = [{'word': k[0], 'cur': k[1], 'target': k[2], 'n': v}
         for k, v in sorted(agg.items(), key=lambda x: -x[1])]
with open(OUT, 'w', encoding='utf-8') as f:
    json.dump({'categories': cats, 'flows': flows, 'suspect_rows': suspect_rows,
               'meta': {'strong_words': len(strong), 'suspect_total': len(suspect_rows)}},
              f, ensure_ascii=False)
log('DONE -> ' + OUT)
