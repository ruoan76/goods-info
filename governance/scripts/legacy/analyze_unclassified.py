# -*- coding: utf-8 -*-
"""未分类商品品类聚集分析（只读）
目标：从64.8万UNCLASSIFIED商品名称中，发现高频的、现有分类体系放不下的品类簇，
为"合理扩充分类"提供数据依据。
输出：output/unclassified_cluster_analysis.json
"""
import sqlite3, json, re, os, random
from collections import Counter, defaultdict

BASE = "/data/projects/goods-info/governance"
DB = os.path.join(BASE, "output", "goods_mdm.sqlite3")
OUT = os.path.join(BASE, "output", "unclassified_cluster_analysis.json")
CJK = re.compile(r'[\u4e00-\u9fff]+')

# 现有分类的名称（用于判断某词是否已被现有分类名覆盖）
EXISTING_NAMES = set("""休闲零食 糖果巧克力 饼干糕点 坚果蜜饯肉干 方便速食 粮油干货 厨房调味
白酒 葡萄酒 啤酒 黄酒 洋酒 水果 蔬菜 肉禽蛋 冷藏冰品 速冻食品 海鲜水产品
美容洗护 纸品湿巾 女性护理 衣物清洁护理 家庭清洁 清洁用具 厨具用品 家用小电器 生活日用品
孕婴奶粉 孕婴食品 尿裤湿巾护理垫 孕婴用品 玩具 学生文具 文化礼品 办公用品
认购权 牛奶乳品 饮料 茶 冲调保健""".replace(" ","").split())

# 品类锚点词表：每个候选品类一组强特征词（用于给未分类商品定向）— 基于常见便利店/食杂品类
CATEGORY_PROBES = {
    " rifles/烟具配件": ["烟嘴","烟斗","打火机","烟灰缸","卷烟纸","滤嘴"],
    "保健食品": ["维生素","钙片","保健品","鱼油","蛋白粉","口服液","胶囊","片剂","DHA","益生菌"],
    "药品/医药": ["感冒","退烧","消炎","药膏","创可贴","碘伏","棉签","纱布","止痛","咳嗽"],
    "个护电器": ["剃须刀","电吹风","电动牙刷","理发器","美容仪","按摩器"],
    "手机数码配件": ["手机壳","数据线","充电器","耳机","充电宝","钢化膜","电池","U盘","蓝牙"],
    "家居纺织": ["毛巾","浴巾","床单","被套","枕头","四件套","毛毯","窗帘","桌布"],
    "服饰鞋帽": ["袜子","内裤","背心","T恤","拖鞋","帽子","围巾","手套","鞋垫"],
    "箱包袋类": ["塑料袋","购物袋","收纳袋","书包","手提袋","垃圾袋","保鲜袋"],
    "清洁工具": ["拖把","扫把","抹布","刷子","钢丝球","百洁布","簸箕","垃圾桶"],
    "户外/运动": ["跳绳","哑铃","瑜伽","帐篷","钓鱼","登山","运动水壶","护具"],
    "宠物用品": ["猫粮","狗粮","宠物","猫砂","狗零食","宠物玩具"],
    "园艺/花草": ["花盆","园艺","种子","肥料","花卉","绿植"],
    "汽车用品": ["车载","汽车","座垫","车用","玻璃水","机油"],
    "节庆/礼品": ["红包","灯笼","贺卡","气球","礼花","春联","礼品袋"],
    "图书音像": ["图书","杂志","画册","字典","词典","故事书","CD","DVD"],
    "五金工具": ["螺丝","扳手","钳子","刀具","剪刀","胶带","绳子","电池"],
    "祭祀用品": ["香烛","纸钱","祭祀","冥币","元宝"],
}

STOP = set("""新品 正品 包装 散装 袋装 盒装 礼盒 套装 组合 大号 小号 中号 加大 加厚 新款 特价 促销 批发 零售
儿童 成人 学生 宝宝 婴儿 女士 男士 男女 通用 家用 办公 便携 迷你 简约 时尚 精品 优选 精选 经典 升级
食品 零食 小吃 特产 进口 国产 品牌 味道 口味 香味 原味 精装 简装""".split())

def grams(name, nmin=2, nmax=4):
    out=set()
    for seg in CJK.findall(name or ""):
        L=len(seg)
        if L<nmin: continue
        for n in range(nmin,nmax+1):
            for i in range(L-n+1):
                g=seg[i:i+n]
                if g not in STOP: out.add(g)
    return out

def main():
    db=sqlite3.connect(DB); c=db.cursor()
    # 1. 未分类商品名称的高频词
    print("[1/3] 未分类高频词 ...", flush=True)
    wf=Counter(); total=0; samples=[]
    for (name,) in c.execute("select goods_name from mdm_goods where category_source='UNCLASSIFIED'"):
        total+=1
        if name and len(samples)<5000: samples.append(name)
        for g in grams(name): wf[g]+=1
    top_words=[(w,n) for w,n in wf.most_common(300) if w not in EXISTING_NAMES]

    # 2. 品类探针命中统计
    print("[2/3] 品类探针命中 ...", flush=True)
    probe_hits={}
    for cat,words in CATEGORY_PROBES.items():
        n=0; ex=[]
        pat=re.compile("|".join(re.escape(w) for w in words))
        for (name,) in c.execute("select goods_name from mdm_goods where category_source='UNCLASSIFIED'"):
            if name and pat.search(name):
                n+=1
                if len(ex)<8: ex.append(name)
        if n>0: probe_hits[cat]={"count":n,"samples":ex}

    # 3. 现有名称放不下的"孤儿词"抽样（高频且不属于任何现有分类名、非纯品牌猜测）
    print("[3/3] 整理孤儿词 ...", flush=True)
    orphan=[{"word":w,"freq":n} for w,n in top_words[:120]]

    result={"meta":{"unclassified_total":total},
            "top_words":orphan,
            "probe_hits":probe_hits,
            "raw_name_samples":random.Random(5).sample(samples,min(60,len(samples)))}
    json.dump(result,open(OUT,"w",encoding="utf-8"),ensure_ascii=False,indent=2)
    print("未分类总数:",total,flush=True)
    print("=== 品类探针命中(有量的) ===",flush=True)
    for cat,d in sorted(probe_hits.items(),key=lambda x:-x[1]["count"]):
        print("  %-16s %6d  %s"%(cat,d["count"],d["samples"][:3]),flush=True)
    print("DONE",flush=True)

if __name__=="__main__": main()
