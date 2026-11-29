import os
# -*- coding: utf-8 -*-
"""商品分类三维度检查 · 第五轮（R11后 · PG版）
维度：完整性 / 一致性(8项对账) / 准确性(保守词典回检)
对比基线：首轮(23.4%) → R4后(3.12%/AI加权12.8%) → 保守final(4.05%)
输出：output/category_3dim_check_r5_pg.json
"""
import psycopg2, json, re, time
from collections import defaultdict, Counter

PG_DSN = os.environ.get("GOODS_MDM_PG_DSN", "host=127.0.0.1 port=5432 dbname=goods_mdm user=goods_app")
OUT = '/data/projects/goods-info/reports/evidence/governance-legacy/category_3dim_check_r5_pg.json'

MIN_WORD_FREQ = 12
MIN_PURITY = 0.93
CJK = re.compile(r'[\u4e00-\u9fff]+')
BIG_BUCKETS = {'C0101', 'C0409'}
STOP = set("""年级 爱好 正带 品质 正品 专用 正品行 包装 散装 袋装 盒装 礼盒 套装 组合
一包 一件 一只 一瓶 一箱 大号 小号 中号 加大 加厚 新款 特价 促销 批发 零售
儿童 成人 学生 宝宝 婴儿 女士 男士 男女 通用 家用 办公 便携 迷你 简约 时尚
食品 零食 小吃 特产 进口 国产 品牌 优选 精选 经典 升级 味道 口味 香味 原味 精装 简装""".split())

def log(m): print(m, flush=True)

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

pg = psycopg2.connect(PG_DSN)
pc = pg.cursor()
fail_consistency = 0

# ============ 一、完整性 ============
log('== [1/3] 完整性 ==', )
t0=time.time()
pc.execute("SELECT category_source, COUNT(*) FROM mdm_goods GROUP BY 1 ORDER BY 2 DESC")
source_dist = [{'source': r[0], 'n': r[1]} for r in pc.fetchall()]
total = sum(x['n'] for x in source_dist)
unclass = next((x['n'] for x in source_dist if x['source']=='UNCLASSIFIED'), 0)

pc.execute("SELECT COUNT(*) FROM mdm_goods WHERE category_id IS NULL")
null_cid = pc.fetchone()[0]
pc.execute("SELECT COUNT(*) FROM mdm_goods WHERE category_confidence IS NULL AND category_source!='UNCLASSIFIED'")
null_conf = pc.fetchone()[0]
pc.execute("""SELECT COUNT(*) FROM mdm_goods g WHERE g.category_id IS NOT NULL
              AND NOT EXISTS (SELECT 1 FROM mdm_category c WHERE c.category_id=g.category_id)""")
orphan = pc.fetchone()[0]
pc.execute("""SELECT COUNT(*) FROM mdm_goods g JOIN mdm_category c ON c.category_id=g.category_id
              WHERE c.is_leaf=0 AND g.category_id NOT IN ('C00')""")
nonleaf_mount = pc.fetchone()[0]
pc.execute("""SELECT COUNT(*) FROM mdm_category c WHERE c.is_leaf=1 AND c.category_id!='C00'
              AND NOT EXISTS (SELECT 1 FROM mdm_goods g WHERE g.category_id=c.category_id)""")
empty_leaf = pc.fetchone()[0]
pc.execute("SELECT COUNT(*) FROM mdm_category")
cat_total = pc.fetchone()[0]
pc.execute("SELECT COUNT(*) FROM mdm_goods WHERE length(barcode) NOT IN (8,13)")
bad_barcode = pc.fetchone()[0]

completeness = {
    'total_goods': total, 'classified': total-unclass, 'unclassified': unclass,
    'classified_rate_pct': round((total-unclass)/total*100, 3),
    'source_distribution': source_dist,
    'null_category_id': null_cid, 'null_confidence_among_classified': null_conf,
    'orphan_category_refs': orphan, 'nonleaf_mounted_goods': nonleaf_mount,
    'leaf_categories_total': cat_total, 'leaf_categories_with_zero_goods': empty_leaf,
    'bad_barcode_length': bad_barcode,
}
log(f"  总量{total} 已分类{total-unclass}({completeness['classified_rate_pct']}%) 未分类{unclass}")
log(f"  悬空引用{orphan} 非叶挂载{nonleaf_mount} 空叶子类目{empty_leaf} 异常条码{bad_barcode}  置信度缺失{null_conf}  耗时{time.time()-t0:.1f}s")

