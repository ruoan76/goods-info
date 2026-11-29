# -*- coding: utf-8 -*-
"""R8 P2/P3 修正重跑：R85 排除目标桶版 + R86 干货/米粉 + R87 杯类细化/清香剂
"""
import sqlite3, json, os

BASE = "/data/projects/goods-info/governance"
DB = os.path.join(BASE, "output", "goods_mdm.sqlite3")
BDB = os.path.join(BASE, "output", "r8_step_backup.sqlite3")
OUT = os.path.join(BASE, "output", "r8_p2b_result.json")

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

# ============ R85 修正版（排除目标桶） ============
do_step("R85", "洗衣液->C0404-修正",
        """substr(category_id,1,3)='C04' and category_id!='C0404'
           and (goods_name like '%洗衣液%' or goods_name like '%柔顺剂%')
           and goods_name not like '%洗手液%' and goods_name not like '%洗洁精%'""",
        (), "C0404", "SEMANTIC_FIX", 0.92, 4719)
do_step("R85", "洗护->C0401-修正",
        """substr(category_id,1,3)='C04' and category_id!='C0401'
           and (goods_name like '%洗发%' or goods_name like '%沐浴%' or goods_name like '%洗面奶%'
           or goods_name like '%面膜%' or goods_name like '%粉饼%' or goods_name like '%护肤品%'
           or goods_name like '%润肤%' or goods_name like '%身体乳%')
           and goods_name not like '%洗衣%' and goods_name not like '%洗手%' and goods_name not like '%洁厕%'""",
        (), "C0401", "SEMANTIC_FIX", 0.90, 7431)
do_step("R85", "清洁剂->C0405-修正",
        """substr(category_id,1,3)='C04' and category_id!='C0405'
           and (goods_name like '%洗手液%' or goods_name like '%洗洁精%' or goods_name like '%84%'
           or goods_name like '%洁厕%' or goods_name like '%清香剂%')""",
        (), "C0405", "SEMANTIC_FIX", 0.92, 8610)

# ============ R86 干货/米粉重跑 ============
do_step("R86", "干货->C0106-修正",
        """substr(category_id,1,3)='C03' and category_id!='C0106'
           and (goods_name like '%腐竹%' or goods_name like '%木耳%' or goods_name like '%银耳%'
           or goods_name like '%粉条%' or goods_name like '%干香菇%' or goods_name like '%黄花菜%'
           or goods_name like '%干贝%' or goods_name like '%虾皮%' or goods_name like '%粉丝%')
           and goods_name not like '%木耳菜%'""",
        (), "C0106", "SEMANTIC_FIX", 0.90, 669)
do_step("R86", "婴幼儿米粉->C0502-重跑",
        """category_id='C0901' and (goods_name like '%奶米糊%'
           or (goods_name like '%米粉%' and (goods_name like '%圣元%' or goods_name like '%贝因美%'
           or goods_name like '%嘉宝%' or goods_name like '%亨氏%' or goods_name like '%英氏%'
           or goods_name like '%伊威%' or goods_name like '%方广%' or goods_name like '%合生元%')))""",
        (), "C0502", "SEMANTIC_FIX", 0.88, 8)

# ============ R87 杯类细化（C0202 内，排除酒名） ============
do_step("R87", "酒杯玻璃杯->C0407",
        """category_id='C0202' and goods_name like '%杯%'
           and goods_name not like '%干红%' and goods_name not like '%葡萄酒%' and goods_name not like '%红酒%'
           and (goods_name like '%酒杯%' or goods_name like '%高脚杯%' or goods_name like '%香槟杯%'
           or goods_name like '%烈酒杯%' or goods_name like '%威士忌杯%' or goods_name like '%玻璃杯%'
           or goods_name like '%水晶杯%' or goods_name like '%杯具%')""",
        (), "C0407", "SEMANTIC_FIX", 0.90, 10)
do_step("R87", "水杯保温杯->C0409",
        """category_id='C0202' and goods_name not like '%干红%' and goods_name not like '%葡萄酒%'
           and goods_name not like '%红酒%'
           and (goods_name like '%水杯%' or goods_name like '%保温杯%' or goods_name like '%学饮杯%'
           or goods_name like '%马克杯%')""",
        (), "C0409", "SEMANTIC_FIX", 0.88, 33)
do_step("R87", "清香剂->C0405-重跑",
        "category_id='C0101' and goods_name like '%清香剂%'",
        (), "C0405", "SEMANTIC_FIX", 0.95, 6)

json.dump(result, open(OUT, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
fused = [k for k, v in result["steps"].items() if v.get("fused")]
print(json.dumps({"fused": fused,
                  "steps": {k: (v.get("done"), v.get("hit")) for k, v in result["steps"].items()}},
                 ensure_ascii=False, indent=1))
b.close(); db.close()
print("P2B DONE")
