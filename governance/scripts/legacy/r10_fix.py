# -*- coding: utf-8 -*-
"""R10 P1 判词批量修复：第三轮检查发现的 12 项错分模式。
用法: python3 r10_fix.py preview | exec
保障: r8_step_backup.sqlite3/r10_backup 快照 + trace 留痕 + 等级联动(A->B) + 熔断(±30%)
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
    # 1. C0409 口罩 -> C0403
    ("R101", "口罩->C0403",
     "category_id='C0409' and goods_name like '%口罩%'", (), "C0403", 0.95, 9145),
    # 2. C0101 炒货坚果 -> C0104（排除油/酥/粉类零食与制品）
    ("R101", "炒货坚果->C0104",
     """category_id='C0101' and goods_name regexp ? and goods_name not regexp ?""",
     (r"香瓜子|瓜子|花生米|腰果|核桃仁|开心果|碧根果|巴旦木|夏威夷果|松子|杏仁|白芝麻", r"海苔|夹心|油|酥|粉|露|乳|糕|饼|糖"),
     "C0104", 0.88, 9800),
    # 3. C0101 面条米面杂粮 -> C0106（排除零食化形态）
    ("R101", "面条米面->C0106",
     """category_id='C0101' and goods_name regexp ? and goods_name not regexp ?""",
     (r"挂面|直面|面条|河粉|杂粮|高粱米|玉米糁|荞麦|藜麦|八宝粥米", r"锅巴|脆|米饼|雪饼|仙贝|膨化|酥|味|拉面|米线"),
     "C0106", 0.85, 2500),
    # 4. C0408 数码配件滞留 -> C1101（排除灯具）
    ("R101", "数码配件->C1101",
     """category_id='C0408' and goods_name regexp ? and goods_name not regexp ?""",
     (r"数据线|充电线|快充|毫安|充电宝|手机壳|钢化膜|耳机|充电头|充电器", r"灯"),
     "C1101", 0.92, 3100),
    # 5. C0406 牙刷滞留 -> C0401
    ("R101", "牙刷->C0401",
     "category_id='C0406' and goods_name like '%牙刷%'", (), "C0401", 0.9, 3100),
    # 6. C0101 茶叶 -> C0903（排除零食化）
    ("R101", "茶叶->C0903",
     """category_id='C0101' and goods_name regexp ? and goods_name not regexp ?""",
     (r"红茶|绿茶|茉莉花茶|龙井|毛尖|铁观音|普洱|乌龙茶|茶叶|茶包|白茶|菊花茶", r"味|奶茶|饼|糕|糖|酥|饮料|蛋"),
     "C0903", 0.88, 2200),
    # 7. 全库茶叶散布 -> C0903（排除烟区/C0903自身/含味零食）
    ("R101", "茶叶散布->C0903",
     """category_id!='C0903' and substr(category_id,1,3)!='C07' and category_id!='C00'
        and goods_name regexp ? and goods_name not regexp ?""",
     (r"龙井|毛尖|铁观音|正山小种|信阳红|大红袍|碧螺春|茉莉花茶", r"味|奶茶|饼|糕|糖|酥|霜|酒|精酿|汤料|火锅"),
     "C0903", 0.88, 1600),
    # 8. C0404 服饰滞留 -> C1001
    ("R101", "服饰->C1001",
     "category_id='C0404' and goods_name regexp ?",
     (r"T恤|衬衫|裤子|上衣|外套|卫衣|毛衣|文胸|打底裤|秋衣|秋裤",),
     "C1001", 0.9, 270),
    # 9. C0901 饮料滞留 -> C0902（排除乳制品）
    ("R101", "饮料->C0902",
     """category_id='C0901' and goods_name regexp ? and goods_name not regexp ?""",
     (r"果汁|山楂汁|汽水|可乐|椰汁|杏仁露|饮品|饮料", r"牛奶|酸奶|乳|奶粉"),
     "C0902", 0.88, 1250),
    # 10a. C0101 糖类 -> C0106（红糖白糖等归粮油调味口径，与 C0106 现状一致）
    ("R101", "糖->C0106",
     "category_id='C0101' and goods_name regexp ? and goods_name not regexp ?",
     (r"红糖|白糖|冰糖|赤砂糖|绵白糖|白砂糖|黑糖", r"杨梅|葫芦|球|蜜桔|桔|罐|梅|片|味|酥|糕"),
     "C0106", 0.85, 2400),
    # 10b. C0101 调味油/粉 -> C0107
    ("R101", "调味红油花椒->C0107",
     "category_id='C0101' and goods_name regexp ?",
     (r"红油$|花椒面|辣椒面|辣椒油|五香粉|孜然粉",),
     "C0107", 0.85, 130),
    # 11. C0101 干货 -> C0106（排除零食化）
    ("R101", "干货->C0106",
     """category_id='C0101' and goods_name regexp ? and goods_name not regexp ?""",
     (r"银耳|木耳|腐竹|黄花菜|粉条|粉丝|香菇|海带|紫菜|虾皮|干贝", r"木耳菜|脆|味|酥|羹|藕粉|汤|卷"),
     "C0106", 0.85, 4100),
    # 12. C0101 奶贝奶片 -> C0901
    ("R101", "奶贝奶片->C0901",
     "category_id='C0101' and goods_name regexp ?",
     (r"奶贝|奶片",),
     "C0901", 0.88, 1170),
    # 13. C0101 日化残留 -> C0401
    ("R101", "日化残留->C0401",
     "category_id='C0101' and goods_name regexp ?",
     (r"花露水|儿童霜|润肤霜|面霜$|牙膏|牙刷",),
     "C0401", 0.9, 860),
    # 14. C0101 非零食杂项 -> C0408/C0409
    ("R101", "小夜灯手电->C0408",
     "category_id='C0101' and goods_name regexp ? and goods_name not like '%糖%'",
     (r"小夜灯|手电筒|台灯",),
     "C0408", 0.85, 140),
    ("R101", "衣柜收纳->C0409",
     "category_id='C0101' and goods_name like '%衣柜%' and goods_name not like '%香水%'", (), "C0409", 0.85, 1),
    # 15a. C0409 厨具残留 -> C0407
    ("R101", "厨具->C0407",
     "category_id='C0409' and goods_name regexp ?",
     (r"炒锅|蒸锅|汤锅|奶锅|煎锅|砂锅|菜刀|桑刀|菜板|锅具",),
     "C0407", 0.9, 800),
    # 15b. C0409 洗衣皂露 -> C0404
    ("R101", "洗衣皂露->C0404",
     "category_id='C0409' and goods_name regexp ?",
     (r"洗衣皂|洗衣饼|皂露",),
     "C0404", 0.9, 300),
    # 15c. C0409 数码残留 -> C1101
    ("R101", "数码残留->C1101",
     """category_id='C0409' and goods_name regexp ? and goods_name not regexp ?""",
     (r"充电|数据线|音箱|耳机|蓝牙", r"灯|蚊拍"),
     "C1101", 0.88, 500),
    # 15d. C0409 药品类 -> D（保留字段可复活）
    ("R101", "药品->D",
     "category_id='C0409' and goods_name regexp ?",
     (r"风油精|清凉油|红花油|冷敷凝胶|碘伏|创可贴|藿香正气|体温计|感冒药",),
     "C00", 0.9, 450),
    # 15e. C0409 爬行垫 -> C0505
    ("R101", "爬行垫->C0505",
     "category_id='C0409' and goods_name like '%爬行垫%'", (), "C0505", 0.9, 12),
    # 15f. C0409 山楂食品 -> C0101（排除酒）
    ("R101", "山楂食品->C0101",
     """category_id='C0409' and goods_name regexp ? and goods_name not like '%酒%' and goods_name not like '%丸%'""",
     (r"山楂|山揸",),
     "C0101", 0.85, 125),
    # 16a. C0402 折纸 -> C0601
    ("R101", "折纸->C0601",
     "category_id='C0402' and goods_name regexp ?",
     (r"折纸|彩纸|手工纸|皱纹纸|卡纸",),
     "C0601", 0.9, 640),
    # 16b. C0603 内存卡/U盘 -> C1101
    ("R101", "内存卡->C1101",
     "category_id='C0603' and goods_name regexp ?",
     (r"内存卡|存储卡|TF卡|U盘|读卡器",),
     "C1101", 0.92, 150),
    # 16c. C0401 卫生巾 -> C0403
    ("R101", "卫生巾->C0403",
     "category_id='C0401' and goods_name like '%卫生巾%'", (), "C0403", 0.92, 145),
    # 16d. C0202 罐头 -> C0101（水果罐头）
    ("R101", "罐头->C0101",
     "category_id='C0202' and goods_name like '%罐头%' and goods_name not regexp ?",
     (r"猫|狗|宠物",), "C0101", 0.88, 25),
    # 16e. C0104 方便面 -> C0105
    ("R101", "方便面->C0105",
     "category_id='C0104' and goods_name regexp ?",
     (r"方便面|泡面|桶面|干拌面|碗面|拉面$|拌面",),
     "C0105", 0.88, 80),
    # 16f. C0504 童鞋 -> C1001
    ("R101", "童鞋->C1001",
     "category_id='C0504' and goods_name like '%童鞋%'", (), "C1001", 0.9, 13),
    # 16g. C0902 粉条 -> C0106
    ("R101", "粉条->C0106",
     "category_id='C0902' and goods_name like '%粉条%'", (), "C0106", 0.88, 5),
]

def run():
    b = sqlite3.connect(BDB)
    b.execute("""create table if not exists r10_backup(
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
        samples = [r[1] for r in c.execute(
            f"select barcode,goods_name from mdm_goods where {where} order by random() limit 5", params)] if MODE == "preview" else []
        result["steps"][key] = {"hit": n, "expect": expect, "target": target, "fused": fuse,
                                "samples": samples}
        if MODE == "preview":
            continue
        if fuse or n == 0:
            result["fused"].append(key)
            continue
        b.executemany("insert into r10_backup values (?,?,?,?,?,?,?,?)",
                      [("R10",) + r for r in rows])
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
    out = os.path.join(BASE, "output", "r10_result.json")
    json.dump(result, open(out, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    print(json.dumps(result, ensure_ascii=False, indent=1))

run()