# ============ 二、一致性（8项对账） ============
log('== [2/3] 一致性（8项对账）==')
t0=time.time()
pc.execute("SELECT category_id, category_path FROM mdm_category LIMIT 5")
log('  路径样例: ' + str(pc.fetchall()))
checks = []
def chk(name, sql):
    pc.execute(sql)
    n = pc.fetchone()[0]
    ok = n == 0
    if not ok: fail_consistency += 1
    checks.append({'check': name, 'violations': n, 'ok': ok})
    log(f"  [{'OK' if ok else 'FAIL'}] {name}: 违例 {n}")

chk('C1 外键有效: goods.category_id 必须存在于 mdm_category',
    """SELECT COUNT(*) FROM mdm_goods g WHERE g.category_id IS NOT NULL
       AND NOT EXISTS (SELECT 1 FROM mdm_category c WHERE c.category_id=g.category_id)""")
chk('C2 路径一致: goods.category_path 与分类表 category_path 相同',
    """SELECT COUNT(*) FROM mdm_goods g JOIN mdm_category c ON c.category_id=g.category_id
       WHERE g.category_path IS DISTINCT FROM c.category_path""")
chk('C3 叶子挂载: 已分类商品不得挂在非叶节点(排除C00)',
    """SELECT COUNT(*) FROM mdm_goods g JOIN mdm_category c ON c.category_id=g.category_id
       WHERE c.is_leaf=0 AND g.category_id NOT IN ('C00')""")
chk('C4 父引用有效: mdm_category.parent_id 必须存在或为空',
    """SELECT COUNT(*) FROM mdm_category c WHERE c.parent_id IS NOT NULL
       AND NOT EXISTS (SELECT 1 FROM mdm_category p WHERE p.category_id=c.parent_id)""")
chk('C5 层级连续: 子级 level = 父级 level + 1',
    """SELECT COUNT(*) FROM mdm_category c JOIN mdm_category p ON p.category_id=c.parent_id
       WHERE c.category_level != p.category_level + 1""")
chk('C6 路径继承: 子级 path 必须以父级 path 为前缀',
    """SELECT COUNT(*) FROM mdm_category c JOIN mdm_category p ON p.category_id=c.parent_id
       WHERE c.category_path NOT LIKE p.category_path || '%'""")
chk('C7 映射有效: category_map.target_category_id 必须存在',
    """SELECT COUNT(*) FROM mdm_category_map m
       WHERE NOT EXISTS (SELECT 1 FROM mdm_category c WHERE c.category_id=m.target_category_id)""")
chk('C8 占位一致: UNCLASSIFIED 来源 ⇔ category_id=C00 一一对应',
    """SELECT COUNT(*) FROM mdm_goods WHERE
       (category_source='UNCLASSIFIED' AND category_id IS DISTINCT FROM 'C00')
       OR (category_source<>'UNCLASSIFIED' AND category_id='C00')""")
log(f'  耗时 {time.time()-t0:.1f}s')

# ============ 三、准确性（保守词典回检） ============
log('== [3/3] 准确性（保守词典回检）==')
t0=time.time()
log('  3.1 构建强词词典（MAPPING & conf>=0.95，排除大桶/C00）...')
w2c = defaultdict(Counter)
n_dict_rows = 0
with pg.cursor(name='dict_cur') as cur:
    cur.itersize = 50000
    cur.execute("""SELECT goods_name, category_id FROM mdm_goods
                   WHERE category_source='MAPPING' AND category_confidence>=0.95
                     AND category_id NOT IN ('C0101','C0409','C00')""")
    for name, cid in cur:
        n_dict_rows += 1
        if not name or not cid: continue
        for g in grams(name):
            w2c[g][cid] += 1
