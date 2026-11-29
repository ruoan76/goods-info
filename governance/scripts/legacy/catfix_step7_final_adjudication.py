# -*- coding: utf-8 -*-
"""Step7：AI 名称级终审裁定（最后一轮语义识别）。
1) WORDS: 裁定品类词（由高频商品名人工裁定归纳，最长匹配优先）
2) NAMES: 高频独立商品名精确裁定
3) 占位名扩展识别 → D 标记
仅作用于 category_source='UNCLASSIFIED' 且 quality_grade!='D' 的行。
输出：output/catfix_step7_result.json
"""
import sqlite3, json, re, os

BASE = "/data/projects/goods-info/governance"
DB = os.path.join(BASE, "output", "goods_mdm.sqlite3")

# ---------------- WORD 级裁定 word -> (cat, conf) ----------------
W = {}
def add(cat, conf, words):
    for w in words.split():
        W[w] = (cat, conf)

add("C0101", 0.75, "香肠 火腿肠 王中王 肉花肠 风干肠 红肠 亲亲肠 鱼肠 五花肠 牛板筋 香辣酥 香辣脆 香酥椒 怪味豆 好多鱼 风干牛肉 干煸辣肉丝 五香驴肉 五香狗肉 辣子鸡 酱牛肉 烧鸡 叫花鸡 风干鸡 荷叶鸡 五香带鱼 香酥带鱼 香辣带鱼 五香酥鱼 瓦罐带鱼 香辣鱼 酒鬼鱼 五香鱼 猪肉松 肉松 香辣杏鲍菇 麻辣三丝 金锣 鸡米花 牛肉干 地瓜条 猪头肉 猪耳朵 五香猪蹄 卤蛋 五香蛋 鸭肠 鱼片 肉花")
add("C0102", 0.8, "比巴卜 风车糖 曼妥思 炫迈 彩虹糖 高粱饴 酥糖 奶糖 麦丽素 瑞士糖 跳跳糖 泡泡糖 口红糖 太妃糖 牛皮糖 汽水糖 汉堡糖 姜汁糖 七彩糖 阿尔卑斯 奶片")
add("C0103", 0.8, "提拉米苏 蛋黄派 老婆饼 江米条 蜜三刀 甜甜圈 雪花酥 肉松饼 脏脏包 板栗饼 榴莲饼 南瓜饼 枣糕 鲜花饼 开口笑 华夫饼 瑞士卷 手指饼 馍片 燕麦酥 果仁酥 南瓜酥 黄金酥 奥利奥 甜蜜夹心")
add("C0104", 0.75, "碧根果 夏威夷果 巴旦木 扁桃仁 松子 开心果 地瓜干 猕猴桃干 菠萝干 草莓干 无花果 溜溜梅 老婆梅 半边梅 腾信梅子 金丝小枣 新疆灰枣 金丝枣 香酥脆枣 和田骏枣 糖姜片 梅子 杏干")
add("C0105", 0.75, "馒头 包子 豆沙包 热干面 意大利面 螺蛳粉 自热米饭 长寿面 麻辣烫 汉堡 春卷 八宝饭 刀削面 重庆小面 凉皮 冷面 年糕 酸辣粉 面叶 蝴蝶面 混沌 馄饨 今麦郎弹面")
add("C0106", 0.75, "腐竹 银耳 虾皮 海米 黄花菜 粉皮 宽粉 红薯粉皮 薏米 黑米 黑豆 红豆 红小豆 糯米 江米 荞麦面 玉米面 小米面 珍珠米 长粒香 金苗小米 黄金苗小米 燕麦 莲子 淀粉 菜籽油 橄榄油 亚麻籽油 玉米油 调和油 五谷杂粮 杂粮 小米 黄豆 绿豆 花生米 红薯粉 红糖 红糖姜")
add("C0107", 0.75, "八角 香叶 陈皮 十三香 孜然粉 咖喱粉 五香粉 味精 料酒 米醋 白醋 香醋 甜面酱 沙拉酱 番茄沙司 麻汁 芥末油 酵母 草菇老抽 炖鸡料 炖肉料 炖排骨料 炖鱼料 炒菜料 炒菜王 烧烤料 麻辣鲜 下饭菜 酱菜 八宝菜 梅菜笋丝 橄榄菜 虾酱 辣白菜 食用碱 纯碱 蘸料 椒盐 藤椒")
add("C0201", 0.75, "老村长 老酒 原浆 补酒 石都补 金三鞭")
add("C0202", 0.75, "蓝莓酒")
add("C0203", 0.75, "勇闯天涯")
add("C0301", 0.7, "香蕉 橙子 哈密瓜 荔枝 火龙果 木瓜 榴莲 猕猴桃 西瓜 柚子 李子 桔子 金桔 樱桃 石榴 龙眼 冬枣 菠萝蜜 菠萝 小西红柿 芒果 柠檬 草莓 蓝莓 水蜜桃 苹果 山竹 杨梅 提子 甘蔗")
add("C0302", 0.75, "黄瓜 胡萝卜 大葱 洋葱 蒜黄 青椒 豆角 山药 油菜 香椿芽 白菜 卷心菜 空心菜 苦瓜 茼蒿 莴苣 苦菊 豆芽 莲藕 冬瓜 南瓜 青萝卜 萝卜 大头菜 茴香 线椒 蘑菇 杏鲍菇 白玉菇 蟹味菇 海鲜菇 茶树菇 猴头菇 竹笋 西红柿 水果黄瓜 生姜 大蒜 蒜苔 韭菜 菠菜 芹菜 香菜 花菜 西兰花 土豆 魔芋")
add("C0303", 0.7, "黄花鱼 鲅鱼 带鱼 带鱼段 虾仁 大虾 海蜇头 毛肚 鸡胗 蚕蛹 猪蹄 猪皮 猪肝 猪肉片 鸡块 鸡脖 鸭腿 排骨 五花肉 骨肉相连 羊肉卷 鹅蛋 大雁蛋 猪肚 牛腩 羊排 鸡翅 鸡爪 鸭舌")
add("C0304", 0.8, "小布丁 老冰棍 冰糕 雪糕 甜筒 圣代 冰棍")
add("C0401", 0.8, "化妆品 洗脸扑 粉扑 化妆棉 化妆刷 双眼皮贴 眉夹 暗疮针 口红 眼线笔 眉笔 粉刺针 卸妆水 卸甲巾 吸油纸 香体乳 发膜 发蜡 发胶 一洗黑 卷发器 洗脸巾 浴花 浴帽 挖耳勺 牙线 漱口水 妇炎洁 甘油 粉饼 祛痱粉 痱子粉 爽肤水 精华 睫毛 香膏 雪花膏 蛤蜊油 护手霜 面霜 洗面奶 沐浴露 沐浴盐 足贴 康王 8杯水 伊藤元")
add("C0402", 0.75, "餐巾纸 手帕纸 卫生纸 卷纸 抽纸 湿巾")
add("C0403", 0.8, "安全套 卫生巾 护垫")
add("C0404", 0.75, "立白 皂粉 肥皂 去污粉 樟脑球 鞋油 液体鞋油 洗衣 柔顺 漂水 84消毒 消毒液 蓝月亮 奥妙 汰渍 雕牌")
add("C0405", 0.8, "洁厕宝 洁厕灵 洁厕剂")
add("C0406", 0.75, "粘尘器 厕所刷 厕刷 卫生刷 床刷 锅刷 鞋刷 塑料鞋刷 刷子 玻璃擦 刷洗大王 洗刷大王 套扫 拖把 扫把 扫帚 簸箕 钢丝球 百洁布 抹布")
add("C0407", 0.75, "铲子 菜刀 刀具 刀架 砧板 锅铲 木铲 炒勺 奶锅 铁锅 打蛋器 多功能切菜器 切菜器 食品夹 饭勺 漏斗 果蔬筛 瓜果刨 刮皮刀 茶盘 茶具 醒酒器 料盒 热水壶 开水瓶 隔热垫 蒸锅 炒锅 汤锅 高压锅 电饭煲内胆 烤盘 擀面杖 包饺子器 压蒜器 开瓶器 酒开器 磨刀石")
add("C0408", 0.75, "电蚊拍 多功能电蚊拍 灭蚊灯 小夜灯 电饼铛 绞肉机 收音机 头灯 热得快 电壶 热水器 电热毯 加湿器 电风扇 小太阳 暖风机 手电筒 电筒 插板 插头 转换器 排插 接线板")
add("C0409", 0.7, "盘子 瓷碗 塑料碗 汤碗 汤盆 小碗 大碗 韩式碗 儿童碗 碟子 鱼盘 托盘 小勺 水勺 水舀 水舀子 水瓢 快餐杯 塑料杯 卡通杯 茶杯 陶瓷杯 盖杯 大肚杯 富光杯 牙缸 牙桶 牙筒 牙盒 大盆 小盆 双色盆 欧式盆 盆子 果盒 保鲜碗 米桶 塑料桶 小桶 垃圾筐 垃圾篓 纸篓 痰盂 凳子 小凳子 小方凳 暖水瓶 暖壶 针线盒 收纳箱 收纳盒 收纳筐 储物箱 暖贴 暖宝宝 暖身贴 暖宝 粘勾 强力粘勾 红色盆 蜡烛 浴盆 杯架 菜罩 鞋套 坐便器 马桶垫 挂钩 挂钩贴 抽纸盒 废纸篓")
add("C0502", 0.75, "磨牙棒 溶豆 婴儿米粉 米粉宝")
add("C0503", 0.8, "护理垫 尿不湿 棉柔巾 母乳储存袋 隔尿垫")
add("C0504", 0.75, "吸奶器 牙胶 摇铃 有声挂图 学步带 背带腰凳")
add("C0505", 0.7, "起泡胶 水晶泥 超级飞侠 植物大战僵尸 小猪佩奇 汪汪队 熊出没 海底小纵队 托马斯 海绵宝宝 猪猪侠 芭比公主 小马宝莉 大头儿子 愤怒的小鸟 斗兽棋 飞行棋 五子棋 七巧板 三国杀 绝地求生 打地鼠 魔法棒 泡泡枪 水弹枪 软弹枪 竞赛软弹枪 弹射模型枪 电动枪 电动警车 车模 四驱车 惯性车 万花筒 发泄球 弹力球 毽子 排球 乒乓球 篮球 足球 羽毛球 机器人 电子琴 游戏机 飞行器 粘土 太空泥 超轻粘土 超轻黏土 竹蜻蜓 陀螺 悠悠球 积木 拼图 风筝 悠悠")
add("C0601", 0.75, "笔筒 记号笔 白板笔 签字笔 转笔刀 卷笔刀 胶水 固体胶 胶棒 彩纸 卡纸 彩色卡纸 透明胶带 宽胶带 大胶带 小胶带 和纸胶带 烫金和纸胶带 胶带 画板 写字板 涂色画 小公主玩涂画 描红 拼音描红 学前描红 皮擦 算盘 超轻粘")
add("C0602", 0.7, "十万个为什么 骆驼祥子 神奇校车 鲁滨逊漂流记 童话 山海经 傅雷家书 木偶奇遇记 假如给我三天光明 走进名校 三十六计 十本圈书 百家姓 绿山墙的安妮 同步训练 试题调研 神龙考向标 名家名译 西游记 水浒传 三国演义 红楼梦 论语 爱的教育 伊索寓言 海底两万里 脑筋急转弯 秘密花园 呼兰河传 格列佛游记 稻草人 名人传 一千零一夜 汤姆索亚历险记 绿野仙踪 童年 弟子规 书籍 小说 弗洛格 简爱 红包 大红包 贺卡 书签 明信片 明星片 相册 影集 挂件 陨石 挂历 台历 对联 春联")
add("C0603", 0.75, "图钉 大头针 回形针 印泥 印章 收据 收款收据 信封 信纸 板夹 A4板夹 资料册 抽杆夹 记录本 口取纸 金属书立 印台 号码机 复写纸 财会用品")
add("C0700", 0.8, "电子烟 烟蛋 烟弹")
add("C0901", 0.75, "早餐奶 酸奶 酸奶饮品 炼乳 奶油 芝士 奶酪")
add("C0902", 0.8, "王老吉 美年达 红牛 雪碧 芬达 美汁源 营养快线 太子奶 小洋人 好益多 大桶水 椰子汁 酸梅汤 菠萝啤 莱阳梨汁 承德杏仁露 杏仁露 露露 汽水 苏打水 矿泉水 纯净水 豆奶 麦茶 果汁 果醋")
add("C0903", 0.8, "金骏眉 碧螺春 正山小种 毛尖 大红袍 苦丁茶 大麦茶 苦荞茶 黑苦荞茶 荷叶茶 牛蒡茶 八宝茶 清凉茶 奇尔茶 胎菊 杭白菊 黄山贡菊 贡菊 菊花决明子茶 玫瑰花 柠檬片 普洱 铁观音 龙井 茉莉花茶 玄米茶 荞麦茶 菊花茶")
add("C0904", 0.75, "藕粉 红糖姜茶 秋梨膏 菊花晶 冬虫夏草 西洋参 黄芪 胖大海 罗汉果 益母草 燕窝 胃动力 六味地黄丸 逍遥丸 元胡止痛片 吲达帕胺片 盐酸左氧氟沙星片 罗红霉素分散片 多潘立酮片 铝碳酸镁咀嚼片 盐酸氨溴索口服溶液 酒石酸美托洛尔片 强力枇杷露 感冒清热颗粒 复方氨酚烷胺片 蒲地蓝消炎片 麝香壮骨膏 舒筋活血片 抗骨增生片 阿奇霉素分散片 咽炎片 复方黄连素片 替米沙坦片 盐酸二甲双胍缓释片 冻疮膏 创可贴 创口贴 晕车贴 鸡眼贴 医用冷敷贴 风油精 清凉油 花露水 金银花花露水 电子体温计 牦牛骨髓营养粉 蛋白粉 初元 新初元 锁定金属接骨板 藿香正气 保温贴 牙痛 藿香")
add("C1001", 0.75, "胸罩 乳罩 内裤 男裤 牛仔裤 肥佬裤 裤子 安全裤 莫代尔 皮带 头绳 皮筋 发带 发卡 红领巾 护袖 脖套 耳饰 耳套 耳罩 冰袖 护腕 隐形袜 男士休闲袜 宝宝袜 梦娜袜 邦德袜 浪沙 人字拖 童拖 雨披 天堂伞 泳镜 休闲裤 女鞋 保暖衣 女保暖 棉袄 羽绒服 马甲 袜子 棉袜 童袜 丝袜 短袜 船袜 中筒袜 踩脚袜 棉拖 拖鞋 凉鞋 布鞋 运动鞋 皮鞋 童鞋 背心 吊带 秋衣 秋裤 棉毛衫 棉毛裤 手套 围巾 帽子 袜套 裤袜 打底裤 五指袜 隐形")
add("C1002", 0.75, "地垫 桌布 干发巾 干发帽 擦手巾 坐垫 被套 床单 床罩 枕套 枕芯 被子 毛毯 毛巾被 夏凉被 靠垫 抱枕 坐垫套")
add("C1003", 0.75, "腰包 背包 旅游包 洗漱包 卡包 网格袋 拉边袋 编织袋 塑料袋 袋子 A4拉链袋 拉链袋 礼品袋 购物袋 手提袋 环保袋 无纺布袋 收纳袋 密封袋 自封袋 保鲜袋")
add("C1101", 0.75, "读卡器 键盘 耳麦 鼠标 车充 万能充 手机壳 手机膜 钢化膜 指环扣 手机支架 手机链 电话机 电池 充电宝 数据线 耳机 内存卡 手机套")
add("C1102", 0.75, "五金 剪刀 剪子 西瓜刀 小刀 壁纸刀 美工刀 打气筒 卷尺 起子 开关 灯口 灯泡 LED球泡 电笔 温湿度计 润滑油 绝缘胶带 刀片 电池盒 插座转换 温度计 尺子 锤子 钳子 螺丝 膨胀管 三角阀 软管 生料带 阀门 合页 门吸 挂锁 铁丝 网格 收纳架 置物架 浴室置物 挂杆")
add("C1201", 0.75, "鱼油 维生素 钙片 益生菌 蛋白粉 阿胶 DHA 胶原蛋白 葡萄糖 燕麦片 芝麻糊 核桃粉")

