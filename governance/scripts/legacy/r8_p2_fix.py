# -*- coding: utf-8 -*-
"""R8 P2/P3 修复：R8-4 尿裤归母婴 / R8-5 洗护近邻纠偏 / R8-6 干货消毒米粉 / R8-7 残留清理
原则同 P1：快照、trace(RULE_FIX_R84~87)、熔断(±30%)、等级联动(A->B)
"""
import sqlite3, json, os

BASE = "/data/projects/goods-info/governance"
DB = os.path.join(BASE, "output", "goods_mdm.sqlite3")
BDB = os.path.join(BASE, "output", "r8_step_backup.sqlite3")
OUT = os.path.join(BASE, "output", "r8_p2_result.json")

db = sqlite3.connect(DB); c = db.cursor()
b = sqlite3.connect(BDB)
b.execute("""create table if not exists r8_backup(
  step text, barcode text, category_id text, category_path text,
  category_source text, category_confidence real,
  quality_grade text, decision_trace text)""")
b.commit()

paths = dict(c.execute("select category_id, '/'||parent_id||'/'||category_id||'/' from mdm_category where category_level=2"))
result = {"steps": {}}

def do_step(step, rule, where, params, target, source, conf, expect, grade_rule=True):
    rows = c.execute(f"select barcode,category_id,category_path,category_source,category_confidence,quality_grade,decision_trace from mdm_goods where {where}", params).fetchall()
    n = len(rows)
    fuse = expect is not None and n > 0 and abs(n - expect) > expect * 0.30
    info = {"rule": rule, "hit": n, "expect": expect, "target": target, "fused": fuse}
    if fuse or n == 0:
        result["steps"][step + ":" + rule] = info
        return 0
    b.executemany("insert into r8_backup values (?,?,?,?,?,?,?,?)", [(step,) + r for r in rows]); b.commit()
    updates = []
    rlabel = step.upper().replace("-", "").replace("R8", "RULE_FIX_R8")
    for bc, old_cid, old_path, old_src, old_conf, old_grade, old_trace in rows:
        new_grade = 'B' if (grade_rule and old_grade == 'A') else old_grade
        trace = json.dumps({'v': target, 'old': old_cid, 'rule': rlabel, 'conf': conf}, ensure_ascii=False)
        updates.append((target, paths[target], source, conf, new_grade, trace, bc))
    c.executemany("""update mdm_goods set category_id=?,category_path=?,category_source=?,
        category_confidence=?,quality_grade=?,
        decision_trace=json_set(decision_trace,'$.CATEGORY',json(?)) where barcode=?""", updates)
    db.commit()
    info["done"] = len(updates)
    result["steps"][step + ":" + rule] = info
    return len(updates)

# ============ R8-4 尿裤归母婴（C04 九桶） ============
do_step("R84", "尿裤->C0503",
        """substr(category_id,1,3)='C04' and (goods_name like '%尿裤%' or goods_name like '%纸尿%'
           or goods_name like '%拉拉裤%' or goods_name like '%尿不湿%')""",
        (), "C0503", "SEMANTIC_FIX", 0.95, 2895)

# ============ R8-5 洗护近邻纠偏（C04 内，注意互斥） ============
do_step("R85", "洗衣液->C0404",
        """substr(category_id,1,3)='C04' and (goods_name like '%洗衣液%' or goods_name like '%柔顺剂%')
           and goods_name not like '%洗手液%' and goods_name not like '%洗洁精%'""",
        (), "C0404", "SEMANTIC_FIX", 0.92, 500)
do_step("R85", "洗护->C0401",
        """substr(category_id,1,3)='C04' and (goods_name like '%洗发%' or goods_name like '%沐浴%'
           or goods_name like '%洗面奶%' or goods_name like '%面膜%' or goods_name like '%粉饼%'
           or goods_name like '%护肤品%' or goods_name like '%润肤%' or goods_name like '%身体乳%')
           and goods_name not like '%洗衣%' and goods_name not like '%洗手%' and goods_name not like '%洁厕%'""",
        (), "C0401", "SEMANTIC_FIX", 0.90, 700)
do_step("R85", "清洁剂->C0405",
        """substr(category_id,1,3)='C04' and (goods_name like '%洗手液%' or goods_name like '%洗洁精%'
           or goods_name like '%84%' or goods_name like '%洁厕%' or goods_name like '%清香剂%')""",
        (), "C0405", "SEMANTIC_FIX", 0.92, 250)

# ============ R8-6 干货/消毒/婴幼儿米粉 ============
do_step("R86", "干货->C0106",
        """substr(category_id,1,3)='C03' and (goods_name like '%腐竹%' or goods_name like '%木耳%'
           or goods_name like '%银耳%' or goods_name like '%粉条%' or goods_name like '%干香菇%'
           or goods_name like '%黄花菜%' or goods_name like '%干贝%' or goods_name like '%虾皮%'
           or goods_name like '%粉丝%') and goods_name not like '%木耳菜%'""",
        (), "C0106", "SEMANTIC_FIX", 0.90, 280)
do_step("R86", "消毒->C0405",
        """substr(category_id,1,3)='C02' and (goods_name like '%消毒液%' or goods_name like '%消毒酒精%'
           or goods_name like '%酒精棉%')""",
        (), "C0405", "SEMANTIC_FIX", 0.95, 60)
do_step("R86", "婴幼儿米粉->C0502",
        """category_id='C0901' and (goods_name like '%奶米糊%'
           or (goods_name like '%米粉%' and (goods_name like '%圣元%' or goods_name like '%贝因美%'
           or goods_name like '%嘉宝%' or goods_name like '%亨氏%' or goods_name like '%英氏%'
           or goods_name like '%伊威%' or goods_name like '%方广%' or goods_name like '%合生元%')))""",
        (), "C0502", "SEMANTIC_FIX", 0.88, 70)

# ============ R8-7 历史残留清理 ============
do_step("R87", "男拖->C1001",
        """goods_name like '%男拖%' and (substr(category_id,1,3)='C04' or category_id='C0101')""",
        (), "C1001", "SEMANTIC_FIX", 0.92, 940)
do_step("R87", "粉饼->C0401",
        "category_id='C0601' and goods_name like '%粉饼%'",
        (), "C0401", "SEMANTIC_FIX", 0.90, 26)
do_step("R87", "红酒杯->C0407",
        "category_id='C0202' and goods_name like '%杯%'",
        (), "C0407", "SEMANTIC_FIX", 0.90, 2)
do_step("R87", "清香剂->C0405",
        "category_id='C0101' and goods_name like '%清香剂%'",
        (), "C0405", "SEMANTIC_FIX", 0.95, 1)

json.dump(result, open(OUT, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
fused = [k for k, v in result["steps"].items() if v.get("fused")]
print(json.dumps({"fused": fused,
                  "steps": {k: v.get("done", v.get("hit", 0)) for k, v in result["steps"].items()}},
                 ensure_ascii=False, indent=1))
b.close(); db.close()
print("P2 DONE")
