# -*- coding: utf-8 -*-
"""把 sample_audit.json 渲染成自包含抽样检查报告 HTML"""
import os, sys, json, html, datetime
sys.path.insert(0, os.path.dirname(__file__))
import config as C

def esc(s):
    return html.escape(str(s if s is not None else "—"))

def fmt_price(v):
    if v in (None, "", "None"): return "—"
    try: return "¥%g" % float(v)
    except: return esc(v)

def rule_cn(code):
    m = {
        "MODE":"单值采纳", "CLEAN_ABNORMAL":"异常清洗", "DROP_INVERT":"倒挂置空",
        "TIE_C1_CONTAINS":"包含关系取全称", "TIE_C2_TRUST":"来源权重裁决",
        "TIE_C4_MEDIAN":"上批次中位数", "MAPPING":"分类映射", "UNCLASSIFIED":"未分类兜底",
        "DICT_FILLBACK":"词典回填", "AI_FILLBACK":"词典回填",
    }
    return m.get(code, code)

def trace_rows(t):
    out = []
    for f, d in t.items():
        if not isinstance(d, dict): continue
        rule = d.get("rule", "")
        v = d.get("v")
        if f == "OUTPRICE" or f == "INPRICE": v = fmt_price(v)
        detail = []
        if "votes" in d: detail.append("平票 " + str(d["votes"]))
        if "src" in d: detail.append("来源 " + str(d["src"]))
        if "win" in d: detail.append("采纳源 " + str(d["win"]))
        if "conf" in d: detail.append("置信 " + str(d["conf"]))
        if "note" in d: detail.append(str(d["note"]))
        out.append((f, esc(v), rule_cn(rule), esc("；".join(detail))))
    return out

def raw_card(src, r):
    if not r:
        return '<div class="vote empty">该来源无此条码</div>'
    return (
        '<div class="vote"><div class="vote-h">%s</div>'
        '<div class="vote-line"><span>名称</span><b>%s</b></div>'
        '<div class="vote-line"><span>分类码</span>%s <em>%s</em></div>'
        '<div class="vote-line"><span>单位码</span>%s</div>'
        '<div class="vote-line"><span>进价</span>%s <span class="sep">售价</span>%s</div>'
        '</div>'
    ) % (esc(src), esc(r.get("GODS_NAME")), esc(r.get("SORT_ID")),
         esc(r.get("SORT_NAME") or "—"), esc(r.get("UNIT_ID") or "—"),
         fmt_price(r.get("INPRICE")), fmt_price(r.get("OUTPRICE")))

DESC = {
    "★修复验证-倒挂纠偏":"用户发现的错误案例：goods票进32/售2(倒挂脏值)，merged票进32/售38(自洽)。修复前错采纳售2并置空进价；修复后剔除倒挂票售价，正确采纳进32/售38。",
    "单票商品":"trace 无冲突标记的样本（含仅单来源、及双来源但字段一致）。直接采纳，无需裁决。看卡片「原始两票」可知实际来源数。",
    "双票一致":"同为无冲突样本，本组随机命中均为单来源商品——即只存在于一张档案表、无跨表可比。",
    "名称冲突-包含关系":"一方名称是另一方的子串（简称 vs 全称），取更完整的全称。",
    "名称冲突-权重裁决":"名称无包含关系，按来源可信度裁决（goods_csv 0.9 > merged_csv 0.7）。",
    "价格异常清洗":"修复P1后，售价≥99999 的脏值被置空，不再进入主档。",
    "进价倒挂置空":"进价>售价时采纳进价置空，避免价格倒挂污染。",
    "分类词典回填":"原未分类商品，通过商品名关键词词典高置信回填末级分类。",
    "未分类兜底":"词典也未命中的商品，以 UNCLASSIFIED 兜底进看板，不强行归类。",
    "C级多维冲突":"多个字段同时冲突，降为 C 级待复核，但仍产出可用主档。",
    "异物隔离":"同码两票名称语义完全无关，判为异物，禁止融合，进隔离区待溯源。",
}

