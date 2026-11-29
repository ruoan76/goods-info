# -*- coding: utf-8 -*-
"""分类准确性专项分析（只读成果库）
目标：
1) 名称质量分层（无语义名称规模）
2) 从高置信、非大桶商品反推"品类词→分类"强关联词典
3) 用词回检全部商品，量化疑似错分规模 + 错分流向
4) 聚焦两个超大桶 C0101 / C0409 的可校正空间
输出：output/category_accuracy_analysis.json
"""
import sqlite3, json, re, os, sys
from collections import defaultdict, Counter

BASE = "/data/projects/goods-info/governance"
DB = os.path.join(BASE, "output", "goods_mdm.sqlite3")
OUT = os.path.join(BASE, "output", "category_accuracy_analysis.json")

BIG_BUCKETS = {"C0101", "C0409"}          # 构建词典时排除（其自身含错分，会污染词典）
MIN_WORD_FREQ = 24                          # 强词最低频次
MIN_PURITY = 0.85                           # 强词主分类纯度阈值
BIGRAM_ONLY = True                          # 用 2-4 gram 中文片段

CJK = re.compile(r'[\u4e00-\u9fff]+')
def grams(name, nmin=2, nmax=4):
    """提取中文连续片段的 n-gram；跳过纯数字/单字/乱码"""
    out = set()
    for seg in CJK.findall(name or ""):
        if len(seg) < nmin:
            continue
        L = len(seg)
        for n in range(nmin, nmax + 1):
            for i in range(L - n + 1):
                out.add(seg[i:i+n])
    return out

def name_quality(n):
    if not n:
        return "EMPTY"
    s = n.strip()
    if re.fullmatch(r'[\d\W_]+', s):        # 纯数字/符号
        return "NUMERIC"
    if not CJK.search(s):                   # 无中文（纯拼音/英文）
        return "NO_CJK"
    if len(CJK.findall(s)) and max(len(x) for x in CJK.findall(s)) <= 1:  # 单个汉字
        return "ONE_CHAR"
    return "SEMANTIC"

def main():
    db = sqlite3.connect(DB)
    c = db.cursor()

    # ---------- 1. 名称质量分层 ----------
    print("[1/4] 名称质量分层 ...", flush=True)
    q = defaultdict(int)
    for (n,) in c.execute("select goods_name from mdm_goods"):
        q[name_quality(n)] += 1
    total = sum(q.values())
    quality = {k: {"count": v, "pct": round(v / total * 100, 3)} for k, v in q.items()}

    # ---------- 2. 反推品类词典 ----------
    print("[2/4] 反推品类词典（高置信、非大桶）...", flush=True)
    # word -> Counter(category_id)
    w2c = defaultdict(Counter)
    rows = c.execute("""select goods_name, category_id from mdm_goods
                        where category_source='MAPPING'
                          and category_confidence>=0.95
                          and category_id not in ('C0101','C0409','C00')""")
    for name, cid in rows:
        if not name or not cid:
            continue
        for g in grams(name):
            w2c[g][cid] += 1

    # 筛选强词：频次达标 + 主分类纯度达标 + 主分类不能是"泛类"
    strong = {}
    for w, cnt in w2c.items():
        tot = sum(cnt.values())
        if tot < MIN_WORD_FREQ:
            continue
        top_cid, top_n = cnt.most_common(1)[0]
        purity = top_n / tot
        if purity >= MIN_PURITY:
            strong[w] = (top_cid, round(purity, 3), tot)
    print("    强品类词数量:", len(strong), flush=True)

    # ---------- 3. 回检全部商品 ----------
    print("[3/4] 回检全部商品，量化疑似错分 ...", flush=True)
    # 只回检有语义名称的商品；取命中词中频次最高者作为判据
    mis_total = 0
    mis_by_cat = Counter()          # 当前分类 -> 错分数
    flow = defaultdict(Counter)     # 当前分类 -> 目标分类 -> 数
    checkable = 0
    rows = c.execute("""select barcode, goods_name, category_id, category_source
                        from mdm_goods where category_source!='UNCLASSIFIED'
                          and category_id!='C00'""")
    for bc, name, cid, src in rows:
        if name_quality(name) != "SEMANTIC":
            continue
        gs = grams(name)
        hits = [(strong[g][2], strong[g][0], strong[g][1], g) for g in gs if g in strong]
        if not hits:
            continue
        checkable += 1
        hits.sort(reverse=True)     # 频次最高优先
        _, target, purity, word = hits[0]
        if target != cid:
            mis_total += 1
            mis_by_cat[cid] += 1
            flow[cid][target] += 1
    mis_rate = round(mis_total / checkable * 100, 3) if checkable else 0

    # ---------- 4. 大桶聚焦 ----------
    print("[4/4] 大桶聚焦 ...", flush=True)
    bucket_detail = {}
    for cid in sorted(BIG_BUCKETS):
        bucket_detail[cid] = {
            "suspect_mis": mis_by_cat.get(cid, 0),
            "flow_top": [{"to": k, "n": v} for k, v in flow[cid].most_common(12)],
        }

    result = {
        "meta": {
            "total_goods": total,
            "min_word_freq": MIN_WORD_FREQ,
            "min_purity": MIN_PURITY,
            "strong_word_count": len(strong),
        },
        "name_quality": quality,
        "semantic_check": {
            "checkable_goods": checkable,
            "suspect_misassigned": mis_total,
            "suspect_rate_pct": mis_rate,
        },
        "misassign_by_current_cat": [
            {"cat": k, "n": v} for k, v in mis_by_cat.most_common(15)
        ],
        "big_bucket_detail": bucket_detail,
        "sample_strong_words": [
            {"word": w, "cat": v[0], "purity": v[1], "freq": v[2]}
            for w, v in sorted(strong.items(), key=lambda x: -x[1][2])[:80]
        ],
    }
    with open(OUT, "w", encoding="utf-8") as f:
        json.dump(result, f, ensure_ascii=False, indent=2)
    print("DONE ->", OUT, flush=True)
    # 摘要打印
    print("名称质量:", quality, flush=True)
    print("可校验:", checkable, "疑似错分:", mis_total, "占比:", mis_rate, "%", flush=True)
    for cid, d in bucket_detail.items():
        print(" 大桶", cid, "疑似错分", d["suspect_mis"], "流向TOP:", d["flow_top"][:6], flush=True)

if __name__ == "__main__":
    main()