# ---------------- NAME 级裁定（精确匹配） ----------------
NAMES = {
    "生活日用品": ("C0409", 0.6), "日用品": ("C0409", 0.6), "家居用品": ("C0409", 0.6),
    "厨具": ("C0407", 0.6), "五金": ("C1102", 0.7), "化妆品": ("C0401", 0.8),
    "利群": (None, 0.7), "黄金叶": (None, 0.7),  # None = 动态查卷烟品牌叶子
    "老头头": ("C1003", 0.7), "老人头": ("C1003", 0.7), "浪沙": ("C1001", 0.7),
    "洁丽雅男": ("C1002", 0.7), "丹香": ("C0103", 0.6), "达利园": ("C0103", 0.6),
    "康师傅甜酥夹心": ("C0103", 0.7), "今麦郎弹面": ("C0105", 0.8),
    "雪花勇闯天涯": ("C0203", 0.8), "金锣王中王": ("C0101", 0.75), "加钙金锣王": ("C0101", 0.75),
    "金锣清真牛肉肠": ("C0101", 0.75), "康拜恩原汁原味系列": ("C0101", 0.5),
    "奥利奥": ("C0103", 0.75), "小洋人": ("C0902", 0.6), "待定": ("D", 1.0),
    "上面": ("D", 1.0), "特价商品": ("D", 1.0), "未知商品": ("D", 1.0),
    "无码商品": ("D", 1.0), "(无名商品)": ("D", 1.0), "食品": ("D", 1.0),
    "百货": ("D", 1.0), "农产品": ("D", 1.0), "电子产品": ("D", 1.0),
    "玩具": ("C0505", 0.6), "locking": None,
}

