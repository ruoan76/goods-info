# -*- coding: utf-8 -*-
"""R9 杂项桶专项：C0409/C0101 名称级语义迁移 + 长尾模式定向修复
用法: python3 r9_fix.py preview   # 只读预览各规则命中量
      python3 r9_fix.py exec      # 备份后落库
"""
import sqlite3, json, os, re, sys

BASE = "/data/projects/goods-info/governance"
DB = os.path.join(BASE, "output", "goods_mdm.sqlite3")
BDB = os.path.join(BASE, "output", "r8_step_backup.sqlite3")  # 共用备份库
MODE = sys.argv[1] if len(sys.argv) > 1 else "preview"

db = sqlite3.connect(DB); c = db.cursor()
db.create_function("REGEXP", 2, lambda pat, s: re.search(pat, s or "") is not None)
paths = dict(c.execute("select category_id, '/'||parent_id||'/'||category_id||'/' from mdm_category where category_level=2"))

# ============ 规则定义 ============
# (step, rule, where(不含排除全局), target, conf, grade_rule)  mark_d 表示转 D
R = []
# ---- C0409 杂项迁移（判词从特定到一般，逐条命中即迁）----
C09 = "category_id='C0409'"
R += [
 ("R91", "药品->D",
  f"{C09} and goods_name regexp ?",
  (r"霉素|西林|感冒|退烧|止咳|藿香|碘伏|分散片|创可贴|体温计|阿莫西林|布洛芬|炎平|口服液|胶囊",), "D", 0, "D"),
 ("R91", "日化洗护->C0401",
  f"{C09} and goods_name regexp ?",
  (r"牙膏|牙刷|洗发|润发|护发|沐浴|香皂|药皂|洗手液|护手|润手|面霜|乳液|爽肤|精华|防晒|唇膏|粉饼|化妆品|剃须|胡须|眉刀|指甲|香水|花露水|洗面|啫喱|发胶|发蜡|染发",), "C0401", 0.88, "G"),
 ("R91", "纸品->C0402",
  f"{C09} and goods_name regexp ?",
  (r"抽纸|卷纸|卫生纸|餐巾|面巾纸|湿巾|手帕纸|原木浆纸",), "C0402", 0.9, "G"),
 ("R91", "卫生巾->C0403",
  f"{C09} and goods_name regexp ?",
  (r"卫生巾|护垫",), "C0403", 0.92, "G"),
 ("R91", "奶瓶奶嘴->C0504",
  f"{C09} and goods_name regexp ?",
  (r"奶嘴|奶瓶|吸奶器|安抚",), "C0504", 0.88, "G"),
 ("R91", "服饰->C1001",
  f"{C09} and goods_name regexp ? and goods_name not regexp ?",
  (r"内裤|裤头|秋衣|秋裤|保暖内衣|棉毛衫|拖鞋|棉拖|凉拖|鞋垫|运动鞋|球鞋|布鞋|皮鞋|童鞋|凉鞋|板鞋|雪地靴|胸罩|文胸|内衣|毛衣|围巾|手套|丝袜|休闲鞋|老北京布鞋|拖鞋",
   r"皂|洗衣"), "C1001", 0.9, "G"),
 ("R91", "数码->C1101",
  f"{C09} and goods_name regexp ?",
  (r"电池|数据线|充电线|耳机|充电宝|手机壳|手机膜|钢化膜|鼠标|键盘|U盘|优盘",), "C1101", 0.85, "G"),
 ("R91", "家电->C0408",
  f"{C09} and goods_name regexp ? and goods_name not regexp ?",
  (r"插线板|插座|插头|电热毯|电吹风|吹风机|台灯|灯泡|灯管|灯头|手电|头灯|电饭锅|电水壶|热水壶|闹钟|挂钟|风扇|暖手宝|热水袋", r"蚊香"), "C0408", 0.85, "G"),
 ("R91", "蚊香->C0405",
  f"{C09} and goods_name regexp ?",
  (r"蚊香|电蚊香",), "C0405", 0.9, "G"),
 ("R91", "五金->C1102",
  f"{C09} and goods_name regexp ?",
  (r"胶布|绝缘|扳手|螺丝刀|螺丝批|钳子|锤|钉子|膨胀管|卷尺|胶枪|美工刀",), "C1102", 0.85, "G"),
 ("R91", "食品糕点->C0103",
  f"{C09} and goods_name regexp ?",
  (r"饼干|蛋糕|面包|糕点|沙琪玛|锅巴|薄脆",), "C0103", 0.85, "G"),
 ("R91", "糖果->C0102",
  f"{C09} and goods_name regexp ? and goods_name not regexp ?",
  (r"糖果|口香糖|槟榔|酥糖|棒棒糖|奶糖", r"口罩"), "C0102", 0.85, "G"),
 ("R91", "方便速食->C0105",
  f"{C09} and goods_name regexp ?",
  (r"方便面|桶面|泡面|酸辣粉|速食粥|自热锅|自热米饭|粉丝桶",), "C0105", 0.88, "G"),
 ("R91", "卤味肉食->C0104",
  f"{C09} and goods_name regexp ?",
  (r"火腿肠|肉干|凤爪|鸡爪|鸭脖|卤蛋|牛肉干|鱼干|肉脯|豆干|鸭翅|鸭掌",), "C0104", 0.85, "G"),
 ("R91", "坚果炒货->C0104",
  f"{C09} and goods_name regexp ? and goods_name not regexp ?",
  (r"花生|瓜子|薯片|山楂片|话梅|蜜饯|开心果|松子", r"油"), "C0104", 0.85, "G"),
 ("R91", "文具->C0601",
  f"{C09} and goods_name regexp ?",
  (r"笔袋|中性笔|圆珠笔|铅笔|钢笔|笔芯|橡皮|像皮|修正带|修正液|笔记本|作业本|作文本|练习本|字帖|蜡笔|水彩笔|书皮|日记本",), "C0601", 0.88, "G"),
 ("R91", "玩具->C0505",
  f"{C09} and goods_name regexp ?",
  (r"玩具|公仔|玩偶|积木|气球|泡泡水|陀螺|悠悠球|风筝|弹珠|魔方|飞盘",), "C0505", 0.88, "G"),
 ("R91", "茶->C0903",
  f"{C09} and goods_name regexp ?",
  (r"绿茶|红茶|铁观音|普洱|茶叶|菊花茶|龙井|毛尖",), "C0903", 0.85, "G"),
]
# ---- C0101 杂项迁移 ----
C01 = "category_id='C0101'"
R += [
 ("R92", "文具->C0601",
  f"{C01} and goods_name regexp ? and goods_name not regexp ?",
  (r"可擦笔|像皮|橡皮|中性笔|圆珠笔|钢笔|笔芯|修正带|笔袋|铅笔|墨囊", r"橡皮糖|糖"), "C0601", 0.88, "G"),
 ("R92", "调味->C0107",
  f"{C01} and goods_name regexp ? and goods_name not like '%味%'",
  (r"调味料|复合调味料|蘸料|腌料|烧烤料|桂花酱|沙拉酱|番茄酱|辣椒酱|豆瓣酱|甜面酱|蚝油|酱油|米醋|香醋",), "C0107", 0.88, "G"),
 ("R92", "美发->C0401",
  f"{C01} and goods_name regexp ?",
  (r"啫喱水|发胶|发蜡|弹力素|焗油|染发|烫发",), "C0401", 0.88, "G"),
 ("R92", "厨具餐具->C0407",
  f"{C01} and goods_name regexp ?",
  (r"不粘锅|炒锅|煎锅|汤锅|奶锅|蒸锅|饭盒|餐具|筷子|汤勺",), "C0407", 0.85, "G"),
 ("R92", "玩具->C0505",
  f"{C01} and goods_name regexp ?",
  (r"魔幻剑|玩具|水枪|泡泡枪|陀螺",), "C0505", 0.85, "G"),
 ("R92", "日用品->C0409",
  f"{C01} and goods_name regexp ?",
  (r"垃圾袋|保鲜袋|打火机|电池|纸杯|香皂|洗衣皂",), "C0409", 0.85, "G"),
]
# ---- R93 长尾定向 ----
R += [
 ("R93", "面条挂面->C0106",
  "category_id='C0105' and goods_name regexp ? and goods_name not regexp ?",
  (r"挂面|面条|龙须面|油泼面|拉条子", r"桶面|方便面|泡面|拉面"), "C0106", 0.88, "G"),
 ("R93", "桶面滞留C03->C0105",
  "substr(category_id,1,3)='C03' and goods_name regexp ?",
  (r"桶面|方便面|泡面",), "C0105", 0.9, "G"),
 ("R93", "酱料底料->C0107",
  "category_id in ('C0303','C0304') and goods_name regexp ? and goods_name not regexp ?",
  (r"底料|蘸料|酱", r"肠|脯|脆|味|酱[猪牛羊鸡鸭肘皮耳]|卤|扒"), "C0107", 0.85, "G"),
 ("R93", "卫生巾滞留C0504->C0403",
  "category_id='C0504' and goods_name regexp ?",
  (r"卫生巾|护垫",), "C0403", 0.92, "G"),
 ("R93", "电池滞留C0603/C0409->C1101",
  "category_id='C0603' and goods_name regexp ?",
  (r"电池",), "C1101", 0.85, "G"),
 ("R93", "真药品滞留C0904/C1201->D",
  "category_id in ('C0904','C1201') and goods_name regexp ? and goods_name not regexp ?",
  (r"霉素|阿莫西林|布洛芬|感冒|退烧|止咳|藿香|碘伏|分散片|缓释片|罗红", r"保健|维生素"),
  "D", 0, "D"),
 ("R93", "清凉油风油精->C0401",
  "category_id in ('C0904','C1201') and goods_name regexp ?",
  (r"清凉油|风油精|红花油|薄荷膏|万花油",), "C0401", 0.85, "G"),
 ("R93", "充电配件滞留C0603->C1101",
  "category_id='C0603' and goods_name regexp ? and goods_name not regexp ?",
  (r"充电|数据线|毫安|耳机", r"灯"), "C1101", 0.85, "G"),
 ("R93", "茶滞留C0501->C0903",
  "category_id='C0501' and goods_name regexp ?",
  (r"绿茶|红茶|茶叶|铁观音|普洱|菊花茶",), "C0903", 0.85, "G"),
 ("R93", "豆浆咖啡麦片滞留C0501->C0904",
  "category_id='C0501' and goods_name regexp ?",
  (r"豆浆|咖啡|麦片",), "C0904", 0.85, "G"),
 ("R93", "洗衣香皂滞留C0404->C0401",
  "category_id='C0404' and goods_name regexp ? and goods_name not like '%洗衣%'",
  (r"香皂|药皂|手工皂",), "C0401", 0.88, "G"),
 ("R93", "裤类滞留C04->C1001",
  "substr(category_id,1,3)='C04' and goods_name regexp ? and goods_name not regexp ?",
  (r"内裤|裤头|裤衩|打底裤|秋裤|短裤|长裤|牛仔裤", r"尿裤|纸尿|裤子"),
  "C1001", 0.88, "G"),
]

