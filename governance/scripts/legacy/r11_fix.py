# -*- coding: utf-8 -*-
"""R11 P1 判词批量修复：第四轮检查发现的 13 项错分模式。
用法: python3 r11_fix.py preview | exec
保障: r8_step_backup.sqlite3/r11_backup 快照 + trace 留痕 + 等级联动(A->B) + 熔断(±30%)
"""
import sqlite3, json, re, os, sys

BASE = "/data/projects/goods-info/governance"
DB = os.path.join(BASE, "output", "goods_mdm.sqlite3")
BDB = os.path.join(BASE, "output", "r8_step_backup.sqlite3")
MODE = sys.argv[1] if len(sys.argv) > 1 else "preview"

db = sqlite3.connect(DB)
db.create_function("REGEXP", 2, lambda pat, s: re.search(pat, s or "") is not None)
c = db.cursor()
paths = dict(c.execute("select category_id, '/'||parent_id||'/'||category_id||'/' from mdm_category where category_level=2"))

# 规则清单: (step, rule, where-sql, params, target, conf, expect)
RULES = [
    # C0101 冲调饮品 -> C0904（排除零食化）
    ("R111", "冲调饮品->C0904",
     """category_id='C0101' and goods_name regexp ? and goods_name not regexp ?""",
     (r"咖啡|蛋白粉|奶昔|怀山粉|藕粉|芝麻糊|豆奶粉|麦片|杏仁粉|核桃粉", r"糖|味|酥|糕"),
     "C0904", 0.85, 4200),
    # C0101 方便速食 -> C0105
    ("R111", "方便速食->C0105",
     """category_id='C0101' and goods_name regexp ? and goods_name not regexp ?""",
     (r"方便面|拉面|捞面|方便粉丝|酸辣粉|拌面|热干面|凉皮|速食面|方便米饭|自热米饭", r"辣条|丸子"),
     "C0105", 0.88, 3400),
    # C0305 肉类错位 -> C0101（卤味零食）/ C0301（生鲜肉片）
    ("R111", "鸡柳零食->C0101",
     "category_id='C0305' and goods_name regexp ?",
     (r"鸡柳|鸡排|鸡翅|鸡腿|肉干|肉脯|肉串",),
     "C0101", 0.85, 1200),
    ("R111", "香肠烤肠->C0303",
     "category_id='C0305' and goods_name regexp ?",
     (r"烤肠|香肠|火腿肠",),
     "C0303", 0.88, 500),
    ("R111", "生鲜肉片->C0301",
     "category_id='C0305' and goods_name regexp ?",
     (r"羊肉片|肥牛|肉片|肉卷|五花肉|排骨|鸡胸",),
     "C0301", 0.85, 900),
    # C0903 饮料混入 -> C0902
    ("R111", "饮料混入->C0902",
     """category_id='C0903' and goods_name regexp ? and goods_name not regexp ?""",
     (r"冰红茶|冰绿茶|饮料|果汁|汽水|可乐|柠檬茶|奶茶", r"茶包|茶叶|原叶"),
     "C0902", 0.9, 1500),
    # C0101 速冻 -> C0304
    ("R111", "速冻->C0304",
     """category_id='C0101' and goods_name regexp ? and goods_name not regexp ?""",
     (r"速冻|汤圆|水饺|馄饨|云吞|春卷|烧麦", r"味|面|锅巴|酥"),
     "C0304", 0.85, 1450),
    # C1201 真药品 -> D
    ("R111", "口服液->D",
     "category_id='C1201' and goods_name regexp ?",
     (r"口服液|注射液|消炎|处方|抑菌液|妇科洗液",),
     "C00", 0.9, 850),
    # C0102 饼干沙琪玛 -> C0103
    ("R111", "饼干->C0103",
     "category_id='C0102' and goods_name regexp ?",
     (r"饼干|沙琪玛|曲奇|威化|蛋卷|苏打饼",),
     "C0103", 0.88, 1590),
    # C0101 大枣 -> C0106
    ("R111", "大枣->C0106",
     """category_id='C0101' and goods_name regexp ? and goods_name not regexp ?""",
     (r"大枣|红枣|灰枣|骏枣", r"味|酥|糕|夹|枣泥|蜜枣|饼|燕麦|山药|羹|丸|茶|浆|奶|醋"),
     "C0106", 0.85, 1100),
    # C0101 奶酪 -> C0901
    ("R111", "奶酪->C0901",
     "category_id='C0101' and goods_name regexp ?",
     (r"奶酪棒|奶酪$|芝士棒",),
     "C0901", 0.85, 891),
    # C0101 白酒 -> C0201
    ("R111", "白酒->C0201",
     """category_id='C0101' and goods_name regexp ? and goods_name not regexp ?""",
     (r"白酒|原浆酒|二锅头|高粱酒|陈曲|窖藏", r"味|糖|糕"),
     "C0201", 0.9, 307),
    # C0101 护发洗发 -> C0401
    ("R111", "护发洗发->C0401",
     "category_id='C0101' and goods_name regexp ?",
     (r"护发素|洗发水|洗发露|洗发乳|发膜|焗油膏",),
     "C0401", 0.92, 240),
    # C0409 五金 -> C1102
    ("R111", "五金->C1102",
     "category_id='C0409' and goods_name regexp ?",
     (r"铁锁|挂锁|锁具|风批|批头|合页|扳手|钳子|门吸|合叶|插销",),
     "C1102", 0.9, 440),
    # C0409 玩具 -> C0505
    ("R111", "玩具->C0505",
     "category_id='C0409' and goods_name regexp ?",
     (r"遥控车|遥控汽车|遥控船|玩具枪|玩偶|公仔|积木|机器人|早教机|故事机|水枪",),
     "C0505", 0.88, 303),
    # C0409 计算器 -> C0601
    ("R111", "计算器->C0601",
     "category_id='C0409' and goods_name regexp ?",
     (r"计算器|电子计算机",),
     "C0601", 0.9, 150),
    # C0409 帽类 -> C1001
    ("R111", "帽类->C1001",
     "category_id='C0409' and goods_name regexp ?",
     (r"儿童帽|鸭舌帽|棒球帽|草帽|凉帽|遮阳帽",),
     "C1001", 0.9, 94),
    # C0409 婴儿尿垫 -> C0503（排除宠物）
    ("R111", "尿垫->C0503",
     """category_id='C0409' and goods_name regexp ? and goods_name not regexp ?""",
     (r"尿垫|隔尿垫", r"宠物|训导"),
     "C0503", 0.88, 34),
    # C0409 烟具 -> C0700
    ("R111", "烟具->C0700",
     "category_id='C0409' and goods_name regexp ?",
     (r"烟杆|烟斗|电子烟|雾化器|烟弹",),
     "C0700", 0.9, 343),
    # C0404 皮带腰带 -> C1001
    ("R111", "皮带腰带->C1001",
     "category_id='C0404' and goods_name regexp ?",
     (r"皮带|腰带|裤带",),
     "C1001", 0.9, 328),
    # C0603 泡泡糖/积木
    ("R111", "泡泡糖->C0102",
     "category_id='C0603' and goods_name regexp ?",
     (r"泡泡糖|口香糖",),
     "C0102", 0.88, 1),
    ("R111", "积木->C0505",
     "category_id='C0603' and goods_name like '%积木%'", (), "C0505", 0.88, 100),
    # C0106 坚果礼盒/脆枣/肉脂渣
    ("R111", "坚果礼盒->C0104",
     "category_id='C0106' and goods_name regexp ?",
     (r"坚果礼盒|坚果大礼包",),
     "C0104", 0.85, 21),
    ("R111", "脆枣肉脂渣->C0101",
     "category_id='C0106' and goods_name regexp ?",
     (r"脆枣|肉脂渣|香酥枣",),
     "C0101", 0.85, 17),
    # C0301 山楂片麻薯 -> C0101
    ("R111", "山楂麻薯->C0101",
     "category_id='C0301' and goods_name regexp ?",
     (r"山楂片|山楂条|麻薯|麻糬|锅巴|薯片",),
     "C0101", 0.85, 98),
    # C0904 板栗零食 -> C0101
    ("R111", "板栗零食->C0101",
     "category_id='C0904' and goods_name regexp ?",
     (r"板栗仁|开口笑|栗子仁",),
     "C0101", 0.85, 5),
]

