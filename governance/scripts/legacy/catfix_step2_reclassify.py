# -*- coding: utf-8 -*-
"""Step2 v2: 语义重分类（含熔断修正）
v1 教训：锚点词无主品类裁决，"益生菌面包"被误纠到保健食品。
v2 修正（类人判断规则落地）：
1) 成分类锚点移除多态词（益生菌/阿胶），保留剂型明确的（维生素/钙片/口服液等）
2) C1201 锚点额外硬保护：名称含食品主品类词(FOOD_WORDS)则失效，除非同时含剂型词
3) 通用主品类保护：命中达标统计词(purity>=0.85, freq>=50)且目标与锚点冲突 → 锚点失效
4) 大桶内统计词纠正：purity>=0.93(同大类)/0.95(跨大类)，统计词与锚点冲突时统计词赢
5) 多词内部冲突弃权保留；trace 用 json_set 写 old 值
"""
import sqlite3, json, re, os, sys, time
from collections import defaultdict, Counter
sys.path.insert(0, os.path.dirname(__file__))
import config as C

MIN_WORD_FREQ = 12
MIN_PURITY = 0.93
CROSS_PURITY = 0.95
PROTECT_PURITY = 0.85
PROTECT_FREQ = 50
CJK = re.compile(r'[\u4e00-\u9fff]+')
DOSAGE = re.compile(r'片|胶囊|丸|口服液|颗粒|冲剂|含片|软胶囊|泡腾|粉剂')
FOOD_WORDS = set("""面包 饼干 糕点 蛋糕 酸奶 牛奶 饮料 枣 糖 蜂蜜 坚果 薯片 方便面 面条 粥
奶粉 麦片 咖啡 燕麦 藕粉 豆奶 雪饼 仙贝 薯条 山楂 蜜饯 果冻 夹心 糖果 巧克力 乳酸 豆干
肉干 肉脯 海苔 瓜子 花生 核桃 馒头 包子 汤圆 饺子 火腿肠 香肠 凤爪 果汁 汽水 可乐 奶茶
苏打 棒糖 泡芙 蛋卷 米饼 锅巴 沙琪玛 麻花 月饼 粽子 汤料 调料 酱油 醋 鸡精 味精""".split())
BIG_BUCKETS = {"C0101", "C0409"}
ZOMBIES = {"C0001","C0002","C0003","C0004","C0005","C0006","C0007","C0008","C0009"}

STOP = set("""年级 爱好 正带 品质 正品 专用 正品行 包装 散装 袋装 盒装 礼盒 套装 组合
一包 一件 一只 一瓶 一箱 大号 小号 中号 加大 加厚 新款 上市 特价 促销 批发 零售
儿童 成人 学生 宝宝 婴儿 女士 男士 男女 通用 家用 办公 便携 迷你 简约 时尚
食品 零食 小吃 特产 进口 国产 品牌 优选 精选 经典 升级 味道 口味 香味 原味 精装 简装 高级 优质
老包装 新包装 一等 食品级""".split())

ANCHOR = {}
def _set(words, cat):
    for w in words.split(): ANCHOR[w] = cat
_set("内裤 男袜 女袜 袜子 手套 拖鞋 背心 泳衣 泳裤 帽子 围巾 凉鞋 鞋垫 文胸 秋裤", "C1001")
_set("毛巾 浴巾 床单 被套 枕头 四件套 毛毯 枕套 凉席 蚊帐", "C1002")
_set("购物袋 收纳袋 保鲜袋 垃圾袋 钱包 手提袋 密实袋", "C1003")
_set("手机壳 数据线 充电器 充电宝 钢化膜 耳机 手机膜", "C1101")
_set("螺丝 扳手 钳子 电钻 钢丝球 百洁布 拖把 扫把 扫帚 抹布 簸箕", "C1102")
_set("维生素 钙片 鱼油 蛋白粉 口服液 DHA 褪黑素", "C1201")
_set("打火机 烟嘴 烟灰缸", "C0700")

def grams(name):
    out = set()
    for seg in CJK.findall(name or ""):
        L = len(seg)
        if L < 2: continue
        for n in range(2, 6):
            for i in range(L - n + 1):
                g = seg[i:i+n]
                if g not in STOP: out.add(g)
    return out

