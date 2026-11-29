# -*- coding: utf-8 -*-
"""Step3.5: AI 专家裁定词表回填（类人判断规则化落地）
背景：词典污染死循环第二层——大桶内"无强词"残留把高频品类词纯度压到 0.4~0.8，
统计词典无法收录；但语义上这些词指向明确（饼干→C0103、牙刷→C0401…）。
由 AI 逐词裁定（盲测已验证该判断模式准确率 94%），构建专家词典回填 UNCLASSIFIED。
跳过：泛词（卫生/儿童/系列）、口味词（香辣/五香）、歧义词（牛肉/奶粉/阿胶）不裁定。
"""
import sqlite3, json, re, os, sys, time
from collections import defaultdict, Counter
sys.path.insert(0, os.path.dirname(__file__))
import config as C
from catfix_step2_reclassify import grams

# AI 专家裁定词表（word -> (category, confidence)）
EXPERT = {}
def _e(pairs):
    for w, cat, conf in pairs: EXPERT[w] = (cat, conf)
_e([
 # 食品类
 ("饼干","C0103",.9),("克力","C0102",.85),("巧克","C0102",.85),("巧克力","C0102",.95),
 ("花生","C0104",.85),("核桃","C0104",.85),("瓜子","C0104",.85),("山楂","C0104",.75),
 ("面包","C0103",.9),("蛋糕","C0103",.9),("月饼","C0103",.85),
 ("罐头","C0101",.7),("牛奶","C0901",.9),("蜂蜜","C0904",.75),("咖啡","C0904",.8),
 ("冰糖","C0106",.7),("红枣","C0106",.7),("挂面","C0106",.85),("芝麻","C0106",.8),
 # 个护/家清
 ("牙刷","C0401",.9),("牙膏","C0401",.9),("洗发","C0401",.9),("洗发露","C0401",.9),
 ("发露","C0401",.85),("沐浴","C0401",.85),("浴露","C0401",.85),("沐浴露","C0401",.9),
 ("香水","C0401",.85),("唇膏","C0401",.85),
 ("生纸","C0402",.9),("卫生纸","C0402",.9),("湿巾","C0402",.9),
 ("生巾","C0403",.9),("卫生巾","C0403",.9),
 ("洗衣","C0404",.85),("衣液","C0404",.85),("洗衣液","C0404",.9),
 ("清洁","C0405",.8),("口罩","C0409",.85),("衣架","C0409",.85),("粘钩","C0409",.85),
 # 杯具厨具
 ("保温杯","C0407",.85),("空杯","C0407",.8),("温杯","C0407",.8),("水杯","C0407",.85),
 ("口杯","C0407",.85),("玻璃杯","C0407",.85),("璃杯","C0407",.85),("太空杯","C0407",.8),
 ("水壶","C0407",.8),("不锈","C0407",.75),("锈钢","C0407",.75),("不锈钢","C0407",.75),
 # 母婴/服饰/玩具
 ("尿裤","C0503",.9),("纸尿","C0503",.9),("纸尿裤","C0503",.9),("奶瓶","C0504",.85),
 ("玩具","C0505",.95),("积木","C0505",.9),
 ("内衣","C1001",.85),("棉拖","C1001",.85),("棉袜","C1001",.85),("童袜","C1001",.85),
 # 生鲜冰品
 ("鸡蛋","C0303",.9),("雪糕","C0304",.9),("水饺","C0305",.7),
])

def main():
    t0 = time.time()
    db = sqlite3.connect(C.RESULT_DB); cur = db.cursor()
    ups = []
    for bc, name in cur.execute("select barcode, goods_name from mdm_goods where category_source='UNCLASSIFIED'"):
        if not name: continue
        gs = grams(name)
        best = None
        for w in gs:
            if w in EXPERT:
                cat, cf = EXPERT[w]
                if best is None or cf > best[1]: best = (cat, cf, w)
        if best:
            ups.append((best[0], best[1], best[2], bc))
    print("专家裁定可回填: %d" % len(ups), flush=True)

    catp = {r[0]: r[1] for r in cur.execute("select category_id,category_path from mdm_category")}
    B = 4000
    for i in range(0, len(ups), B):
        chunk = ups[i:i+B]
        rows = []
        for t, c, w, bc in chunk:
            tj = json.dumps({"v": t, "old": "C00", "rule": "EXPERT_FILLBACK",
                             "word": w, "conf": c}, ensure_ascii=False)
            rows.append((t, catp.get(t, ""), c, tj, bc))
        cur.executemany("""update mdm_goods set category_id=?, category_path=?,
            category_source='AI_FILLBACK', category_confidence=?,
            decision_trace=json_set(decision_trace,'$.CATEGORY',json(?))
            where barcode=?""", rows)
        db.commit()
    remain = cur.execute("select count(*) from mdm_goods where category_source='UNCLASSIFIED'").fetchone()[0]
    total = cur.execute("select count(*) from mdm_goods").fetchone()[0]
    result = {"expert_words": len(EXPERT), "filled": len(ups),
              "remain_unclassified": remain, "coverage_pct": round((total-remain)/total*100, 2),
              "elapsed_sec": round(time.time()-t0, 1)}
    json.dump(result, open(os.path.join(C.OUTPUT, "catfix_step35_result.json"), "w", encoding="utf-8"),
              ensure_ascii=False, indent=2)
    print("完成: 专家回填 %d, 覆盖率 %.2f%%, 用时 %.1fs" % (len(ups), result["coverage_pct"], time.time()-t0))

if __name__ == "__main__":
    main()
