# -*- coding: utf-8 -*-
"""验收对账 + KPI 采集：全部从已建表/视图直接查，不另建统计表"""
import os, sys, json, sqlite3, datetime
sys.path.insert(0, os.path.dirname(__file__))
import config as C
from barcode_spec import admit

def main():
    con = sqlite3.connect(C.RESULT_DB)
    con.execute("PRAGMA journal_mode=WAL")
    out = {"verify_time": datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")}

    # 1) 主档总览
    r = con.execute("""SELECT COUNT(*),COUNT(DISTINCT barcode),SUM(status='ACTIVE'),
                       SUM(quality_grade IN ('A','B')),SUM(quality_grade='C'),SUM(quality_grade='D'),
                       AVG(quality_score) FROM mdm_goods""").fetchone()
    out["goods"] = {"total":r[0],"unique_bc":r[1],"active":r[2],"ab":r[3],"c":r[4],"d":r[5],"avg_score":round(r[6],2) if r[6] else None}

    # 2) 校验位 100% 复核（对主档 barcode 全量跑 admit）
    bad = 0
    for (bc,) in con.execute("SELECT barcode FROM mdm_goods"):
        ok, _ = admit(bc)
        if not ok: bad += 1
    out["barcode_check"] = {"total":r[0],"bad":bad,"pass_rate":round(100*(1-bad/r[0]),4) if r[0] else 0}

    # 3) 分类覆盖率（v_category_quality 视图）
    r2 = con.execute("SELECT SUM(goods_count),SUM(unclassified),SUM(ai_filled) FROM v_category_quality").fetchone()
    out["category"] = {"total":r2[0],"unclassified":r2[1],"ai_filled":r2[2],
                       "coverage":round(100*(1-r2[1]/r2[0]),2) if r2[0] else 0}

    # 4) 来源码映射率
    r3 = con.execute("SELECT COUNT(*),SUM(status='UNMAPPED') FROM mdm_category_map").fetchone()
    out["category_map"] = {"codes":r3[0],"unmapped":r3[1]}

    # 5) 批次 KPI
    b = con.execute("""SELECT batch_id,input_rows,valid_rows,excluded_rows,output_rows,quarantined_rows,
                       recategorized_rows,auto_decided_rows,ai_decided_rows,rule_version,status
                       FROM sys_gov_batch WHERE batch_id=?""", (C.BATCH_ID,)).fetchone()
    out["batch"] = dict(zip(["batch_id","input_rows","valid_rows","excluded_rows","output_rows","quarantined_rows",
                             "recategorized_rows","auto_decided_rows","ai_decided_rows","rule_version","status"], b))
    out["batch"]["auto_coverage"] = round(100*b[7]/(b[7]+b[8]),2) if (b[7]+b[8]) else 0

    # 6) 隔离区
    q = con.execute("SELECT COUNT(*),SUM(status='OPEN'),SUM(sla_deadline IS NOT NULL) FROM dq_quarantine").fetchone()
    out["quarantine"] = {"total":q[0],"open":q[1],"with_sla":q[2]}
    qt = {}
    for row in con.execute("SELECT issue_type,COUNT(*) FROM dq_quarantine GROUP BY issue_type"):
        qt[row[0]] = row[1]
    out["quarantine"]["by_type"] = qt

    # 7) 表/视图清点
    tables = [x[0] for x in con.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'")]
    views = [x[0] for x in con.execute("SELECT name FROM sqlite_master WHERE type='view'")]
    out["schema"] = {"tables":tables,"n_tables":len(tables),"views":views,"n_views":len(views)}

    # 8) trace 抽检（200 条：字段结构完整性 + 规则编码合法性）
    import random
    # 用主键随机取样：避免 422 万行 ORDER BY RANDOM() 全排序卡顿
    maxid = con.execute("SELECT MAX(rowid) FROM mdm_goods").fetchone()[0]
    ids = [random.randint(1, maxid) for _ in range(400)]
    sample = []
    for i in ids:
        row = con.execute("SELECT barcode,goods_name,decision_trace FROM mdm_goods WHERE rowid=?", (i,)).fetchone()
        if row: sample.append(row)
        if len(sample) >= 200: break
    legal_rules = {"MODE","CLEAN_ABNORMAL","TIE_C1_CONTAINS","TIE_C2_TRUST","TIE_C3_SEMANTIC","TIE_C4_MEDIAN",
                   "MAPPING","UNMAPPED","FILLBACK","AI_FILLBACK","UNCLASSIFIED","DICT_FILLBACK","DROP_INVERT","NULL"}
    trace_ok = trace_bad = 0; rule_bad = set()
    for bc, name, tr in sample:
        try:
            d = json.loads(tr)
            if not isinstance(d, dict): raise ValueError()
            for fld, obj in d.items():
                if "v" not in obj or "rule" not in obj: raise ValueError()
                if obj["rule"] not in legal_rules: rule_bad.add(obj["rule"])
            trace_ok += 1
        except Exception:
            trace_bad += 1
    out["trace_audit"] = {"sampled":len(sample),"ok":trace_ok,"bad":trace_bad,"illegal_rules":sorted(rule_bad)}

    # 9) 容量
    db_size = os.path.getsize(C.RESULT_DB)/1024/1024/1024
    out["size_gb"] = round(db_size,3)

    # 保存
    with open(os.path.join(C.OUTPUT, "verify_report.json"), "w", encoding="utf-8") as fp:
        json.dump(out, fp, ensure_ascii=False, indent=2)
    print(json.dumps(out, ensure_ascii=False, indent=2))
    con.close()

if __name__ == "__main__":
    main()
