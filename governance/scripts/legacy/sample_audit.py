# -*- coding: utf-8 -*-
"""商品数据抽样检查：多维度抽取主档样本 → 回原始CSV查两票 → 生成治理前后对照"""
import os, sys, csv, json, sqlite3, random
sys.path.insert(0, os.path.dirname(__file__))
import config as C

random.seed(20261122)
DB = C.RESULT_DB
SRC = {"goods_csv": C.SRC_GOODS, "merged_csv": C.SRC_MERGED}

def main():
    con = sqlite3.connect(DB)
    con.row_factory = sqlite3.Row
    buckets = {}

    def grab(label, sql, n):
        rows = con.execute(sql).fetchall()
        pick = random.sample(rows, min(n, len(rows)))
        buckets[label] = [dict(r) for r in pick]

    # 1) 单票商品（只有一来源，通常为 merged 独有）
    grab("单票商品", "SELECT barcode,goods_name,category_id,category_source,unit_id,inprice,outprice,quality_grade,decision_trace FROM mdm_goods WHERE decision_trace NOT LIKE '%votes%' ORDER BY RANDOM() LIMIT 2000", 5)
    # 2) 双票一致（MODE，无冲突）
    grab("双票一致", "SELECT barcode,goods_name,category_id,category_source,unit_id,inprice,outprice,quality_grade,decision_trace FROM mdm_goods WHERE decision_trace LIKE '%\"rule\":\"MODE\"%' AND decision_trace NOT LIKE '%votes%' ORDER BY RANDOM() LIMIT 3000", 5)
    # 3) 名称冲突平票（TIE_C1 包含 / TIE_C2 权重）
    grab("名称冲突-包含关系", "SELECT barcode,goods_name,category_id,category_source,unit_id,inprice,outprice,quality_grade,decision_trace FROM mdm_goods WHERE decision_trace LIKE '%TIE_C1_CONTAINS%' ORDER BY RANDOM() LIMIT 2000", 4)
    grab("名称冲突-权重裁决", "SELECT barcode,goods_name,category_id,category_source,unit_id,inprice,outprice,quality_grade,decision_trace FROM mdm_goods WHERE decision_trace LIKE '%\"GOODS_NAME\":{\"v\"%' AND decision_trace LIKE '%TIE_C2_TRUST%' ORDER BY RANDOM() LIMIT 3000", 5)
    # 4) 价格冲突/清洗/倒挂
    grab("价格异常清洗", "SELECT barcode,goods_name,category_id,category_source,unit_id,inprice,outprice,quality_grade,decision_trace FROM mdm_goods WHERE decision_trace LIKE '%CLEAN_ABNORMAL%' ORDER BY RANDOM() LIMIT 2000", 4)
    grab("进价倒挂置空", "SELECT barcode,goods_name,category_id,category_source,unit_id,inprice,outprice,quality_grade,decision_trace FROM mdm_goods WHERE decision_trace LIKE '%DROP_INVERT%' ORDER BY RANDOM() LIMIT 2000", 4)
    # 5) 词典回填
    grab("分类词典回填", "SELECT barcode,goods_name,category_id,category_path,category_source,category_confidence,unit_id,inprice,outprice,quality_grade,decision_trace FROM mdm_goods WHERE category_source='AI_FILLBACK' ORDER BY RANDOM() LIMIT 3000", 5)
    # 6) 未分类兜底
    grab("未分类兜底", "SELECT barcode,goods_name,category_id,category_path,category_source,unit_id,inprice,outprice,quality_grade,decision_trace FROM mdm_goods WHERE category_source='UNCLASSIFIED' ORDER BY RANDOM() LIMIT 3000", 4)
    # 7) C级多维冲突
    grab("C级多维冲突", "SELECT barcode,goods_name,category_id,category_source,unit_id,inprice,outprice,quality_grade,quality_score,decision_trace FROM mdm_goods WHERE quality_grade='C' ORDER BY RANDOM() LIMIT 2000", 3)
    # 8) 异物隔离
    iso = con.execute("SELECT barcode,issue_type,value_a,value_b,source_a,source_b,raw_a,raw_b,reason,sla_deadline FROM dq_quarantine ORDER BY RANDOM() LIMIT 6").fetchall()
    buckets["异物隔离"] = [dict(r) for r in iso]

    # 收集所有需要回查的条码（主档样本 + 隔离样本）
    wanted = set()
    for items in buckets.values():
        for it in items:
            if "barcode" in it:
                wanted.add(it["barcode"])
    C.log("[audit] 需回查条码 %d 个" % len(wanted))

    # 扫描原始CSV，收集这些条码的原始行
    raw = {bc: {} for bc in wanted}
    field_keep = ["BARCODE","GODS_NAME","SORT_ID","SORT_NAME","UNIT_ID","UNIT_NAME",
                  "INPRICE","OUTPRICE","CREA_DATE","TIME_STAMP","PARENT_SORT_ID","PARENT_SORT_NAME"]
    for src, path in SRC.items():
        with open(path, encoding="utf-8-sig", newline="") as f:
            rd = csv.DictReader(f)
            for row in rd:
                bc = (row.get("BARCODE") or "").strip()
                if bc in wanted:
                    r = {k: (row.get(k) or "").strip() for k in field_keep if k in row}
                    raw[bc][src] = r

    # 组装输出
    out = {}
    for label, items in buckets.items():
        arr = []
        for it in items:
            bc = it.get("barcode")
            if "decision_trace" in it and it["decision_trace"]:
                it["trace"] = json.loads(it["decision_trace"])
                del it["decision_trace"]
            it["raw"] = raw.get(bc, {})
            arr.append(it)
        out[label] = arr

    out_path = os.path.join(C.OUTPUT, "sample_audit.json")
    with open(out_path, "w", encoding="utf-8") as fp:
        json.dump(out, fp, ensure_ascii=False, indent=2)
    C.log("[audit] 抽样数据已写入 %s" % out_path)
    # 统计回查命中率
    hit = sum(1 for bc in wanted if raw[bc])
    C.log("[audit] 回查命中 %d/%d" % (hit, len(wanted)))
    for label, arr in out.items():
        C.log("  %s: %d 条" % (label, len(arr)))

if __name__ == "__main__":
    main()
