# -*- coding: utf-8 -*-
"""R9b 补丁：定点复查发现的漏网规则"""
import sqlite3, json, os
BASE = "/data/projects/goods-info/governance"
DB = os.path.join(BASE, "output", "goods_mdm.sqlite3")
BDB = os.path.join(BASE, "output", "r8_step_backup.sqlite3")
db = sqlite3.connect(DB); c = db.cursor()
paths = dict(c.execute("select category_id, '/'||parent_id||'/'||category_id||'/' from mdm_category where category_level=2"))
db.create_function("REGEXP", 2, lambda pat, s: __import__('re').search(pat, s or "") is not None)
b = sqlite3.connect(BDB)
b.execute("""create table if not exists r9_backup(
  step text, barcode text, category_id text, category_path text,
  category_source text, category_confidence real,
  quality_grade text, decision_trace text)""")
b.commit()
result = {}
def do(step, where, target, conf, params=()):
    rows = c.execute(f"select barcode,category_id,category_path,category_source,category_confidence,quality_grade,decision_trace from mdm_goods where {where}", params).fetchall()
    b.executemany("insert into r9_backup values (?,?,?,?,?,?,?,?)", [("R9b",)+r for r in rows]); b.commit()
    updates = []
    for bc, old_cid, old_path, old_src, old_conf, old_grade, old_trace in rows:
        ng = 'B' if old_grade == 'A' else old_grade
        tr = json.dumps({'v': target, 'old': old_cid, 'rule': 'R9b', 'conf': conf}, ensure_ascii=False)
        updates.append((target, paths[target], "SEMANTIC_FIX", conf, ng, tr, bc))
    c.executemany("""update mdm_goods set category_id=?,category_path=?,category_source=?,
        category_confidence=?,quality_grade=?,
        decision_trace=json_set(decision_trace,'$.CATEGORY',json(?)) where barcode=?""", updates)
    db.commit()
    result[step] = len(updates)
    return len(updates)

do("粉扑C0409->C0401", "category_id='C0409' and goods_name like '%粉扑%'", "C0401", 0.9)
do("裤头C0503->C1001", "category_id='C0503' and goods_name like '%裤头%' and goods_name not like '%婴%' and goods_name not like '%儿童%'", "C1001", 0.88)
do("裤头内裤C0101->C1001", "category_id='C0101' and (goods_name like '%裤头%' or goods_name like '%内裤%') and goods_name not like '%婴%' and goods_name not like '%儿童%'", "C1001", 0.88)
do("食用油C0101/C0104->C0106",
   """category_id in ('C0101','C0104') and (goods_name like '%花生油%' or goods_name like '%调和油%'
      or goods_name like '%玉米油%' or goods_name like '%葵花籽油%' or goods_name like '%橄榄油%'
      or goods_name like '%香油%' or goods_name like '%食用油%' or goods_name like '%大豆油%'
      or goods_name like '%菜籽油%' or goods_name like '%稻米油%' or goods_name like '%山茶油%')""", "C0106", 0.9)
do("酱料底料补扫C03全类->C0107v2",
   """substr(category_id,1,3)='C03' and (goods_name like '%底料%' or goods_name like '%蘸料%'
      or goods_name like '%酱油%' or goods_name like '%黄豆酱%' or goods_name like '%甜面酱%'
      or goods_name like '%番茄酱%' or goods_name like '%辣椒酱%' or goods_name like '%豆瓣酱%'
      or goods_name like '%桂花酱%') and goods_name not regexp ?""",
   "C0107", 0.88,
   ("肠|脯|脆|味|酱[猪牛羊鸡鸭肘皮耳]|卤|扒",))
json.dump(result, open(os.path.join(BASE, "output", "r9b_result.json"), "w", encoding="utf-8"), ensure_ascii=False)
print(json.dumps(result, ensure_ascii=False))
