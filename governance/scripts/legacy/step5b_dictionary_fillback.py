# -*- coding: utf-8 -*-
"""未分类回填（方案7.4：规则优先，品牌/品类词词典命中直接归类，不调模型）
从已分类主档统计「名称关键词 → 末级分类」词典，对 UNCLASSIFIED 商品回填。
- 关键词：商品名中的 2-4 字连续片段
- 纯度 = 该词指向其主分类的商品占比；纯度≥THRESH 且样本数≥MIN_SUP 才回填
- 置信度 = 纯度；只回填高置信，剩余保持 UNCLASSIFIED 进看板（方案二每日运营继续收敛）
不改主流水线，作为治理后处理步骤就地 UPDATE 主档。
"""
import os, sys, sqlite3, json, time, re
from collections import defaultdict
sys.path.insert(0, os.path.dirname(__file__))
import config as C

MIN_SUP   = 5      # 关键词最少出现商品数
THRESH    = 0.85   # 分类纯度阈值
MAX_WORD  = 4
MIN_WORD  = 2

def tokens(name):
    """提取商品名 2-4 字连续片段（去空格/符号/纯数字）"""
    s = re.sub(r'[\s\(\)（）\[\]【】,，.。+*/\-]+', '', (name or ''))
    out = []
    for n in range(MIN_WORD, MAX_WORD+1):
        for i in range(len(s)-n+1):
            seg = s[i:i+n]
            if not seg.isdigit() and re.search(r'[\u4e00-\u9fff]', seg):
                out.append(seg)
    return set(out)

def main():
    t0 = time.time()
    con = sqlite3.connect(C.RESULT_DB)
    # 1) 统计词典：word -> {cat: count}
    C.log("[fillback] 统计品类关键词词典…")
    word_cat = defaultdict(lambda: defaultdict(int))
    rows = con.execute("SELECT goods_name,category_id FROM mdm_goods WHERE category_source='MAPPING' AND category_id!='C00'")
    for name, cat in rows:
        for w in tokens(name):
            word_cat[w][cat] += 1
    # 2) 选高纯度词
    lexicon = {}
    for w, cd in word_cat.items():
        total = sum(cd.values())
        if total < MIN_SUP: continue
        cat, cnt = max(cd.items(), key=lambda x:x[1])
        purity = cnt/total
        if purity >= THRESH:
            lexicon[w] = (cat, purity)
    C.log("[fillback] 词典规模 %d 词（纯度≥%.2f，支持≥%d）" % (len(lexicon), THRESH, MIN_SUP))

    # 3) 对未分类商品回填：取命中词中置信最高者
    ups = []
    n_cand = 0
    rows = con.execute("SELECT barcode,goods_name FROM mdm_goods WHERE category_source='UNCLASSIFIED'")
    for bc, name in rows:
        best_cat, best_p = None, 0
        for w in tokens(name):
            if w in lexicon and lexicon[w][1] > best_p:
                best_cat, best_p = lexicon[w][0], lexicon[w][1]
        if best_cat:
            n_cand += 1
            ups.append((best_cat, best_p, bc))
    C.log("[fillback] 可回填候选 %d 条，写入…" % n_cand)

    # 4) 批量更新（category_source=AI_FILLBACK 表示规则/词典回填通道，与方案7.4一致）
    cat_path = {r[0]:r[1] for r in con.execute("SELECT category_id,category_path FROM mdm_category")}
    B = 5000
    for i in range(0, len(ups), B):
        chunk = ups[i:i+B]
        for cat, p, bc in chunk:
            con.execute("""UPDATE mdm_goods SET category_id=?,category_path=?,category_source='AI_FILLBACK',
                           category_confidence=?,decision_trace=json_insert(decision_trace,'$.CATEGORY',json(?))
                           WHERE barcode=?""",
                        (cat, cat_path.get(cat,''), p,
                         json.dumps({"v":cat,"rule":"DICT_FILLBACK","conf":round(p,3)}, ensure_ascii=False), bc))
        con.commit()
    con.close()
    C.log("[fillback] 完成：回填 %d 条，用时 %.1fs" % (n_cand, time.time()-t0))

    with open(os.path.join(C.OUTPUT,"fillback_summary.json"),"w",encoding="utf-8") as fp:
        json.dump({"lexicon_size":len(lexicon),"min_sup":MIN_SUP,"threshold":THRESH,
                   "filled":n_cand,"elapsed_sec":round(time.time()-t0,1)}, fp, ensure_ascii=False, indent=2)

if __name__ == "__main__":
    main()
