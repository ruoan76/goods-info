# -*- coding: utf-8 -*-
"""4c: 碎片误伤定向修正 + AI_FILLBACK早期批次trace诚实修复。"""
import sqlite3, json, sys
sys.path.insert(0, 'scripts')
import config as C

FIXES = [
    ('男拖', 'C1001', .8, '男拖鞋属服饰鞋帽,纠正统计词典碎片词(宜男/乔男等)误伤'),
    ('女拖', 'C1001', .8, '女拖鞋属服饰鞋帽'),
    ('粉饼', 'C0401', .8, '粉饼属彩妆美容洗护,纠正白干碎片误伤'),
]

def main():
    db = sqlite3.connect(C.RESULT_DB)
    cur = db.cursor()
    catp = {r[0]: r[1] for r in cur.execute("select category_id,category_path from mdm_category")}

    print("[1/2] 碎片误伤修正...", flush=True)
    total = 0
    for sub, cat, cf, why in FIXES:
        rows = cur.execute("""select barcode,category_id,decision_trace from mdm_goods
            where category_source='AI_FILLBACK' and goods_name like ? and category_id != ?""",
            ('%' + sub + '%', cat)).fetchall()
        fixed = 0
        for bc, old, tr in rows:
            try:
                d = json.loads(tr)
                seq = d.get('CATEGORY', [])
                if isinstance(seq, dict): seq = [seq]
                seq.append(json.dumps({'v': cat, 'old': old, 'rule': 'CORRECTION_4C',
                                       'word': sub, 'conf': cf, 'why': why}, ensure_ascii=False))
                d['CATEGORY'] = seq
                new_tr = json.dumps(d, ensure_ascii=False)
            except Exception:
                new_tr = json.dumps({'CATEGORY': [{'v': cat, 'old': old, 'rule': 'CORRECTION_4C',
                                                   'word': sub, 'conf': cf, 'why': why}]}, ensure_ascii=False)
            cur.execute("""update mdm_goods set category_id=?, category_path=?,
                category_confidence=?, decision_trace=? where barcode=?""",
                (cat, catp.get(cat, ''), cf, new_tr, bc))
            fixed += 1
        db.commit()
        total += fixed
        print('  [%s] -> %s 修正 %d 条' % (sub, cat, fixed))
    print('  共修正 %d 条' % total)

    print("[2/2] trace诚实修复(仅标记,不改分类)...", flush=True)
    rows = cur.execute("""select barcode,decision_trace from mdm_goods
        where category_source='AI_FILLBACK'
          and decision_trace like '%"rule":"UNCLASSIFIED"%'""").fetchall()
    repaired = 0
    B = 3000
    buf = []
    for bc, tr in rows:
        try:
            d = json.loads(tr)
            seq = d.get('CATEGORY', [])
            if isinstance(seq, dict): seq = [seq]
            # 仅当最后一条记录仍是UNCLASSIFIED时补标记
            last = seq[-1] if seq else {}
            last = json.loads(last) if isinstance(last, str) else last
            if last.get('rule') == 'UNCLASSIFIED':
                seq.append(json.dumps({'rule': 'TRACE_REPAIR',
                    'note': '分类已在step3/3.5/4批次回填,因json路径缺陷未逐条记录判据;回滚以快照为准'},
                    ensure_ascii=False))
                d['CATEGORY'] = seq
                buf.append((json.dumps(d, ensure_ascii=False), bc))
        except Exception:
            pass
        if len(buf) >= B:
            cur.executemany("update mdm_goods set decision_trace=? where barcode=?", buf)
            db.commit(); repaired += len(buf); buf = []
    if buf:
        cur.executemany("update mdm_goods set decision_trace=? where barcode=?", buf)
        db.commit(); repaired += len(buf)
    print('  trace修复标记 %d 条' % repaired)
    json.dump({'corrections': total, 'trace_repaired': repaired},
              open('output/catfix_step5c_result.json', 'w', encoding='utf-8'), ensure_ascii=False, indent=1)

if __name__ == '__main__':
    main()