# ============ 执行 ============
def main():
    result = {"mode": MODE, "steps": {}}
    if MODE == "exec":
        b = sqlite3.connect(BDB)
        b.execute("""create table if not exists r9_backup(
          step text, barcode text, category_id text, category_path text,
          category_source text, category_confidence real,
          quality_grade text, decision_trace text)""")
        b.commit()
    total = 0
    for step, rule, where, params, target, conf, kind in R:
        rows = c.execute(f"select barcode,category_id,category_path,category_source,category_confidence,quality_grade,decision_trace from mdm_goods where {where}", params).fetchall()
        n = len(rows)
        if n == 0:
            result["steps"][f"{step}:{rule}"] = {"hit": 0}
            continue
        if MODE == "preview":
            result["steps"][f"{step}:{rule}"] = {"hit": n, "target": target}
            # 每条规则附 3 个样例（预览用）
            samp = c.execute(f"select goods_name from mdm_goods where {where} limit 3", params).fetchall()
            result["steps"][f"{step}:{rule}"]["samples"] = [s[0] for s in samp]
            continue
        # exec：备份 + 落库
        b.executemany("insert into r9_backup values (?,?,?,?,?,?,?,?)", [(step,) + r for r in rows]); b.commit()
        updates = []
        rlabel = step.upper().replace("-", "")
        for bc, old_cid, old_path, old_src, old_conf, old_grade, old_trace in rows:
            if kind == "D":
                updates.append(("C00", "/C00/", "UNCLASSIFIED", None, "D",
                                json.dumps({'v': 'C00', 'old': old_cid, 'rule': rlabel, 'conf': 0}, ensure_ascii=False), bc))
            else:
                ng = 'B' if old_grade == 'A' else old_grade
                updates.append((target, paths[target], "SEMANTIC_FIX", conf, ng,
                                json.dumps({'v': target, 'old': old_cid, 'rule': rlabel, 'conf': conf}, ensure_ascii=False), bc))
        c.executemany("""update mdm_goods set category_id=?,category_path=?,category_source=?,
            category_confidence=?,quality_grade=?,
            decision_trace=json_set(decision_trace,'$.CATEGORY',json(?)) where barcode=?""", updates)
        db.commit()
        result["steps"][f"{step}:{rule}"] = {"hit": n, "target": target, "done": len(updates)}
        total += len(updates)
    if MODE == "exec":
        b.close()
    result["total_done"] = total
    json.dump(result, open(os.path.join(BASE, "output", f"r9_{MODE}_result.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    print(json.dumps(result["steps"], ensure_ascii=False, indent=1))
    print("TOTAL:", total)
main()