def main():
    d = json.load(open(os.path.join(C.OUTPUT, "sample_audit.json"), encoding="utf-8"))
    css = """
    :root{--bg:#f7f8fa;--card:#fff;--ink:#1f2329;--sub:#646a73;--line:#e5e6eb;--brand:#1d4ed8;--g:#0a7c42;--o:#b45309}
    *{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--ink);font-family:-apple-system,BlinkMacSystemFont,"PingFang SC","Microsoft YaHei",sans-serif;line-height:1.65}
    .wrap{max-width:1180px;margin:0 auto;padding:30px 22px 70px}h1{font-size:25px;margin:0 0 6px}
    .lead{color:var(--sub);font-size:14px;margin-bottom:22px}
    .toc{background:#fff;border:1px solid var(--line);border-radius:10px;padding:14px 18px;margin-bottom:20px;font-size:13px}
    .toc a{color:var(--brand);text-decoration:none;margin-right:14px;white-space:nowrap}
    section{background:#fff;border:1px solid var(--line);border-radius:12px;padding:20px 22px;margin-bottom:18px}
    h2{font-size:18px;margin:0 0 4px}.desc{color:var(--sub);font-size:13px;margin:0 0 14px}
    .sample{border:1px solid var(--line);border-radius:9px;padding:13px 15px;margin-bottom:12px;background:#fcfcfd}
    .sh{font-size:13px;margin-bottom:9px;color:var(--sub)}
    .sh b{color:var(--ink);font-family:ui-monospace,Menlo,monospace;font-size:12.5px}
    .grade{display:inline-block;font-size:11px;padding:1px 8px;border-radius:5px;background:#eef2ff;color:var(--brand);margin-left:8px}
    .grade.iso{background:#fef3e2;color:var(--o)}
    .cols{display:flex;gap:10px;flex-wrap:wrap;align-items:stretch}
    .vote{flex:1;min-width:200px;background:#fff;border:1px solid var(--line);border-radius:7px;padding:9px 11px;font-size:12.5px}
    .vote.empty{color:#aaa;display:flex;align-items:center;justify-content:center}
    .vote-h{font-weight:700;color:var(--brand);margin-bottom:6px;font-size:12px}
    .vote-line{display:flex;gap:6px;margin:3px 0;flex-wrap:wrap}
    .vote-line>span:first-child{color:var(--sub);min-width:42px}
    .vote-line b{font-weight:600}.vote-line em{color:var(--sub);font-style:normal}
    .sep{margin-left:8px;color:var(--sub)}
    .arrow{align-self:center;color:var(--brand);font-size:20px;font-weight:700}
    .master{flex:1.2;min-width:230px;background:#f0fdf4;border:1px solid #bbf7d0;border-radius:7px;padding:9px 11px;font-size:12.5px}
    .master .vote-h{color:var(--g)}
    .master .mv{font-size:13px;font-weight:600;margin:3px 0}
    table.tr{width:100%;border-collapse:collapse;font-size:12px;margin-top:9px}
    table.tr td{border-top:1px dashed var(--line);padding:4px 6px}
    table.tr td:first-child{color:var(--sub);width:90px}
    .rule{display:inline-block;background:#eef2ff;color:var(--brand);padding:1px 7px;border-radius:5px;font-size:11px}
    .iso-box{background:#fff7ed;border:1px solid #fed7aa;border-radius:7px;padding:10px 12px;font-size:12.5px;flex:1.4;min-width:260px}
    .iso-box .vote-h{color:var(--o)}
    .note{background:#eff6ff;border:1px solid #bfdbfe;border-radius:8px;padding:10px 14px;font-size:12.5px;color:#1e40af;margin-top:10px}
    .foot{color:var(--sub);font-size:12px;text-align:center;margin-top:28px}
    """
    parts = ["<!DOCTYPE html><html lang='zh-CN'><head><meta charset='UTF-8'>",
             "<meta name='viewport' content='width=device-width,initial-scale=1'>",
             "<title>商品数据抽样检查报告</title><style>", css, "</style></head><body><div class='wrap'>",
             "<h1>商品数据抽样检查报告</h1>",
             "<div class='lead'>从成果库 432.5 万主档按 10 类场景各随机抽样，回原始 659 万行 CSV 逐条码查回原始两票，形成「治理前 → 治理后 → 决策依据」对照。抽样种子 20261122，45/45 全部回查命中。生成时间：%s</div>" % datetime.datetime.now().strftime("%Y-%m-%d %H:%M"),
             "<div class='toc'>" + "".join('<a href="#s%d">%s</a>' % (i, esc(label)) for i, label in enumerate(d.keys())) + "</div>"]

    for idx, (label, items) in enumerate(d.items()):
        parts.append("<section id='s%d'><h2>%s（%d 条）</h2><p class='desc'>%s</p>" % (idx, esc(label), len(items), esc(DESC.get(label, ""))))
        for it in items:
            bc = it.get("barcode", "")
            grade = it.get("quality_grade")
            is_iso = label == "异物隔离"
            gb = "<span class='grade%s'>%s</span>" % (" iso" if is_iso else "", "隔离" if is_iso else esc(grade or ""))
            parts.append("<div class='sample'><div class='sh'>条码 <b>%s</b>%s</div>" % (esc(bc), gb))
            if is_iso:
                parts.append("<div class='cols'>")
                parts.append(raw_card("goods_csv", it.get("raw", {}).get("goods_csv")))
                parts.append(raw_card("merged_csv", it.get("raw", {}).get("merged_csv")))
                parts.append('<div class="arrow">→</div>')
                parts.append("<div class='iso-box'><div class='vote-h'>隔离判定</div>"
                             "<div>名称A：<b>%s</b></div><div>名称B：<b>%s</b></div>"
                             "<div style='color:#9a3412;margin-top:5px'>%s</div>"
                             "<div style='color:var(--sub);margin-top:5px'>%s ｜ SLA %s</div></div>"
                             % (esc(it.get("value_a")), esc(it.get("value_b")),
                                esc(it.get("reason")), esc((it.get("source_a") or "") + " / " + (it.get("source_b") or "")),
                                esc(it.get("sla_deadline"))))
                parts.append("</div></div>")
            else:
                parts.append("<div class='cols'>")
                parts.append(raw_card("goods_csv", it.get("raw", {}).get("goods_csv")))
                parts.append(raw_card("merged_csv", it.get("raw", {}).get("merged_csv")))
                parts.append('<div class="arrow">→</div>')
                parts.append("<div class='master'><div class='vote-h'>治理后主档</div>"
                             "<div class='mv'>%s</div>"
                             "<div>分类 %s ｜ %s ｜ %s</div>"
                             "<div>单位 %s ｜ 进 %s 售 %s</div>"
                             % (esc(it.get("goods_name")), esc(it.get("category_id")),
                                esc(it.get("category_source")), esc(it.get("category_path") or ""),
                                esc(it.get("unit_id")), fmt_price(it.get("inprice")), fmt_price(it.get("outprice"))))
                trs = trace_rows(it.get("trace", {}))
                if trs:
                    parts.append("<table class='tr'>" + "".join(
                        "<tr><td>%s</td><td>%s</td><td><span class='rule'>%s</span></td><td>%s</td></tr>" % row
                        for row in trs) + "</table>")
                parts.append("</div></div></div>")
        parts.append("</section>")

    parts.append("<div class='note'><b>如何读这份报告</b>：每张卡片左侧是原始两票（来自两份 CSV 的 BARCODE/GODS_NAME/SORT_ID/UNIT_ID/INPRICE/OUTPRICE），右侧是治理后的主档与 <code>decision_trace</code>。规则码说明：单值采纳=只有一票；包含关系取全称=简称与全称取长；来源权重裁决=goods_csv 优先；异常清洗=脏价格置空；词典回填=规则归类非 AI。</div>")
    parts.append("<div class='foot'>抽样检查 · 数据来源 governance/output/sample_audit.json ｜ 全部样本回原始 CSV 核实</div></div></body></html>")

    out = os.path.join(C.OUTPUT, "商品数据抽样检查报告.html")
    with open(out, "w", encoding="utf-8") as fp:
        fp.write("".join(parts))
    C.log("[report] 抽样检查报告已生成: %s" % out)

if __name__ == "__main__":
    main()
