# -*- coding: utf-8 -*-
"""第四轮未分类识别：R4专家词典（含R3复查修正）+ 放宽品牌词典(purity>=0.85)。"""
import sqlite3, json, re, sys, time
from collections import defaultdict, Counter
sys.path.insert(0, 'scripts')
import config as C
from catfix_step4_round3 import grams_of, CJK_RUN, GENERIC_STOP

t0 = time.time()

# R3复查修正(长词覆盖错误粒度) + R4新裁定
EXPERT4 = {
    # R3复查修正
    '调料缸':('C0407',.75),'调料盒':('C0407',.75),'火锅丸子':('C0305',.7),
    # 坚果蜜饯肉干 C0104
    '腰果':('C0104',.75),'果干':('C0104',.75),'情人梅':('C0104',.75),'人梅':('C0104',.7),
    '乌梅':('C0104',.75),'大枣':('C0104',.7),'黄桃':('C0104',.65),'青豆':('C0104',.75),
    # 饼干糕点 C0103
    '桃酥':('C0103',.75),'小馒头':('C0103',.7),'小馒':('C0103',.7),'酥饼':('C0103',.7),
    '烧饼':('C0103',.6),
    # 糖果 C0102
    '含片':('C0102',.6),
    # 零食 C0101
    '肉串':('C0101',.6),'鳕鱼':('C0101',.6),'紫薯':('C0101',.65),'肉丸':('C0305',.6),
    '丸子':('C0305',.6),
    # 酒/饮料/茶
    '红酒':('C0202',.8),'可乐':('C0902',.8),'茶叶':('C0903',.75),
    # 调味 C0107
    '陈醋':('C0107',.85),'胡椒':('C0107',.7),'花椒':('C0107',.7),'豆瓣':('C0107',.75),
    '鸡精':('C0107',.8),'咸菜':('C0107',.65),
    # 粮油 C0106 / 方便 C0105
    '面粉':('C0106',.8),'大豆':('C0106',.7),'龙须':('C0106',.6),'米线':('C0105',.7),
    # 乳品/保健
    '奶酪':('C0901',.65),'婴儿配方':('C0501',.7),'婴儿配':('C0501',.7),
    '蛋白质粉':('C0904',.6),
    # 美容洗护 C0401
    '眼影':('C0401',.85),'修眉刀':('C0401',.8),'修眉':('C0401',.75),'眉刀':('C0401',.75),
    '浴盐':('C0401',.75),'木梳':('C0401',.7),
    # 纸品/女性 C0402/C0403
    '棉棒':('C0402',.65),'夜用':('C0403',.65),'网面':('C0403',.6),
    # 清洁 C0405/C0406
    '洗碗':('C0406',.6),'蝇拍':('C0406',.7),'苍蝇拍':('C0406',.7),'蝇香':('C0405',.65),
    '苍蝇':('C0406',.6),
    # 日用品 C0409
    '塑料盆':('C0409',.7),'雨衣':('C0409',.7),'置物':('C0409',.6),
    '整理箱':('C0409',.8),'整理':('C0409',.65),'座便':('C0409',.7),'牙杯':('C0409',.7),
    '办公杯':('C0409',.65),'眼镜':('C0409',.6),'手表':('C0409',.6),'紫砂':('C0409',.6),
    '护膝':('C0409',.6),'水枪':('C0505',.8),
    # 厨具 C0407
    '漏勺':('C0407',.8),'汤勺':('C0407',.8),'方盘':('C0407',.7),
    # 家电 C0408
    '暖手':('C0408',.6),
    # 玩具/文具/礼品/办公
    '拼装':('C0505',.8),'悠悠':('C0505',.7),'尤尼克斯':('C0505',.65),
    '阅读':('C0601',.85),'年级':('C0601',.85),'英语':('C0601',.8),'皮本':('C0601',.75),
    '削笔':('C0601',.75),'订书':('C0601',.75),'双面胶':('C0601',.75),'密码':('C0601',.6),
    '贴画':('C0601',.65),'长尾':('C0601',.65),'便利':('C0601',.75),
    '子弹头':('C0601',.65),'档案':('C0603',.7),'象棋':('C0602',.65),
    # 烟具 C0700
    '火机':('C0700',.8),
    # 纺织 C1002 / 服饰 C1001
    '枕巾':('C1002',.75),'女拖':('C1001',.75),'女裤':('C1001',.75),'体裤':('C1001',.6),
}