PLACEHOLDER = re.compile(r'^(新商品|商品|新品|未命名|测试|样板|默认|无名称|test|temp|样品|补录|导入|copy|副本|临时|待定|特价商品|未知商品|无码商品|无名商品|<新品>)', re.I)

def main():
    db = sqlite3.connect(DB); c = db.cursor()
    catp = {r[0]: r[1] for r in c.execute("select category_id,category_path from mdm_category")}
    catn = {r[0]: r[1] for r in c.execute("select category_id,category_name from mdm_category")}
    # 卷烟品牌叶子动态解析
    cig = {}
    for name in ("利群", "黄金叶"):
        r = c.execute("select category_id from mdm_category where category_name=? and is_leaf=1 and parent_id='C07'", (name,)).fetchone()
        if r: cig[name] = r[0]
    print("卷烟品牌解析:", cig, flush=True)
    for k, v in NAMES.items():
        if v and v[0] is None and k in cig: NAMES[k] = (cig[k], v[1])
    NAMES.pop("locking", None)

    CJK = re.compile(r'[\u4e00-\u9fff]+')
    word_keys = sorted(W.keys(), key=len, reverse=True)
    stat = {"word": 0, "name": 0, "d": 0}
    ups_word, ups_name, ups_d = [], [], []
    for bc, name in c.execute("select barcode,goods_name from mdm_goods where category_source='UNCLASSIFIED' and quality_grade!='D'"):
        if not name: continue
        s = name.strip()
        # 1) 名称精确
        hit = NAMES.get(s)
        if hit and hit[0] != "D" and hit[0] in catp:
            ups_name.append((hit[0], hit[1], s, bc)); continue
        if hit and hit[0] == "D":
            ups_d.append(("PLACEHOLDER_NAME2", bc, s)); continue
        # 2) 占位名
        if PLACEHOLDER.match(s):
            ups_d.append(("PLACEHOLDER_NAME2", bc, s)); continue
        # 3) 词匹配（最长优先）
        best = None
        for w in word_keys:
            if w in s:
                best = (w, W[w]); break
        if best:
            cat, cf = best[1]
            if cat in catp:
                ups_word.append((cat, cf, best[0], bc)); continue
        # 4) 公司名
        if re.search(r"(有限公司|有限责任公司|股份有限公司|商贸|经销部|经营部)", s):
            ups_d.append(("COMPANY_NAME", bc, s))
    print("词级回填:", len(ups_word), "名称级回填:", len(ups_name), "转D:", len(ups_d), flush=True)

    rows_w = [(t, catp.get(t, ""), cf,
               json.dumps({"v": t, "old": "C00", "rule": "EXPERT_FILLBACK_R7", "word": w, "conf": cf}, ensure_ascii=False), bc)
              for t, cf, w, bc in ups_word]
    rows_n = [(t, catp.get(t, ""), cf,
               json.dumps({"v": t, "old": "C00", "rule": "NAME_EXPERT_R7", "name": nm, "conf": cf}, ensure_ascii=False), bc)
              for t, cf, nm, bc in ups_name]
    rows_d = [(json.dumps({"v": "UNUSABLE", "old": "C00", "rule": "UNUSABLE_AI", "how": how, "name": nm, "conf": 1.0}, ensure_ascii=False), bc)
              for how, bc, nm in ups_d]
    for i in range(0, len(rows_w), 4000):
        c.executemany("update mdm_goods set category_id=?,category_path=?,category_source='AI_FILLBACK',category_confidence=?,decision_trace=json_set(decision_trace,'$.CATEGORY',json(?)) where barcode=?", rows_w[i:i+4000]); db.commit()
    for i in range(0, len(rows_n), 4000):
        c.executemany("update mdm_goods set category_id=?,category_path=?,category_source='AI_FILLBACK',category_confidence=?,decision_trace=json_set(decision_trace,'$.CATEGORY',json(?)) where barcode=?", rows_n[i:i+4000]); db.commit()
    for i in range(0, len(rows_d), 4000):
        c.executemany("update mdm_goods set quality_grade='D',decision_trace=json_set(decision_trace,'$.CATEGORY',json(?)) where barcode=?", rows_d[i:i+4000]); db.commit()
    stat = {"word": len(rows_w), "name": len(rows_n), "d": len(rows_d)}
    remain = c.execute("select count(*) from mdm_goods where category_source='UNCLASSIFIED' and quality_grade!='D'").fetchone()[0]
    total = c.execute("select count(*) from mdm_goods").fetchone()[0]
    dtotal = c.execute("select count(*) from mdm_goods where quality_grade='D'").fetchone()[0]
    print("终态: D总数=%d 剩余未分类(非D)=%d 覆盖率=%.2f%%" % (dtotal, remain, (total-remain)/total*100), flush=True)
    json.dump({"stat": stat, "d_total": dtotal, "remain": remain}, open(os.path.join(BASE, "output", "catfix_step7_result.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)

if __name__ == "__main__":
    main()
