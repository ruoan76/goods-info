# -*- coding: utf-8 -*-
"""Step6：AI 裁定的桶间错分补正。
口径：复用保守回检强词典命中逻辑（top 词），但目标分类由 AI 逐词裁定，
覆盖词典"多数=污染"的假方向（如充电词→C0408 实应 C1101；服饰修饰词→C0404 实应 C1001）。
改动：category_source='SEMANTIC_FIX', conf=0.90, trace 追加 SEMANTIC_FIX_R5。
备份：data/category_snapshot_before_step6.sqlite3
"""
import sqlite3, json, os

BASE = "/data/projects/goods-info/governance"
DB = os.path.join(BASE, "output", "goods_mdm.sqlite3")
BAK = os.path.join(BASE, "data", "category_snapshot_before_step6.sqlite3")

# ---- AI 裁定词典：word -> 目标分类 ----
APPROVE = {
    # 葡萄酒系（干红/干白/进口红酒 → C0202 葡萄酒；洋酒=烈酒不收葡萄酒）
    "干红葡萄酒": "C0202", "干白葡萄酒": "C0202", "法国红酒": "C0202", "法国原瓶进": "C0202",
    "进口红酒": "C0202", "赤霞珠干红": "C0202", "解百纳干红": "C0202",
    # 白酒品牌
    "北京二锅头": "C0201", "衡水老白干": "C0201", "光良": "C0201", "泸州老窖": "C0201",
    "洋河大曲": "C0201", "双沟大曲": "C0201", "汾酒": "C0201", "西凤酒": "C0201",
    # 啤酒
    "雪花啤酒": "C0203", "崂山啤酒": "C0203", "燕京啤酒": "C0203", "哈尔滨啤酒": "C0203",
    # 洋酒品牌
    "轩尼诗": "C0205", "人头马": "C0205", "芝华士": "C0205", "杰克丹尼": "C0205",
    # 饮料
    "怡宝水": "C0902", "汁源果粒橙": "C0902", "葡萄糖补水": "C0902",
    "芒果汁饮料": "C0902", "苏打气泡水": "C0902", "冰红茶": "C0902", "绿茶饮料": "C0902",
    # 乳品
    "娃哈哈乳酸": "C0901", "三元纯牛奶": "C0901", "蒙牛纯甄": "C0901", "伊利纯牛奶": "C0901",
    # 家电/电工
    "公牛插座": "C0408", "插线板": "C0408", "排插": "C0408",
    # 充电系 → 数码配件（覆盖词典污染的 C0408 方向）
    "快速充电": "C1101", "闪充充电": "C1101", "快充苹果": "C1101", "用充电": "C1101",
    "电充电": "C1101", "充电器": "C1101", "充电线": "C1101", "数据线": "C1101",
    # 服饰（覆盖词典污染的 C0404 方向；C1001 行自然 no-op）
    "精梳棉男": "C1001", "狼共舞男": "C1001", "纯棉男": "C1001", "棉休闲男": "C1001",
    "中腰": "C1001", "原字弹": "C1001", "时尚袜": "C1001", "网眼男": "C1001",
    "士弹力棉": "C1001", "宝蕾男": "C1001", "男士竹纤维": "C1001", "代尔平": "C1001",
    "梦娜休闲": "C1001", "棉印花": "C1001", "牛仔袜": "C1001", "薄棉袜": "C1001",
    "防臭鞋垫": "C1001", "莎男士平角": "C1001", "将平角": "C1001", "弹休闲": "C1001",
    "菌除臭袜": "C1001", "纤维印花": "C1001", "港莎": "C1001", "超华": "C1001",
    "浪姿": "C1001", "垃圾袋": "C1003", "一次性手套": "C1001", "保鲜袋": "C1003",
    "保鲜膜": "C0407",
    # 食品细类
    "可脂巧克力": "C0102", "广式月饼": "C0103", "猪皮晶": "C0303", "海天山庄": "C0104",
    "珍极": "C0107", "开古": "C0903", "铁观音": "C0903", "龙井茶": "C0903", "菊花茶": "C0903",
    # OTC 药品 → 冲调保健（分类树既定归属）
    "那敏颗粒": "C0904", "解毒片": "C0904", "氨氯地平片": "C0904", "布洛芬颗粒": "C0904",
    "咳片": "C0904", "咳特灵胶囊": "C0904", "氯雷他定片": "C0904", "复方丹参片": "C0904",
    "解毒颗粒": "C0904", "胺胶囊": "C0904", "胶补血": "C0904", "感冒灵颗粒": "C0904",
    "板蓝根颗粒": "C0904", "维生素片": "C0904",
    # 文具
    "铅笔盒": "C0601", "晨光笔袋": "C0601", "爱好中性笔": "C0601", "彩色中性笔": "C0601",
    "得力中性笔": "C0601", "色水彩": "C0601", "色油画棒": "C0601", "套笔": "C0601",
    "学习用品": "C0601", "黑笔芯": "C0601", "水彩笔": "C0601", "油画棒": "C0601",
    # 玩具
    "智拼装玩具": "C0505", "玩具超": "C0505", "弹射玩具枪": "C0505", "玩具枪": "C0505",
    # 美妆
    "温碧泉": "C0401",
}

