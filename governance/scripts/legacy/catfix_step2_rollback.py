# -*- coding: utf-8 -*-
"""Step2 回滚：撤销 SEMANTIC_FIX 改动（从快照恢复 category 字段）
仅回滚 Step2 的改动，保留 Step1 的新分类节点与僵尸废弃动作。
"""
import sqlite3, os, sys
sys.path.insert(0, os.path.dirname(__file__))
import config as C

def main():
    db = sqlite3.connect(C.RESULT_DB); cur = db.cursor()
    n = cur.execute("select count(*) from mdm_goods where category_source='SEMANTIC_FIX'").fetchone()[0]
    print("待回滚 SEMANTIC_FIX:", n)
    cur.execute("attach database ? as cat_snap",
                (os.path.join(C.WORK, "data", "category_snapshot_before_catfix.sqlite3"),))
    cur.execute("""update mdm_goods set
        category_id = cat_snap.cat_snapshot.category_id,
        category_path = cat_snap.cat_snapshot.category_path,
        category_source = cat_snap.cat_snapshot.category_source,
        category_confidence = cat_snap.cat_snapshot.category_confidence,
        decision_trace = json_set(mdm_goods.decision_trace, '$.CATEGORY',
            json('{"v":"' || cat_snap.cat_snapshot.category_id || '","rule":"RESTORE_CATFIX"}'))
        from cat_snap.cat_snapshot
        where mdm_goods.barcode = cat_snap.cat_snapshot.barcode
          and mdm_goods.category_source='SEMANTIC_FIX'""")
    db.commit()
    left = cur.execute("select count(*) from mdm_goods where category_source='SEMANTIC_FIX'").fetchone()[0]
    print("回滚完成, 残留 SEMANTIC_FIX:", left)
    db.close()

if __name__ == "__main__":
    main()