def run():
    b = sqlite3.connect(BDB)
    b.execute("""create table if not exists r11_backup(
      step text, barcode text, category_id text, category_path text,
      category_source text, category_confidence real,
      quality_grade text, decision_trace text)""")
    b.commit()
    result = {"steps": {}, "fused": [], "total": 0}
    for step, rule, where, params, target, conf, expect in RULES:
        rows = c.execute(f"select barcode,category_id,category_path,category_source,category_confidence,quality_grade,decision_trace from mdm_goods where {where}", params).fetchall()
        n = len(rows)
        fuse = abs(n - expect) > expect * 0.30
        key = f"{step}.{rule}"
        samples = [r[0] for r in c.execute(
            f"select goods_name from mdm_goods where {where} order by random() limit 5", params)] if MODE == "preview" else []
        result["steps"][key] = {"hit": n, "expect": expect, "target": target, "fused": fuse,
                                "samples": samples}
        if MODE == "preview":
            continue
        if fuse or n == 0:
            result["fused"].append(key)
            continue
        b.executemany("insert into r11_backup values (?,?,?,?,?,?,?,?)",
                      [("R11",) + r for r in rows])
        b.commit()
        updates = []
        for bc, old_cid, old_path, old_src, old_conf, old_grade, old_trace in rows:
            ng = "B" if old_grade == "A" else old_grade
            if target == "C00":
                ng = "D"
                tr = json.dumps({"v": "C00", "old": old_cid, "rule": "RULE_FIX_" + step, "conf": conf}, ensure_ascii=False)
                updates.append(("C00", "/C00/", "UNCLASSIFIED", None, "D", tr, bc))
            else:
                tr = json.dumps({"v": target, "old": old_cid, "rule": "RULE_FIX_" + step, "conf": conf}, ensure_ascii=False)
                updates.append((target, paths[target], "SEMANTIC_FIX", conf, ng, tr, bc))
        c.executemany("""update mdm_goods set category_id=?,category_path=?,category_source=?,
            category_confidence=?,quality_grade=?,
            decision_trace=json_set(decision_trace,'$.CATEGORY',json(?)) where barcode=?""", updates)
        db.commit()
        result["steps"][key]["done"] = len(updates)
        result["total"] += len(updates)
    result["mode"] = MODE
    out = os.path.join(BASE, "output", "r11_result.json")
    json.dump(result, open(out, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    print(json.dumps(result, ensure_ascii=False, indent=1))

run()