def main():
    t0 = time.time()
    db = sqlite3.connect(C.RESULT_DB); cur = db.cursor()
    catpath = {r[0]: r[1] for r in cur.execute("select category_id,category_path from mdm_category")}
    def top(cid):
        p = catpath.get(cid, "")
        return p.split("/")[1] if p.startswith("/") and len(p) > 1 else ""

    print("[1/4] 构建保守统计词典...", flush=True)
    w2c = defaultdict(Counter)
    excl = ",".join("'%s'"%x for x in BIG_BUCKETS|ZOMBIES|{"C00"})
    for name, cid in cur.execute(f"""select goods_name, category_id from mdm_goods
        where category_source='MAPPING' and category_confidence>=0.95
          and category_id not in ({excl})"""):
        if not name or not cid: continue
        for g in grams(name):
            w2c[g][cid] += 1
    cand = {}
    for w, cnt in w2c.items():
        tot = sum(cnt.values())
        if tot < MIN_WORD_FREQ: continue
        tc, tn = cnt.most_common(1)[0]
        if tn / tot >= MIN_PURITY: cand[w] = (tc, tn / tot, tot)
    strong = {}
    for w in sorted(cand, key=len, reverse=True):
        cid = cand[w][0]
        if not any(w in kept and cand[kept][0] == cid for kept in strong):
            strong[w] = cand[w]
    print("    统计强词: %d" % len(strong), flush=True)

    print("[2/4] 执行重分类(v2 裁决)...", flush=True)
    updates = []; stats = Counter(); flow = defaultdict(Counter); samples_anchor_food = []
    for bc, name, cid in cur.execute(f"""select barcode, goods_name, category_id from mdm_goods
        where category_source!='UNCLASSIFIED' and category_id!='C00'
          and category_id not in ({",".join("'%s'"%z for z in ZOMBIES)})"""):
        if not name: continue
        gs = grams(name)
        in_big = cid in BIG_BUCKETS
        # 统计词命中（全商品计算：大桶内可纠正，其他仅作主品类保护）
        hits = [(strong[g][2] * strong[g][1], strong[g][0], strong[g][1], g) for g in gs if g in strong]
        lex_best = None
        if hits:
            hits.sort(reverse=True)
            s0, t0_, p0, w0 = hits[0]
            if len(hits) > 1 and hits[1][1] != t0_ and s0 < hits[1][0] * 1.3:
                stats["conflict_skip"] += 1
                continue
            lex_best = (t0_, p0, w0)
        # 主品类证据（保护语境）
        lex_protect = (lex_best[0], lex_best[1], lex_best[2]) if (lex_best and lex_best[1] >= PROTECT_PURITY and strong[lex_best[2]][2] >= PROTECT_FREQ) else None
        # 锚点命中
        ah = [(ANCHOR[g], len(g), g) for g in gs if g in ANCHOR]
        anchor = None
        if ah:
            ah.sort(reverse=True)
            at, wl, aw = ah[0]
            second = [a for a in ah if a[0] != at]
            if second and wl < second[0][1] * 0.8:  # 长度接近且目标不同 → 弃权
                stats["conflict_skip"] += 1
                continue
            anchor = (at, aw)
        target = word = None; conf = 0.0; how = None
        # ---- 裁决 ----
        if anchor:
            a_ok = True
            # C1201 硬保护：食品词失效，除非剂型词
            if anchor[0] == "C1201":
                if any(f in name for f in FOOD_WORDS) and not DOSAGE.search(name):
                    a_ok = False
                    if len(samples_anchor_food) < 50:
                        samples_anchor_food.append({"name": name, "word": anchor[1]})
            # 通用主品类保护
            if a_ok and lex_protect and lex_protect[0] != anchor[0]:
                a_ok = False
            if a_ok and anchor[0] != cid:
                target, word, conf, how = anchor[0], anchor[1], 0.90, "ANCHOR"
        if target is None and in_big and lex_best:
            t_, p_, w_ = lex_best
            need = CROSS_PURITY if top(t_) != top(cid) else MIN_PURITY
            if t_ != cid and p_ >= need:
                target, word, conf, how = t_, w_, round(p_, 3), "LEXICON"
        if target:
            updates.append((target, conf,
                json.dumps({"v": target, "old": cid, "rule": "SEMANTIC_FIX",
                            "how": how, "word": word, "conf": conf}, ensure_ascii=False), bc))
            stats[how] += 1
            flow[cid][target] += 1

    print("    待更新: %d (锚点 %d / 词典 %d / 冲突弃权 %d)" % (
        len(updates), stats["ANCHOR"], stats["LEXICON"], stats["conflict_skip"]), flush=True)

    print("[3/4] 落库...", flush=True)
    catp = {r[0]: r[1] for r in cur.execute("select category_id,category_path from mdm_category")}
    B = 4000
    for i in range(0, len(updates), B):
        chunk = updates[i:i+B]
        cur.executemany("""update mdm_goods set category_id=?, category_path=?,
            category_source='SEMANTIC_FIX', category_confidence=?,
            decision_trace=json_set(decision_trace,'$.CATEGORY',json(?)) where barcode=?""",
            [(t, catp.get(t, ""), c, tj, bc) for t, c, tj, bc in chunk])
        db.commit()
        print("    %d/%d" % (min(i+B, len(updates)), len(updates)), flush=True)

    result = {"strong_words": len(strong), "anchor_words": len(ANCHOR),
        "total_fixed": len(updates), "by_anchor": stats["ANCHOR"], "by_lexicon": stats["LEXICON"],
        "conflict_skips": stats["conflict_skip"],
        "c1201_protected_samples": samples_anchor_food[:30],
        "flow_top": [{"from": k, "to": [{"cat": t, "n": n} for t, n in sorted(v.items(), key=lambda x: -x[1])[:8]]}
                     for k, v in sorted(flow.items(), key=lambda x: -sum(x[1].values()))[:15]],
        "elapsed_sec": round(time.time() - t0, 1)}
    json.dump(result, open(os.path.join(C.OUTPUT, "catfix_step2_result.json"), "w", encoding="utf-8"),
              ensure_ascii=False, indent=2)
    print("完成: 纠正 %d 条, 用时 %.1fs" % (len(updates), time.time() - t0), flush=True)

if __name__ == "__main__":
    main()