def main():
    db = sqlite3.connect(C.RESULT_DB)
    cur = db.cursor()
    catp = {r[0]: r[1] for r in cur.execute("select category_id,category_path from mdm_category")}

    print("[1/3] 提取品牌词典(purity>=0.85)...", flush=True)
    brand_cnt = defaultdict(Counter)
    for name, cat, cf in cur.execute("""select goods_name,category_id,category_confidence from mdm_goods
            where category_source in ('MAPPING','SEMANTIC_FIX','AI_FILLBACK')
              and category_confidence>=0.9 and category_id!='C00' and goods_name is not null"""):
        m = CJK_RUN.match(name.strip())
        if not m: continue
        run = m.group(1)
        for b in {run[:2], run[:3]}:
            brand_cnt[b][cat] += 1
    unc_prefix = Counter()
    for (name,) in cur.execute("select goods_name from mdm_goods where category_source='UNCLASSIFIED'"):
        m = CJK_RUN.match(name or '')
        if m:
            unc_prefix[m.group(1)[:2]] += 1
            unc_prefix[m.group(1)[:3]] += 1
    POLLUTED = {'C0101', 'C0409', 'C0404'}
    brands = {}
    for b, cc in brand_cnt.items():
        tot = sum(cc.values())
        if tot < 60: continue
        tc, tn = cc.most_common(1)[0]
        pur = tn / tot
        if pur < 0.85: continue
        if tc in POLLUTED and pur < 0.95: continue
        if b in GENERIC_STOP: continue
        if unc_prefix.get(b, 0) < 20: continue
        brands[b] = (tc, min(0.82, round(pur * 0.9, 2)))
    print("    品牌词条: %d" % len(brands), flush=True)

    print("[2/3] 匹配未分类商品...", flush=True)
    n_done = n_brand = n_skip = 0
    ups = []
    brand_examples = []
    for bc, name in cur.execute("""select barcode,goods_name from mdm_goods
            where category_source='UNCLASSIFIED'"""):
        if not name: continue
        hits = [(EXPERT4[w][1], len(w), w, EXPERT4[w][0]) for w in grams_of(name) if w in EXPERT4]
        best, word, how = None, None, None
        if hits:
            hits.sort(reverse=True)
            top = hits[0]
            cats = {h[3] for h in hits if h[0] == top[0]}
            if len(cats) == 1:
                best, word, how = (top[3], top[0]), top[2], 'EXPERT_R4'
        if best is None:
            m = CJK_RUN.match(name.strip())
            if m:
                run = m.group(1)
                for b in (run[:3], run[:2]):
                    if b in brands:
                        cat, cf = brands[b]
                        best, word, how = (cat, cf), b, 'BRAND_R4'
                        n_brand += 1
                        if len(brand_examples) < 15:
                            brand_examples.append((b, cat, name[:26]))
                        break
        if best is None:
            n_skip += 1
            continue
        cat, cf = best
        tj = json.dumps({'v': cat, 'old': 'C00', 'rule': how, 'word': word, 'conf': cf}, ensure_ascii=False)
        ups.append((cat, catp.get(cat, ''), cf, tj, bc))
        n_done += 1
    print("    命中 %d (品牌 %d), 弃权 %d" % (n_done, n_brand, n_skip), flush=True)

    print("[3/3] 落库...", flush=True)
    B = 4000
    for i in range(0, len(ups), B):
        cur.executemany("""update mdm_goods set category_id=?, category_path=?,
            category_source='AI_FILLBACK', category_confidence=?,
            decision_trace=json_set(decision_trace,'$.CATEGORY',json(?)) where barcode=?""",
            ups[i:i + B])
        db.commit()

    remain = cur.execute("select count(*) from mdm_goods where category_source='UNCLASSIFIED'").fetchone()[0]
    total = cur.execute("select count(*) from mdm_goods").fetchone()[0]
    res = {'expert_words': len(EXPERT4), 'brands': len(brands), 'hits': n_done,
           'brand_hits': n_brand, 'skipped': n_skip,
           'coverage': round((total - remain) / total * 100, 2), 'remain_unc': remain,
           'brand_examples': [{'brand': b, 'cat': c, 'name': n} for b, c, n in brand_examples]}
    json.dump(res, open('output/catfix_step5_result.json', 'w', encoding='utf-8'),
              ensure_ascii=False, indent=1)
    print("\n覆盖率: %.2f%%  剩余未分类: %d" % (res['coverage'], remain))
    for x in brand_examples[:10]:
        print("   [%s]->%s  %s" % (x[0], x[1], x[2]))
    print("用时 %.1fs" % (time.time() - t0))

if __name__ == '__main__':
    main()
