# -*- coding: utf-8 -*-
"""Step1: 建新分类（3大类+7末级）并废弃僵尸分类 C0001~C0009
依据《商品分类体系扩充方案》。external_code 使用自定义段 8000xxxx（不与源系统 03xxxxxx 冲突）。
"""
import sqlite3, json, os, sys
sys.path.insert(0, os.path.dirname(__file__))
import config as C

NEW_CATS = [
    # (category_id, parent_id, level, name, external_code, is_leaf)
    ("C10",  "C00", 1, "服饰纺织",    "80001000", 0),
    ("C1001","C10", 2, "服饰鞋帽",    "80001001", 1),
    ("C1002","C10", 2, "家居纺织",    "80001002", 1),
    ("C1003","C10", 2, "箱包袋类",    "80001003", 1),
    ("C11",  "C00", 1, "数码五金",    "80001100", 0),
    ("C1101","C11", 2, "数码配件",    "80001101", 1),
    ("C1102","C11", 2, "五金清洁工具","80001102", 1),
    ("C12",  "C00", 1, "健康用品",    "80001200", 0),
    ("C1201","C12", 2, "保健食品",    "80001201", 1),
    ("C0700","C07", 2, "烟具配件",    "80000700", 1),
]
ZOMBIES = ["C0001","C0002","C0003","C0004","C0005","C0006","C0007","C0008","C0009"]

def main():
    db = sqlite3.connect(C.RESULT_DB)
    cur = db.cursor()
    n_new = 0
    for cid, pid, lvl, name, ecode, leaf in NEW_CATS:
        if cur.execute("select 1 from mdm_category where category_id=?", (cid,)).fetchone():
            print("  已存在，跳过:", cid); continue
        path = "/%s/%s/" % (pid, cid) if lvl == 2 else "/%s/" % cid
        # 大类的 parent 挂根：现有体系大类 parent_id 为空/C00？先查现有大类结构
        cur.execute("""insert into mdm_category
            (category_id,parent_id,category_level,category_path,category_name,external_code,
             is_leaf,sort_order,attr_template_id,quality_grade,status,version)
            values (?,?,?,?,?,?,?,?,'','', 'ACTIVE', 1)""",
            (cid, pid if lvl==2 else None, lvl, path, name, ecode, leaf,
             900+int(cid.replace("C","")[:1] or 9)*0+cur.execute("select coalesce(max(sort_order),0)+1 from mdm_category").fetchone()[0]))
        n_new += 1
    print("新增分类节点: %d" % n_new)

    # 废弃僵尸分类
    for z in ZOMBIES:
        n = cur.execute("select count(*) from mdm_goods where category_id=?", (z,)).fetchone()[0]
        cur.execute("update mdm_category set status='DEPRECATED' where category_id=?", (z,))
        # 商品转 UNCLASSIFIED，trace 记录
        cur.execute("""update mdm_goods set
            category_id='C00', category_path='/C00/', category_source='UNCLASSIFIED',
            category_confidence=NULL,
            decision_trace=json_set(decision_trace,'$.CATEGORY',
                json('{"v":"C00","old_zombie":1,"rule":"ZOMBIE_DEPRECATE"}'))
            where category_id=?""", (z,))
        print("  僵尸 %s: 商品 %d 条 -> UNCLASSIFIED" % (z, n))
    db.commit()

    # 校验
    leaf = cur.execute("select count(*) from mdm_category where is_leaf=1 and status='ACTIVE'").fetchone()[0]
    big = cur.execute("select count(*) from mdm_category where category_level=1 and status='ACTIVE'").fetchone()[0]
    zrem = cur.execute("select count(*) from mdm_goods where category_id in (%s)" % ",".join("'%s'"%z for z in ZOMBIES)).fetchone()[0]
    print("激活末级: %d / 大类: %d / 僵尸残留商品: %d" % (leaf, big, zrem))
    db.close()

if __name__ == "__main__":
    main()
