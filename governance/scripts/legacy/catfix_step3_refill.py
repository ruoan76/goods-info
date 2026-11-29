# -*- coding: utf-8 -*-
"""Step3: 干净数据上重建词典并回填未分类（评审 P0-1 修正）
词典源 = MAPPING + SEMANTIC_FIX（清洗后的干净数据），阈值 freq>=5, purity>=0.85。
回填对象 = 全部 UNCLASSIFIED（含僵尸分类转来的 1023 条）。
优先级：锚点词(0.90) > 统计词典(纯度即置信)。
回填后 category_source='AI_FILLBACK'，trace rule=DICT_FILLBACK_R2 记 old=C00。
"""
import sqlite3, json, re, os, sys, time
from collections import defaultdict, Counter
sys.path.insert(0, os.path.dirname(__file__))
import config as C
from catfix_step2_reclassify import ANCHOR, grams

MIN_SUP = 5
THRESH = 0.85

def main():
    t0 = time.time()
    db = sqlite3.connect(C.RESULT_DB); cur = db.cursor()
    ZOMB = ",".join("'%s'"%z for z in ["C0001","C0002","C0003","C0004","C0005","C0006","C0007","C0008","C0009"])

    print("[1/3] 在干净数据上重建词典...", flush=True)
    w2c = defaultdict(Counter)
    for name, cid, src, cf in cur.execute(f"""select goods_name, category_id, category_source, category_confidence
        from mdm_goods where category_id!='C00' and category_id not in ({ZOMB})
          and (category_source='MAPPING' or category_source='SEMANTIC_FIX')
          and category_confidence>=0.9"""):
        if not name or not cid: continue
        for g in grams(name):
            w2c[g][cid] += 1
    lexicon = {}
    for w, cd in w2c.items():
        tot = sum(cd.values())
        if tot < MIN_SUP: continue
        tc, tn = cd.most_common(1)[0]
        if tn / tot >= THRESH:
            lexicon[w] = (tc, tn / tot, tot)
    print("    词典规模: %d (对比旧版 17.1万回填时代的阈值相同)" % len(lexicon), flush=True)

    print("[2/3] 回填 UNCLASSIFIED...", flush=True)
    ups = []
    n_anchor = n_lex = 0
    for bc, name in cur.execute("select barcode, goods_name from mdm_goods where category_source='UNCLASSIFIED'"):
        if not name: continue
        gs = grams(name)
        target = None; conf = 0.0; how = None; word = None
        # 锚点优先（最长命中）
        ah = [(ANCHOR[g], len(g), g) for g in gs if g in ANCHOR]
        if ah:
            ah.sort(reverse=True)
            at, wl, aw = ah[0]
            target, conf, how, word = at, 0.90, "ANCHOR", aw
        else:
            best = None
            for w in gs:
                if w in lexicon and lexicon[w][1] > (best[1] if best else 0):
                    best = (lexicon[w][0], lexicon[w][1], w)
            if best:
                target, conf, how, word = best[0], round(best[1], 3), "DICT", best[2]
        if target:
            ups.append((target, conf, word, how, bc))
            if how == "ANCHOR": n_anchor += 1
            else: n_lex += 1
    print("    可回填: %d (锚点 %d / 词典 %d)" % (len(ups), n_anchor, n_lex), flush=True)

    print("[3/3] 落库...", flush=True)
    catp = {r[0]: r[1] for r in cur.execute("select category_id,category_path from mdm_category")}
    B = 4000
    for i in range(0, len(ups), B):
        chunk = ups[i:i+B]
        rows = []
        for t, c, w, h, bc in chunk:
            tj = json.dumps({"v": t, "old": "C00", "rule": "DICT_FILLBACK_R2",
                             "how": h, "word": w, "conf": c}, ensure_ascii=False)
            rows.append((t, catp.get(t, ""), c, tj, bc))
        cur.executemany("""update mdm_goods set category_id=?, category_path=?,
            category_source='AI_FILLBACK', category_confidence=?,
            decision_trace=json_set(decision_trace,'$.CATEGORY',json(?))
            where barcode=?""", rows)
        db.commit()
        print("    %d/%d" % (min(i+B, len(ups)), len(ups)), flush=True)

    remain = cur.execute("select count(*) from mdm_goods where category_source='UNCLASSIFIED'").fetchone()[0]
    total = cur.execute("select count(*) from mdm_goods").fetchone()[0]
    result = {"lexicon_size": len(lexicon), "filled": len(ups), "by_anchor": n_anchor, "by_dict": n_lex,
              "remain_unclassified": remain, "coverage_pct": round((total-remain)/total*100, 2),
              "elapsed_sec": round(time.time()-t0, 1)}
    json.dump(result, open(os.path.join(C.OUTPUT, "catfix_step3_result.json"), "w", encoding="utf-8"),
              ensure_ascii=False, indent=2)
    print("完成: 回填 %d, 剩余未分类 %d (%.2f%%), 覆盖率 %.2f%%, 用时 %.1fs" % (
        len(ups), remain, remain/total*100, result["coverage_pct"], time.time()-t0), flush=True)

if __name__ == "__main__":
    main()
