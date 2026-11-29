# -*- coding: utf-8 -*-
"""R8 P1 修复：R8-1 垃圾袋出桶 / R8-2 袜子归服饰 / R8-3 C0801 整桶处置
原则：快照先行、trace 留痕(RULE_FIX_R81/82/83)、熔断(预估±30%)、等级联动(A->B)
"""
import sqlite3, json, os, re

BASE = "/data/projects/goods-info/governance"
DB = os.path.join(BASE, "output", "goods_mdm.sqlite3")
BDB = os.path.join(BASE, "output", "r8_step_backup.sqlite3")
OUT = os.path.join(BASE, "output", "r8_p1_result.json")

db = sqlite3.connect(DB); c = db.cursor()
db.create_function("REGEXP", 2, lambda pat, s: re.search(pat, s or "") is not None)
b = sqlite3.connect(BDB)
b.execute("""create table if not exists r8_backup(
  step text, barcode text, category_id text, category_path text,
  category_source text, category_confidence real,
  quality_grade text, decision_trace text)""")
b.commit()

# 分类 path 映射（从 mdm_category 动态读）
paths = dict(c.execute("select category_id, '/'||parent_id||'/'||category_id||'/' from mdm_category where category_level=2"))
PARENT = {cid: p.split('/')[1] for cid, p in paths.items()}

result = {"steps": {}}
BACKUP_COLS = "barcode,category_id,category_path,category_source,category_confidence,quality_grade,decision_trace"

def do_step(step, rule, where, params, target, source, conf, expect, grade_rule=True, mark_d=False, fuse=True):
    """where 命中的条目 → target 桶。返回改动数。expect 为 None 或 fuse=False 时不熔断。"""
    rows = c.execute(f"select barcode,category_id,category_path,category_source,category_confidence,quality_grade,decision_trace from mdm_goods where {where}", params).fetchall()
    n = len(rows)
    fuse_hit = fuse and expect is not None and n > 0 and abs(n - expect) > expect * 0.30
    info = {"rule": rule, "hit": n, "expect": expect, "target": target, "fused": fuse_hit}
    if fuse_hit or n == 0:
        result["steps"][step + ":" + rule] = info
        return 0
    # 备份
    b.executemany(f"insert into r8_backup values (?,?,?,?,?,?,?,?)",
                  [(step,) + r for r in rows]); b.commit()
    # 新等级：MAPPING 的 A 降为 B；其余保持
    updates = []
    for bc, old_cid, old_path, old_src, old_conf, old_grade, old_trace in rows:
        new_grade = old_grade
        if grade_rule and not mark_d:
            if old_grade == 'A':
                new_grade = 'B'
        if mark_d:
            new_grade = 'D'
        trace = json.dumps({'v': target if not mark_d else 'C00', 'old': old_cid,
                            'rule': step.upper().replace('-', '').replace('R8', 'RULE_FIX_R8'),
                            'conf': conf}, ensure_ascii=False)
        new_path = paths[target] if not mark_d else '/C00/'
        new_src = source if not mark_d else 'UNCLASSIFIED'
        updates.append((target if not mark_d else 'C00', new_path, new_src, conf, new_grade, trace, bc))
    c.executemany("""update mdm_goods set category_id=?,category_path=?,category_source=?,
        category_confidence=?,quality_grade=?,
        decision_trace=json_set(decision_trace,'$.CATEGORY',json(?)) where barcode=?""", updates)
    db.commit()
    info["done"] = len(updates)
    result["steps"][step + ":" + rule] = info
    return len(updates)

# ============ R8-1 垃圾袋/袋类出桶（仅 C1003 内） ============
do_step("R81", "垃圾袋背心袋->C0409",
        "category_id='C1003' and (goods_name like '%垃圾袋%' or goods_name like '%背心袋%')",
        (), "C0409", "SEMANTIC_FIX", 0.95, 6400)
do_step("R81", "保鲜袋->C0407",
        "category_id='C1003' and (goods_name like '%保鲜袋%' or goods_name like '%密实袋%')",
        (), "C0407", "SEMANTIC_FIX", 0.93, 2040)
do_step("R81", "手提购物礼品收纳袋->C0409",
        "category_id='C1003' and (goods_name like '%手提袋%' or goods_name like '%购物袋%' or goods_name like '%礼品袋%' or goods_name like '%收纳袋%')",
        (), "C0409", "SEMANTIC_FIX", 0.90, 1873)

# ============ R8-2 袜子归服饰（C04 大类内） ============
do_step("R82", "袜->C1001",
        """substr(category_id,1,3)='C04' and goods_name like '%袜%'
           and goods_name not like '%霜%' and goods_name not like '%膏%'
           and goods_name not like '%精华%' and goods_name not like '%护手%'""",
        (), "C1001", "SEMANTIC_FIX", 0.92, 20474)
