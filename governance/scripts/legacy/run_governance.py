# -*- coding: utf-8 -*-
"""方案一治理主流水线：两遍扫描 + 七步 + 过程台账
第一遍：读两份 CSV → 步骤1条码准入（无效只计数丢弃）→ 步骤2按码分组写 SQLite 临时库
第二遍：逐组内存处理 → 步骤3异物判别 → 步骤4投票 → 步骤5分类归一 → 步骤6众数落定
写出：步骤7写主档/隔离区/批次/步骤台账，删临时库
"""
import os, sys, csv, json, sqlite3, time, re, datetime
sys.path.insert(0, os.path.dirname(__file__))
import config as C
from barcode_spec import admit, self_test

def now():
    return datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")

def norm(s):
    """名称归一化：去空格/括号内容/规格数字，转小写"""
    return re.sub(r'[\s\(\)（）0-9]+', '', (s or '')).lower()

def bigram_jaccard(a, b):
    A = {a[i:i+2] for i in range(len(a)-1)}
    B = {b[i:i+2] for i in range(len(b)-1)}
    return len(A & B) / len(A | B) if (A | B) else 0.0

def has_common_bigram(a, b):
    A = {a[i:i+2] for i in range(len(a)-1)}
    B = {b[i:i+2] for i in range(len(b)-1)}
    return len(A & B) > 0

def is_foreign_goods(n0, n1):
    """同码异物判别（保守：宁可漏判不误杀真实商品）
    仅当两侧名称完全无语义重叠才判异物：
      - 子串包含（简称 vs 全称）→ 同物
      - 共有任意 2 字连续片段（同品牌/同品类词）→ 同物
      - Jaccard ≥ 阈值 → 同物
      - 归一化后过短（<2字符，纯规格数字）→ 不可判别，不隔离
    真异物特征：鞋垫 vs 海参水饺、挖宝 vs 跳跳糖（J=0 且无任何公共片段）。
    """
    a, b = norm(n0), norm(n1)
    if len(a) < 2 or len(b) < 2:
        return False
    if a in b or b in a:
        return False
    if has_common_bigram(a, b):
        return False
    if bigram_jaccard(a, b) >= C.JACCARD_FOREIGN:
        return False
    return True

def fnum(v):
    if v is None or v == '': return None
    try:
        x = float(v)
        return x
    except (ValueError, TypeError):
        return None

def pick_map(con, src_system, sort_id, cache):
    """查分类映射：source_system+source_code → target_category_id, map_type"""
    key = (src_system, sort_id or '')
    if key in cache: return cache[key]
    row = con.execute("SELECT target_category_id,map_type FROM mdm_category_map WHERE source_system=? AND source_code=?",
                      (src_system, sort_id or '')).fetchone()
    val = (row[0], row[1]) if row else (C.CAT_ROOT, "UNMAPPED")
    cache[key] = val
    return val

def col(row, *names):
    """按候选列名取值，兼容两文件字段差异"""
    for n in names:
        if n in row and row[n] not in (None, ''):
            return row[n]
    return None

# ---------- 过程台账 ----------
def step_init(con, batch_id):
    steps = [
        (1,"ADMIT","条码准入"),(2,"GROUP","按码分组"),(3,"DETECT","异物判别"),
        (4,"VOTE","逐字段投票"),(5,"CLASSIFY","分类归一"),(6,"MODE","众数落定"),(7,"WRITE","写主档"),
    ]
    for no, code, name in steps:
        con.execute("INSERT OR REPLACE INTO sys_gov_step(batch_id,step_no,step_code,step_name,status,operator) VALUES(?,?,?,?,?,?)",
                    (batch_id, no, code, name, "PENDING", "数据工程"))
    con.commit()

def step_done(con, batch_id, no, in_rows, out_rows, gate=None, gate_result=None, sec=0):
    con.execute("UPDATE sys_gov_step SET status='SUCCESS',input_rows=?,output_rows=?,gate_code=?,gate_result=?,started_at=started_at,finished_at=?,duration_sec=? WHERE batch_id=? AND step_no=?",
                (in_rows, out_rows, gate, gate_result, now(), sec, batch_id, no))
    con.commit()

