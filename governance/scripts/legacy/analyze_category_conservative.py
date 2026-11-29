# -*- coding: utf-8 -*-
"""分类准确性·保守版回检（只读）
在 analyze_category_accuracy.py 基础上修正词典噪声：
1) 去 n-gram 碎片：若短词是某更长高频词的子串且指向同一分类，剔除短词
2) 剔除泛词/品牌黑名单（语义弱、跨场景词）
3) 提高纯度阈值，只保留高置信品类词
4) 回检时输出判据词，便于抽样核对
输出：output/category_accuracy_conservative.json
"""
import sqlite3, json, re, os
from collections import defaultdict, Counter

BASE = "/data/projects/goods-info/governance"
DB = os.path.join(BASE, "output", "goods_mdm.sqlite3")
OUT = os.path.join(BASE, "output", "category_accuracy_conservative.json")

MIN_WORD_FREQ = 12
MIN_PURITY = 0.93
CJK = re.compile(r'[\u4e00-\u9fff]+')

# 泛词/弱语义词黑名单（多出现在品牌名/规格/教辅名，非可靠品类指代）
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
    rows = c.execute("""select goods_name, category_id from mdm_goods
                        where category_source='MAPPING' and category_confidence>=0.95
                          and category_id not in ('C0101','C0409','C00')""")
    for name, cid in rows:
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

    # 去碎片：短词若是某更长词的子串且主分类相同，剔除短词
    bylen = sorted(cand.keys(), key=len, reverse=True)
    strong = {}
    consumed = set()
    for w in bylen:
        cid = cand[w][0]
        # 是否已被更长同义词覆盖（w 是已保留长词的子串）
        covered = any((w in kept and cand[kept][0]==cid) for kept in strong)
        if not covered and w not in consumed:
            strong[w] = cand[w]
    # 剔除只剩 2 字且过于泛的（如"笔"已排除，单字不进）
    print("候选词:", len(cand), "去碎片后强词:", len(strong), flush=True)

    # 回检
    mis_total=0; checkable=0
    mis_by_cat=Counter(); flow=defaultdict(Counter)
    samples=[]   # 错分样例(带判据词)
    rows=c.execute("""select barcode, goods_name, category_id from mdm_goods
                      where category_source!='UNCLASSIFIED' and category_id!='C00'""")
    for bc,name,cid in rows:
        if name_quality(name)!="SEMANTIC": continue
        hits=[(strong[g][2],strong[g][0],strong[g][1],g) for g in grams(name) if g in strong]
        if not hits: continue
        checkable+=1
        hits.sort(reverse=True)
        freq,target,purity,word=hits[0]
        if target!=cid:
            mis_total+=1; mis_by_cat[cid]+=1; flow[cid][target]+=1
            if len(samples)<400:
                samples.append({"barcode":bc,"name":name,"cur":cid,"to":target,"word":word,"freq":freq,"purity":purity})
    rate=round(mis_total/checkable*100,3) if checkable else 0

    bucket={}
    for cid in ["C0101","C0409"]:
        bucket[cid]={"suspect":mis_by_cat.get(cid,0),
                     "flow":[{"to":k,"n":v} for k,v in flow[cid].most_common(10)]}

    result={"meta":{"min_freq":MIN_WORD_FREQ,"min_purity":MIN_PURITY,
                    "strong_words":len(strong),"checkable":checkable},
            "suspect_misassigned":mis_total,"suspect_rate_pct":rate,
            "misassign_top":[{"cat":k,"n":v} for k,v in mis_by_cat.most_common(15)],
            "big_buckets":bucket,"samples":samples}
    json.dump(result,open(OUT,"w",encoding="utf-8"),ensure_ascii=False,indent=2)
    print("可校验:",checkable,"疑似错分:",mis_total,"占比:",rate,"%",flush=True)
    for cid,d in bucket.items():
        print(" 大桶",cid,d["suspect"],d["flow"][:6],flush=True)
    print("DONE",flush=True)

if __name__=="__main__": main()
