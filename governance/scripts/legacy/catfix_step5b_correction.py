# -*- coding: utf-8 -*-
"""R4复查修正通道：定向纠正已识别的错分模式（长词覆盖）。"""
import sqlite3, json, sys
sys.path.insert(0, 'scripts')
import config as C

# (匹配子串, 目标分类, conf, 说明)
FIXES = [
    ('红酒杯', 'C0409', .75, '红酒杯是杯子不是酒'),
    ('圣代',   'C0304', .8,  '圣代属冷藏冰品'),
    ('馄饨',   'C0305', .7,  '馄饨属速冻食品'),
    ('云吞',   'C0305', .7,  '云吞属速冻食品'),
    ('可乐儿', 'C0601', .7,  '可乐儿是文具品牌'),
]

def main():
    db = sqlite3.connect(C.RESULT_DB)
    cur = db.cursor()
    catp = {r[0]: r[1] for r in cur.execute("select category_id,category_path from mdm_category")}
    total_fix = 0
    for sub, cat, cf, why in FIXES:
        rows = cur.execute("""select barcode,category_id,decision_trace from mdm_goods
            where category_source='AI_FILLBACK' and goods_name like ? and category_id != ?""",
            ('%' + sub + '%', cat)).fetchall()
        fixed = 0
        for bc, old, tr in rows:
            try:
                d = json.loads(tr)
                seq = d.get('CATEGORY', [])
                # 追加修正记录
                seq.append(json.dumps({'v': cat, 'old': old, 'rule': 'CORRECTION_4B',
                                       'word': sub, 'conf': cf, 'why': why}, ensure_ascii=False))
                d['CATEGORY'] = seq
            except Exception:
                d = {'CATEGORY': [json.dumps({'v': cat, 'old': old, 'rule': 'CORRECTION_4B',
                                              'word': sub, 'conf': cf, 'why': why}, ensure_ascii=False)]}
            cur.execute("""update mdm_goods set category_id=?, category_path=?,
                category_confidence=?, decision_trace=? where barcode=?""",
                (cat, catp.get(cat, ''), cf, json.dumps(d, ensure_ascii=False), bc))
            fixed += 1
        db.commit()
        total_fix += fixed
        print('  [%s] -> %s 修正 %d 条' % (sub, cat, fixed))
    print('共修正 %d 条' % total_fix)
    json.dump({'fixes': [{'word': s, 'cat': c, 'n': 0} for s, c, f, w in FIXES],
               'total': total_fix}, open('output/catfix_step5b_correction.json', 'w', encoding='utf-8'),
              ensure_ascii=False, indent=1)

if __name__ == '__main__':
    main()