cand = {}
for w, cnt in w2c.items():
    tot = sum(cnt.values())
    if tot < MIN_WORD_FREQ: continue
    top_cid, top_n = cnt.most_common(1)[0]
    purity = top_n/tot
    if purity >= MIN_PURITY:
        cand[w] = (top_cid, purity, tot)
# 去碎片
bylen = sorted(cand.keys(), key=len, reverse=True)
strong = {}
for w in bylen:
    cid = cand[w][0]
    covered = any((w in kept and cand[kept][0]==cid) for kept in strong)
    if not covered and w not in strong:
        strong[w] = cand[w]
log(f'  词典源行 {n_dict_rows}, 候选词 {len(cand)}, 去碎片后强词 {len(strong)}')

log('  3.2 回检全量已分类商品 ...')
mis_total = 0; checkable = 0
mis_by_cat = Counter(); flow = defaultdict(Counter)
zero_hit_cats = Counter()   # 每个桶被回检命中的商品数
samples = []
with pg.cursor(name='back_cur') as cur:
    cur.itersize = 50000
    cur.execute("""SELECT barcode, goods_name, category_id FROM mdm_goods
                   WHERE category_source!='UNCLASSIFIED' AND category_id!='C00'""")
    for bc, name, cid in cur:
        if name_quality(name) != 'SEMANTIC': continue
        hits = [(strong[g][2], strong[g][0], strong[g][1], g) for g in grams(name) if g in strong]
        if not hits: continue
        checkable += 1
        zero_hit_cats[cid] += 1
        hits.sort(reverse=True)
        freq, target, purity, word = hits[0]
        if target != cid:
            mis_total += 1; mis_by_cat[cid] += 1; flow[cid][target] += 1
            if len(samples) < 400:
                samples.append({'barcode': bc, 'name': name, 'cur': cid, 'to': target,
                                'word': word, 'freq': freq, 'purity': round(purity, 4)})
all_buckets = sum(zero_hit_cats.values())
zero_buckets = sorted([c for c, v in zero_hit_cats.items() if v > 0 and mis_by_cat.get(c, 0) == 0])
rate = round(mis_total/checkable*100, 3) if checkable else 0
bucket_detail = {cid: {'suspect': mis_by_cat.get(cid, 0),
                       'checked': zero_hit_cats.get(cid, 0),
                       'rate_pct': round(mis_by_cat.get(cid, 0)/zero_hit_cats[cid]*100, 2) if zero_hit_cats.get(cid) else 0,
                       'flow': [{'to': k, 'n': v} for k, v in flow[cid].most_common(10)]}
                 for cid in BIG_BUCKETS}
log(f'  可校验 {checkable}, 疑似错分 {mis_total}, 占比 {rate}%  耗时 {time.time()-t0:.1f}s')
log(f'  零错分桶(有回检命中且无错分): {len(zero_buckets)} 个')
for cid in BIG_BUCKETS:
    d = bucket_detail[cid]
    log(f"  大桶 {cid}: 命中{d['checked']} 疑似错分{d['suspect']} ({d['rate_pct']}%) 流向{d['flow'][:5]}")

result = {
    'meta': {'round': 'R5-PG', 'min_freq': MIN_WORD_FREQ, 'min_purity': MIN_PURITY,
             'strong_words': len(strong), 'baseline_r4_pct': 3.12,
             'baseline_conservative_final_pct': 4.051},
    'completeness': completeness,
    'consistency': {'all_pass': fail_consistency == 0, 'checks': checks},
    'accuracy': {'checkable': checkable, 'suspect_misassigned': mis_total,
                 'suspect_rate_pct': rate, 'zero_mis_buckets': zero_buckets,
                 'zero_bucket_count': len(zero_buckets),
                 'misassign_top': [{'cat': k, 'n': v} for k, v in mis_by_cat.most_common(15)],
                 'big_buckets': bucket_detail, 'samples': samples},
}
with open(OUT, 'w', encoding='utf-8') as f:
    json.dump(result, f, ensure_ascii=False, indent=1)
log('DONE -> ' + OUT)
