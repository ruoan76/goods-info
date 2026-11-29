# -*- coding: utf-8 -*-
"""生成全量词级错分流向表（只读），供 AI 逐词裁定。
复用 analyze_category_conservative 的强词典口径（purity>=0.93, freq>=12, 去碎片+黑名单）。
输出：output/correction_flow_candidates.json
"""
import sqlite3, json, re, os
from collections import defaultdict, Counter

BASE = "/data/projects/goods-info/governance"
DB = os.path.join(BASE, "output", "goods_mdm.sqlite3")

MIN_WORD_FREQ = 12
MIN_PURITY = 0.93
CJK = re.compile(r'[\u4e00-\u9fff]+')

STOP = set("""年级 爱好 正带 品质 正品 专用 正品行 包装 散装 袋装 盒装 礼盒 套装 组合
一包 一件 一只 一瓶 一箱 大号 小号 中号 加大 加厚 新款 新款上市 特价 促销 批发 零售
儿童 成人 学生 宝宝 婴儿 女士 男士 男女 通用 家用 办公 便携 迷你 迷你型 简约 时尚
食品 零食 小吃 特产 进口 国产 品牌 优选 精选 经典 升级 升级版 新包装 老包装
味道 口味 香味 原味 香味型 精装 简装 简易 高级 一等 优质 healthy 食品级""".split())

def grams(name, nmin=2, nmax=5):
    out = set()
    for seg in CJK.findall(name or ""):
        L = len(seg)
        if L < nmin: continue
        for n in range(nmin, nmax+1):
            for i in range(L-n+1):
                g = seg[i:i+n]
                if g not in STOP:
                    out.add(g)
    return out

def name_quality(n):
    if not n: return "EMPTY"
    s = n.strip()
    if re.fullmatch(r'[\d\W_]+', s): return "NUMERIC"
    if not CJK.search(s): return "NO_CJK"
    if max((len(x) for x in CJK.findall(s)), default=0) <= 1: return "ONE_CHAR"
    return "SEMANTIC"

def main():
    db = sqlite3.connect(DB); c = db.cursor()
    w2c = defaultdict(Counter)
    for name, cid in c.execute("""select goods_name, category_id from mdm_goods
                        where category_source='MAPPING' and category_confidence>=0.95
                          and category_id not in ('C0101','C0409','C00')"""):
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
    strong = {}; consumed = set()
    for w in bylen:
        cid = cand[w][0]
        covered = any((w in kept and cand[kept][0]==cid) for kept in strong)
        if not covered and w not in consumed:
            strong[w] = cand[w]

    # 全量流向：(word, cur, target) -> count
    flow = Counter()
    for bc, name, cid in c.execute("""select barcode, goods_name, category_id from mdm_goods
                      where category_source!='UNCLASSIFIED' and category_id!='C00'"""):
        if name_quality(name) != "SEMANTIC": continue
        hits = [(strong[g][2], strong[g][0], g) for g in grams(name) if g in strong]
        if not hits: continue
        hits.sort(reverse=True)
        freq, target, word = hits[0]
        if target != cid:
            flow[(word, cid, target)] += 1
    rows = [{"word": w, "from": f, "to": t, "n": n}
            for (w, f, t), n in flow.most_common()]
    json.dump(rows, open(os.path.join(BASE, "output", "correction_flow_candidates.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    print("流向组合数:", len(rows), "总嫌疑:", sum(r["n"] for r in rows))
    for r in rows[:100]:
        print("  %-10s %s -> %s  %5d" % (r["word"], r["from"], r["to"], r["n"]))

if __name__ == "__main__":
    main()