# 复用保守回检的切词与命中逻辑
import re
from collections import defaultdict, Counter
CJK = re.compile(r'[\u4e00-\u9fff]+')
STOP = set("""年级 爱好 正带 品质 正品 专用 正品行 包装 散装 袋装 盒装 礼盒 套装 组合
一包 一件 一只 一瓶 一箱 大号 小号 中号 加大 加厚 新款 新款上市 特价 促销 批发 零售
儿童 成人 学生 宝宝 婴儿 女士 男士 男女 通用 家用 办公 便携 迷你 迷你型 简约 时尚
食品 零食 小吃 特产 进口 国产 品牌 优选 精选 经典 升级 升级版 新包装 老包装
味道 口味 香味 原味 香味型 精装 简装 简易 高级 一等 优质 healthy 食品级""".split())

def grams(name, nmin=2, nmax=5):
    out = set()
    for seg in CJK.findall(name or ""):
        L = len(seg)
        if L < nmin: continue
        for n in range(nmin, nmax+1):
            for i in range(L-n+1):
                g = seg[i:i+n]
                if g not in STOP:
                    out.add(g)
    return out

def name_quality(n):
    if not n: return "EMPTY"
    s = n.strip()
    if re.fullmatch(r'[\d\W_]+', s): return "NUMERIC"
    if not CJK.search(s): return "NO_CJK"
    if max((len(x) for x in CJK.findall(s)), default=0) <= 1: return "ONE_CHAR"
    return "SEMANTIC"

def main():
    db = sqlite3.connect(DB); c = db.cursor()
    # 1) 备份将被改动的行（先算出集合）
    w2c = defaultdict(Counter)
    for name, cid in c.execute("""select goods_name, category_id from mdm_goods
                        where category_source='MAPPING' and category_confidence>=0.95
                          and category_id not in ('C0101','C0409','C00')"""):
        if not name or not cid: continue
        for g in grams(name):
            w2c[g][cid] += 1
    cand = {}
    for w, cnt in w2c.items():
        tot = sum(cnt.values())
        if tot < 12: continue
        top_cid, top_n = cnt.most_common(1)[0]
        if top_n/tot >= 0.93:
            cand[w] = (top_cid, top_n/tot, tot)
    bylen = sorted(cand.keys(), key=len, reverse=True)
    strong = {}
    for w in bylen:
        cid = cand[w][0]
        if not any((w in kept and cand[kept][0]==cid) for kept in strong):
            strong[w] = cand[w]

    ups = []
    skips = Counter()
    for bc, name, cid in c.execute("""select barcode, goods_name, category_id from mdm_goods
                      where category_source!='UNCLASSIFIED' and category_id!='C00'"""):
        if name_quality(name) != "SEMANTIC": continue
        hits = [(strong[g][2], strong[g][0], g) for g in grams(name) if g in strong]
        if not hits: continue
        hits.sort(reverse=True)
        freq, target_majority, word = hits[0]
        if word not in APPROVE: continue
        target = APPROVE[word]
        if target == cid: continue   # 已在正确分类
        ups.append((target, word, bc, cid))
    print("待修正:", len(ups), flush=True)
    flow = Counter((f, t) for t, w, bc, f in ups)
    for (f, t), n in flow.most_common(20):
        print("   %s -> %s : %d" % (f, t, n), flush=True)

    # 2) 备份
    if os.path.exists(BAK): os.remove(BAK)
    db.execute('attach database "%s" as bak' % BAK)
    c.execute("""create table bak.cat_snapshot(
        barcode TEXT PRIMARY KEY, category_id TEXT, category_path TEXT,
        category_source TEXT, category_confidence REAL)""")
    bcs = [u[2] for u in ups]
    B = 900
    for i in range(0, len(bcs), B):
        chunk = bcs[i:i+B]
        ph = ",".join("?" * len(chunk))
        c.execute("""insert into bak.cat_snapshot
            select barcode, category_id, category_path, category_source, category_confidence
            from mdm_goods where barcode in (%s)""" % ph, chunk)
    db.commit()
    print("备份完成:", c.execute("select count(*) from bak.cat_snapshot").fetchone()[0], "条", flush=True)

    # 3) 落库
    catp = {r[0]: r[1] for r in c.execute("select category_id, category_path from mdm_category")}
    rows = []
    for target, word, bc, old in ups:
        tj = json.dumps({"v": target, "old": old, "rule": "SEMANTIC_FIX_R5",
                         "how": "AI_ADJUDICATED", "word": word, "conf": 0.90}, ensure_ascii=False)
        rows.append((target, catp.get(target, ""), 0.90, tj, bc))
    # 先单条试跑验证 trace 写入
    t0 = rows[0]
    c.execute("""update mdm_goods set category_id=?, category_path=?,
        category_source='SEMANTIC_FIX', category_confidence=?,
        decision_trace=json_set(decision_trace,'$.CATEGORY',json(?))
        where barcode=?""", t0)
    db.commit()
    chk = c.execute("select category_source, decision_trace from mdm_goods where barcode=?", (t0[4],)).fetchone()
    d = json.loads(chk[1])
    assert d["CATEGORY"]["rule"] == "SEMANTIC_FIX_R5", "trace 写入校验失败"
    print("单条试跑 OK:", t0[4], flush=True)
    rest = rows[1:]
    for i in range(0, len(rest), 4000):
        c.executemany("""update mdm_goods set category_id=?, category_path=?,
            category_source='SEMANTIC_FIX', category_confidence=?,
            decision_trace=json_set(decision_trace,'$.CATEGORY',json(?))
            where barcode=?""", rest[i:i+4000])
        db.commit()
    print("落库完成:", len(rows), "条", flush=True)
    remain = c.execute("select count(*) from mdm_goods where category_source='UNCLASSIFIED'").fetchone()[0]
    total = c.execute("select count(*) from mdm_goods").fetchone()[0]
    print("覆盖率: %.2f%%" % ((total-remain)/total*100), flush=True)

if __name__ == "__main__":
    main()