def main():
    t0 = time.time()
    assert self_test(), "GSI 样例自测失败"
    C.log("[init] GSI 样例自测通过")
    if os.path.exists(C.TMP_DB): os.remove(C.TMP_DB)

    res = sqlite3.connect(C.RESULT_DB)
    res.execute("PRAGMA journal_mode=WAL")
    # 批次初始化
    res.execute("INSERT OR REPLACE INTO sys_gov_batch(batch_id,batch_type,rule_version,input_rows,started_at,status) VALUES(?,?,?,?,?,?)",
                (C.BATCH_ID, C.BATCH_TYPE, C.RULE_VERSION, 0, now(), "RUNNING"))
    res.commit()
    step_init(res, C.BATCH_ID)

    # ========== 第一遍：准入 + 分组 ==========
    tmp = sqlite3.connect(C.TMP_DB)
    tmp.execute("PRAGMA journal_mode=OFF")
    tmp.execute("PRAGMA synchronous=OFF")
    tmp.execute("CREATE TABLE grp(bc TEXT, src TEXT, name TEXT, sort_id TEXT, unit TEXT, inprice REAL, outprice REAL)")
    admit_cnt = {}     # 全量准入原因计数
    src_input = {"goods_csv":0, "merged_csv":0}
    src_keep  = {"goods_csv":0, "merged_csv":0}
    t1 = time.time()

    for src, path in (("goods_csv", C.SRC_GOODS), ("merged_csv", C.SRC_MERGED)):
        buf = []
        with open(path, encoding="utf-8-sig", newline="") as f:
            rd = csv.DictReader(f)
            for i, row in enumerate(rd):
                if C.SAMPLE_LIMIT and i >= C.SAMPLE_LIMIT:
                    break
                src_input[src] += 1
                bc = (row.get("BARCODE") or "").strip()
                ok, reason = admit(bc)
                admit_cnt[reason] = admit_cnt.get(reason, 0) + 1
                if not ok:
                    continue
                src_keep[src] += 1
                buf.append((bc, src,
                            col(row, "GODS_NAME"), (row.get("SORT_ID") or "").strip() or None,
                            col(row, "UNIT_ID", "UNIT_NAME"),
                            fnum(row.get("INPRICE")), fnum(row.get("OUTPRICE"))))
                if len(buf) >= 20000:
                    tmp.executemany("INSERT INTO grp VALUES(?,?,?,?,?,?,?)", buf)
                    buf.clear()
        if buf:
            tmp.executemany("INSERT INTO grp VALUES(?,?,?,?,?,?,?)", buf); buf.clear()
        C.log("[step1-2] %s 扫描完成：输入 %d，准入保留 %d" % (src, src_input[src], src_keep[src]))
    tmp.execute("CREATE INDEX idx_bc ON grp(bc)")
    tmp.commit()
    total_keep = src_keep["goods_csv"] + src_keep["merged_csv"]
    C.log("[step1] 全量准入：保留 %d，去除 %d，用时 %.1fs" % (total_keep, sum(src_input.values())-total_keep, time.time()-t1))
    step_done(res, C.BATCH_ID, 1, sum(src_input.values()), total_keep, "G0", "PASS", int(time.time()-t1))
    step_done(res, C.BATCH_ID, 2, total_keep, 0, "G1", "PASS", 0)

    # ========== 第二遍：逐组治理 ==========
    t2 = time.time()
    map_cache = {}
    # 分类路径缓存：避免每商品一次 SELECT（446万次查主键仍很慢）
    cat_cache = {r[0]: (r[1], r[2]) for r in res.execute("SELECT category_id,category_path,external_code FROM mdm_category")}
    # 上批次中位数：首轮无上批次 → 不启用 TIE_C4_MEDIAN（按方案首轮跳过）
    prev_median = None

    goods_buf = []      # 主档批量
    quar_buf = []       # 隔离区批量
    stats = {
        "groups": 0, "group_2票": 0, "group_1票": 0,
        "foreign": 0, "name_conflict": 0, "name_tie_contains": 0, "name_tie_trust": 0,
        "price_conflict": 0, "price_abnormal_drop": 0, "price_invert_drop": 0, "price_invert_pair_drop": 0, "price_invert_all_fallback": 0, "price_tie_trust": 0, "price_zero_drop": 0,
        "sort_conflict": 0, "unit_conflict": 0,
        "auto": 0, "ai": 0,
        "grade": {"A":0,"B":0,"C":0,"D":0},
        "cat_source": {"MAPPING":0,"UNCLASSIFIED":0},
    }

    def by_trust(cands):
        """cands: {value: [src,...]} → 权重高来源的候选值；平手取字典序稳定"""
        best_v, best_w = None, -1
        for v, srcs in cands.items():
            w = max(C.TRUST.get(s, 0.5) for s in srcs)
            if w > best_w or (w == best_w and best_v is not None and v < best_v):
                best_v, best_w = v, w
        return best_v

    def decide(cands, field, trace, name_conflict_flag=None):
        """众数落定 + 平票破局：返回 (采纳值, 规则编码, 是否自动)
        修复P1：价格异常清洗提到入口，单值同样校验（原本只有平票才清洗，致95条极端价入库）。
        修复P4：清洗后破局用 clean 而非原始 cands，杜绝选中已剔除异常值。
        """
        vals = [v for v in cands if v not in (None, "")]
        if len(vals) == 0: return None, "NULL", True
        # ---- 价格字段：入口统一清洗（单值+平票都过） ----
        if field in ("INPRICE", "OUTPRICE"):
            clean = {v: s for v, s in cands.items() if v not in (None, "") and 0 <= v < C.PRICE_ABNORMAL}
            dropped = len(vals) - len(clean)
            if dropped: stats["price_abnormal_drop"] += dropped
            # 修复M/N(有效性优先)：价格0多为"未录入占位"。当同时存在正数候选时，
            # 剔除0，只在正数间裁决，避免高权重来源的0压过低权重来源的真实价格
            # (实测售价2805条、进价13922条)。仅当全部为0时保留0(赠品/未录入不臆断删)。
            positive = {v: s for v, s in clean.items() if v > 0}
            if positive:
                if len(positive) < len(clean):
                    stats["price_zero_drop"] += (len(clean) - len(positive))
                clean = positive
            if len(clean) == 0:
                trace[field] = {"v": None, "rule": "CLEAN_ABNORMAL", "note": "全部候选为异常价格，采纳空"}
                return None, "CLEAN_ABNORMAL", True
            if len(clean) == 1:
                v = next(iter(clean))
                rule = "CLEAN_ABNORMAL" if dropped else "MODE"
                trace[field] = {"v": v, "src": clean[v][0], "rule": rule}
                return v, rule, True
            # 平票破局：用清洗后的 clean（P4修复）
            v = by_trust(clean); stats["price_tie_trust"] += 1
            rule = "TIE_C2_TRUST"
            if prev_median and field == "OUTPRICE":
                v = min(clean, key=lambda x: abs(x - prev_median)); rule = "TIE_C4_MEDIAN"
            trace[field] = {"v": v, "votes": "1:1", "rule": rule, "win": clean[v][0]}
            return v, rule, True
        # ---- 非价格字段 ----
        if len(vals) == 1:
            v = vals[0]
            trace[field] = {"v": v, "src": cands[v][0], "rule": "MODE"}
            return v, "MODE", True
        if field == "GOODS_NAME":
            v0, v1 = vals[0], vals[1]
            if v0 and v1 and v0 in v1:
                w, rule = v1, "TIE_C1_CONTAINS"; stats["name_tie_contains"] += 1
            elif v0 and v1 and v1 in v0:
                w, rule = v0, "TIE_C1_CONTAINS"; stats["name_tie_contains"] += 1
            else:
                w, rule = by_trust(cands), "TIE_C2_TRUST"; stats["name_tie_trust"] += 1
            trace[field] = {"v": w, "votes": "1:1", "rule": rule, "win": cands[w][0]}
            return w, rule, True
        # 单位/分类等：权重高者
        w = by_trust(cands)
        trace[field] = {"v": w, "votes": "1:1", "rule": "TIE_C2_TRUST", "win": cands[w][0]}
        return w, "TIE_C2_TRUST", True

    # 游标逐行，按 bc 流式分组（内存只驻留一组）
    cur = tmp.execute("SELECT bc,src,name,sort_id,unit,inprice,outprice FROM grp ORDER BY bc")
    group = []
    last_bc = None
    def process_group(bc, group):
        stats["groups"] += 1
        if len(group) >= 2: stats["group_2票"] += 1
        else: stats["group_1票"] += 1
        # ---- 步骤3：异物判别（仅2票，名称语义无关 → 隔离，禁止融合）----
        # 保守规则 is_foreign_goods：子串/公共bigram/Jaccard 任一命中即视为同物，不隔离
        if len(group) == 2:
            n0, n1 = group[0][2] or "", group[1][2] or ""
            if n0 and n1 and n0 != n1 and is_foreign_goods(n0, n1):
                stats["foreign"] += 1
                # 修复P5：保留两票来源与原始行快照，供人工溯源（原先只存名称，13.8万条需回原始CSV）
                r0, r1 = group[0], group[1]
                raw_a = json.dumps({"src":r0[1],"sort_id":r0[3],"unit":r0[4],"inprice":r0[5],"outprice":r0[6]}, ensure_ascii=False)
                raw_b = json.dumps({"src":r1[1],"sort_id":r1[3],"unit":r1[4],"inprice":r1[5],"outprice":r1[6]}, ensure_ascii=False)
                quar_buf.append((C.BATCH_ID, bc, "SAME_CODE_DIFF_GOODS", "GOODS_NAME",
                                 n0[:250], n1[:250], "同码异物：名称语义无关，禁止融合，需溯源重新赋码",
                                 r0[1], r1[1], raw_a, raw_b,
                                 None, "运营负责人", "OPEN",
                                 (datetime.datetime.now()+datetime.timedelta(days=7)).strftime("%Y-%m-%d %H:%M:%S")))
                return  # 不产主档
        trace = {}
        # ---- 步骤4：逐字段投票 ----
        def votes_of(idx):
            d = {}
            for r in group:
                v = r[idx]
                if v not in (None, ""):
                    d.setdefault(v, []).append(r[1])
            return d
        v_name  = votes_of(2)
        v_sort  = votes_of(3)
        v_unit  = votes_of(4)
        v_in    = votes_of(5)
        v_out   = votes_of(6)
        # 修复P3(方向修正)：逐票核对 (进价,售价)。
        # 治理原则：正常情况下 售价 ≥ 进价；若某票 in>out（倒挂），异常几乎总是【售价被低估】
        # （如 goods 进32/售2 是脏值，merged 进32/售38 才自洽）。因此剔除【倒挂票的售价】候选，
        # 让自洽票的售价胜出；而不是剔除进价（旧逻辑会把对的进价丢掉、又采纳错的低价）。
        # 只有当所有票都倒挂、剔除后售价无候选时，才保留原售价候选走后续兜底。
        v_out_original = {k: list(v) for k, v in v_out.items()}  # 保留原始，供全倒挂回退
        for r in group:
            pin, pout, rsrc = r[5], r[6], r[1]
            if pin is not None and pout is not None and pin > pout:
                stats["price_invert_pair_drop"] += 1
                if pout in v_out and rsrc in v_out[pout]:
                    v_out[pout].remove(rsrc)
                    if not v_out[pout]:
                        del v_out[pout]
        if not v_out:  # 全部票价都倒挂 → 回退原始售价候选，交后置兜底处理
            v_out = v_out_original
            stats["price_invert_all_fallback"] += 1
        # ---- 步骤6：众数落定 ----
        if len(v_name) >= 2: stats["name_conflict"] += 1
        if len(v_sort) >= 2: stats["sort_conflict"] += 1
        if len(v_unit) >= 2: stats["unit_conflict"] += 1
        if len(v_out) >= 2: stats["price_conflict"] += 1
        name, r_name, _ = decide(v_name, "GOODS_NAME", trace)
        unit, r_unit, _ = decide(v_unit, "UNIT_ID", trace)
        inprice, r_in, _ = decide(v_in, "INPRICE", trace)
        outprice, r_out, _ = decide(v_out, "OUTPRICE", trace)
        # 倒挂修正：若采纳进价>采纳售价，置进价=None 并记 trace
        if inprice is not None and outprice is not None and inprice > outprice:
            stats["price_invert_drop"] += 1
            trace["INPRICE"] = {"v": inprice, "rule": "DROP_INVERT", "note": "进价>售价，采纳空"}
            inprice = None
        if name in (None, ""):
            name = "(无名商品)"
        # ---- 步骤5：分类归一 ----
        # 收集所有来源 sort_id 候选，经映射表归一，再按来源权重裁决
        sort_cands = {}   # target_id -> [(map_type, source), ...]
        for r in group:
            sid = r[3]
            tgt, mt = pick_map(res, r[1], sid, map_cache)
            sort_cands.setdefault(tgt, []).append((mt, r[1]))
        cat_src_final_src = None   # 修复P2：记录分类真实采纳来源
        # 修复A(有效性优先)：未分类 C00 是"缺失占位"，不是有效分类。
        # 只要存在任一有效分类(非C00)，剔除所有 C00 候选，仅在有效候选间按来源权重裁决；
        # 否则(全是C00)才保留 C00。避免高权重来源的"未分类"压过低权重来源的有效分类(实测22万条)。
        effective_cands = {k: v for k, v in sort_cands.items() if k != C.CAT_ROOT}
        if effective_cands:
            sort_cands = effective_cands
        if len(sort_cands) == 1:
            cat_id = next(iter(sort_cands))
            cat_src = sort_cands[cat_id][0][0]
            cat_src_final_src = sort_cands[cat_id][0][1]
        else:
            # 冲突：遍历各 target 的来源，取权重最高来源对应的 target，并记住该来源
            best = None; bestw = -1; best_src = None
            for tgt, lst in sort_cands.items():
                # 取该 target 下权重最高的来源
                local_src = max(lst, key=lambda x: C.TRUST.get(x[1], 0.5))[1]
                w = C.TRUST.get(local_src, 0.5)
                if w > bestw or (w == bestw and best is not None and tgt < best):
                    best, bestw, best_src = tgt, w, local_src
            cat_id = best
            cat_src = "MAPPING"
            cat_src_final_src = best_src
            trace["SORT_ID"] = {"v": cat_id, "votes": "1:1", "rule": "TIE_C2_TRUST", "win": best_src}
        # 主档 category_source 合法枚举：ADOPT/MAPPING/AI_FILLBACK/UNCLASSIFIED（UNMAPPED 是映射表 map_type，不用于主档）
        cat_src_final = "MAPPING" if cat_src in ("DIRECT","ROLLUP","FILLBACK","MAPPING") else "UNCLASSIFIED"
        if cat_id == C.CAT_ROOT: cat_src_final = "UNCLASSIFIED"
        stats["cat_source"][cat_src_final] = stats["cat_source"].get(cat_src_final,0)+1
        crow = cat_cache.get(cat_id)
        cat_path = crow[0] if crow else ("/%s/"%C.CAT_ROOT)
        cat_conf = 1.0 if cat_src_final=="MAPPING" else None
        # ---- 质量分级 ----
        n_fields = 5
        filled = sum(1 for v in (name, cat_id, unit, inprice, outprice) if v not in (None,""))
        conflict_cnt = int(len(v_name)>=2)+int(len(v_sort)>=2)+int(len(v_unit)>=2)+int(len(v_out)>=2)
        if cat_id == C.CAT_ROOT:
            grade = "B"   # 未分类但条码合规、字段可用 → 可用待补全
        elif conflict_cnt >= 3:
            grade = "C"   # 多维冲突（修复P6：移除恒为0的force_c死条件）
        elif filled >= 4:
            grade = "A"
        else:
            grade = "B"
        score = round(filled/n_fields*100 - conflict_cnt*2, 2)
        stats["grade"][grade] += 1
        # ---- 规则判定数（自动 vs AI）：本次 AI 关闭，全部自动 ----
        stats["auto"] += 1
        # 修复P2：分类来源写真实命中的 src_system，不再写死 goods_csv
        trace["CATEGORY"] = {"v": cat_id, "src": cat_src_final_src or "na", "rule": cat_src_final}
        goods_buf.append((bc, name, cat_id, cat_path, cat_src_final, cat_conf, unit,
                          inprice, outprice, grade, score,
                          json.dumps(trace, ensure_ascii=False, separators=(",",":")),
                          C.BATCH_ID, 1, "ACTIVE"))
        if len(goods_buf) >= C.BATCH_SIZE:
            flush_goods()

    def flush_goods():
        if not goods_buf: return
        res.executemany("""INSERT INTO mdm_goods(barcode,goods_name,category_id,category_path,category_source,category_confidence,unit_id,inprice,outprice,quality_grade,quality_score,decision_trace,governance_batch,version,status)
            VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
            ON CONFLICT(barcode) DO UPDATE SET goods_name=excluded.goods_name,outprice=excluded.outprice,
            decision_trace=excluded.decision_trace,governance_batch=excluded.governance_batch,version=mdm_goods.version+1""", goods_buf)
        goods_buf.clear()

    for row in cur:
        bc = row[0]
        if last_bc is None: last_bc = bc
        if bc != last_bc:
            process_group(last_bc, group)
            group = []; last_bc = bc
        group.append(row)
    if group:
        process_group(last_bc, group)
    flush_goods()

    # 隔离区批量写
    if quar_buf:
        res.executemany("""INSERT INTO dq_quarantine(batch_id,barcode,issue_type,conflict_field,value_a,value_b,reason,source_a,source_b,raw_a,raw_b,decision,owner,status,sla_deadline)
            VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""", quar_buf)
    res.commit()
    C.log("[step3-6] 逐组治理完成：%d 组，异物隔离 %d，用时 %.1fs" % (stats["groups"], stats["foreign"], time.time()-t2))
    for no in (3,4,5,6):
        step_done(res, C.BATCH_ID, no, stats["groups"], stats["groups"], "G2" if no==6 else None, "PASS" if no==6 else None, 0)

    # ===== 步骤7：批次回填 + 步骤台账 =====
    step_done(res, C.BATCH_ID, 7, stats["groups"], stats["groups"]-stats["foreign"], "G3", "PASS", 0)
    valid = total_keep
    excluded = sum(src_input.values()) - valid
    res.execute("""UPDATE sys_gov_batch SET input_rows=?,valid_rows=?,excluded_rows=?,output_rows=?,quarantined_rows=?,
        recategorized_rows=?,auto_decided_rows=?,ai_decided_rows=?,finished_at=?,status='SUCCESS',remark=?
        WHERE batch_id=?""",
        (sum(src_input.values()), valid, excluded, stats["groups"]-stats["foreign"], stats["foreign"],
         stats["cat_source"].get("MAPPING",0), stats["auto"], stats["ai"], now(),
         "AI关闭降级；EAN8原生8位不升位；首轮跳过TIE_C4_MEDIAN", C.BATCH_ID))
    res.commit()

    # 汇总
    summary = {
        "batch_id": C.BATCH_ID, "rule_version": C.RULE_VERSION,
        "input_rows": sum(src_input.values()), "valid_rows": valid, "excluded_rows": excluded,
        "admit_cnt": admit_cnt, "src_input": src_input, "src_keep": src_keep,
        "output_rows": stats["groups"]-stats["foreign"], "quarantined": stats["foreign"],
        "stats": stats,
        "elapsed_sec": round(time.time()-t0,1),
    }
    with open(os.path.join(C.OUTPUT, "governance_summary.json"), "w", encoding="utf-8") as fp:
        json.dump(summary, fp, ensure_ascii=False, indent=2)
    C.log("[done] 全量完成：主档 %d，隔离 %d，用时 %.1fs" % (summary["output_rows"], stats["foreign"], summary["elapsed_sec"]))
    C.log("[done] 准入明细: %s" % json.dumps(admit_cnt, ensure_ascii=False))
    C.log("[done] 质量分布: %s" % json.dumps(stats["grade"]))

    # 删除临时库
    tmp.close()
    for suffix in ("", "-wal", "-shm"):
        p = C.TMP_DB + suffix
        if os.path.exists(p): os.remove(p)
    C.log("[cleanup] 临时分组库已删除")
    res.close()

if __name__ == "__main__":
    main()