do_step("R82", "袜护理霜膏->C0401",
        """substr(category_id,1,3)='C04' and goods_name like '%袜%'
           and (goods_name like '%霜%' or goods_name like '%膏%' or goods_name like '%精华%' or goods_name like '%护手%')""",
        (), "C0401", "SEMANTIC_FIX", 0.85, 2)

# ============ R8-3 C0801 整桶处置 ============
# 分支①：判词重分类（封闭映射，先烟后笔避免"金一支笔"误迁）
c08_map = [
    ("烟->C0700", r"电子烟|烟嘴|烟具|烟弹|烟油", "C0700", 0.85),
    ("打火机->C0700", r"打火机|火机", "C0700", 0.9),
    ("电池充电->C1101", r"电池|充电器|数据线|充电线|耳机|充电宝", "C1101", 0.88),
    ("洗护->C0401", r"牙膏|牙刷|香皂|肥皂|沐浴|洗发|洗面|唇膏|粉饼|化妆品|梳子|剃须", "C0401", 0.85),
    ("清洁->C0405", r"洗洁精|清洁剂|清香剂|消毒|蚊香|樟脑", "C0405", 0.85),
    ("洗衣->C0404", r"洗衣液|洗衣粉|柔顺", "C0404", 0.88),
    ("纸巾->C0402", r"纸巾|餐巾|卫生纸|抽纸|湿巾|毛巾", "C0402", 0.88),
    ("杯->C0409", r"杯", "C0409", 0.85),
    ("垃圾袋->C0409", r"垃圾袋", "C0409", 0.95),
    ("玩具->C0505", r"玩具|公仔|积木|拼图", "C0505", 0.88),
    ("油米盐->C0106", r"食用油|调和油|大米|小米|盐|挂面|面条", "C0106", 0.85),
    ("调味->C0107", r"酱油|醋|味精|鸡精|调料|蚝油", "C0107", 0.85),
    ("零食->C0101", r"棒棒糖|口香糖|瓜子|花生|饼干|糖果|火腿肠|卤蛋|薯片|面包", "C0101", 0.82),
    ("白酒->C0201", r"白酒", "C0201", 0.85),
    ("啤酒->C0203", r"啤酒", "C0203", 0.85),
    ("红酒->C0202", r"红酒|葡萄酒", "C0202", 0.85),
    ("饮料->C0902", r"饮料|可乐|雪碧|橙汁|矿泉水|纯净水", "C0902", 0.85),
    ("卫生巾->C0403", r"卫生巾|护垫|卫生护垫", "C0403", 0.9),
    ("护肤精华->C0401", r"精华|面霜|乳液|爽肤水|保湿|防晒", "C0401", 0.85),
    ("娃娃->C0505", r"娃娃|毛绒|玩偶", "C0505", 0.85),
    ("u盘->C1101", r"U盘|u盘|优盘", "C1101", 0.88),
    ("五金工具->C1102", r"万用表|胶枪|扳手|螺丝刀|钳|卷尺", "C1102", 0.85),
]
done_c08 = 0
for rule, pat, target, conf in c08_map:
    n = do_step("R83", "可判-" + rule, f"category_id='C0801' and goods_name regexp ?",
                (pat,), target, "AI_FILLBACK", conf, None, grade_rule=True, fuse=False)
    done_c08 += n
# C0801 分支①汇总熔断：预估 ≈900，超出 ±50% 即整体异常（记录但不中断，供复核）
result["steps"]["R83_summary"] = {"rule": "可判汇总", "hit": done_c08,
    "expect": 900, "fused": abs(done_c08 - 900) > 900 * 0.5}

# 分支②：无语义名 → D
do_step("R83", "无语义名->D",
        """category_id='C0801' and (length(goods_name)<4
            or goods_name not glob '*[一-龥]*'
            or trim(goods_name,'0123456789 ')='')""",
        (), "C00", "UNCLASSIFIED", 0, 4129, grade_rule=False, mark_d=True)

# 分支③：剩余长名判词不足 → D（确定性动作：C0801 必须清空，不熔断）
do_step("R83", "长名判词不足->D",
        "category_id='C0801'",
        (), "C00", "UNCLASSIFIED", 0, None, grade_rule=False, mark_d=True, fuse=False)

# 汇总
left = c.execute("select count(*) from mdm_goods where category_id='C0801'").fetchone()[0]
c1003 = c.execute("select count(*) from mdm_goods where category_id='C1003'").fetchone()[0]
d_cnt = c.execute("select count(*) from mdm_goods where quality_grade='D'").fetchone()[0]
result["after"] = {"C0801_left": left, "C1003_left": c1003, "D_total": d_cnt}
b.close()
json.dump(result, open(OUT, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
print(json.dumps(result, ensure_ascii=False, indent=1))
db.close()
print("P1 DONE")
