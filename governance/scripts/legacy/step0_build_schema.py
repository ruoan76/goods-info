# -*- coding: utf-8 -*-
"""阶段1：建成果库骨架（SQLite 等价 10 表 4 视图）+ 从 goods.csv 抽取分类基线
SQLite 相对 MySQL DDL 的等价改写：
  - JSON 类型 → TEXT（存 json.dumps 字符串）
  - AUTO_INCREMENT → INTEGER PRIMARY KEY AUTOINCREMENT
  - ON DUPLICATE KEY UPDATE → INSERT ... ON CONFLICT(barcode) DO UPDATE
  - 注释沿用，不建 scan_price_event（治理阶段不启用）
"""
import os, sqlite3, sys
sys.path.insert(0, os.path.dirname(__file__))
import config as C

def build_schema(con):
    con.executescript("""
    PRAGMA journal_mode=WAL;
    PRAGMA synchronous=NORMAL;

    CREATE TABLE IF NOT EXISTS mdm_goods (
      barcode TEXT PRIMARY KEY,
      goods_name TEXT NOT NULL,
      category_id TEXT, category_path TEXT, category_source TEXT,
      category_confidence REAL,
      unit_id TEXT, inprice REAL, outprice REAL,
      quality_grade TEXT NOT NULL, quality_score REAL,
      decision_trace TEXT,
      governance_batch TEXT NOT NULL, version INTEGER NOT NULL DEFAULT 1,
      status TEXT NOT NULL DEFAULT 'ACTIVE',
      created_at TEXT DEFAULT CURRENT_TIMESTAMP, updated_at TEXT DEFAULT CURRENT_TIMESTAMP
    );
    CREATE INDEX IF NOT EXISTS idx_g_category ON mdm_goods(category_id);
    CREATE INDEX IF NOT EXISTS idx_g_grade ON mdm_goods(quality_grade, quality_score);
    CREATE INDEX IF NOT EXISTS idx_g_batch ON mdm_goods(governance_batch);

    CREATE TABLE IF NOT EXISTS mdm_category (
      category_id TEXT PRIMARY KEY, parent_id TEXT, category_level INTEGER NOT NULL,
      category_path TEXT NOT NULL, category_name TEXT NOT NULL, external_code TEXT,
      is_leaf INTEGER NOT NULL DEFAULT 1, sort_order INTEGER NOT NULL DEFAULT 0,
      attr_template_id TEXT, quality_grade TEXT,
      status TEXT NOT NULL DEFAULT 'ACTIVE', version INTEGER NOT NULL DEFAULT 1
    );
    CREATE INDEX IF NOT EXISTS idx_c_parent ON mdm_category(parent_id);
    CREATE INDEX IF NOT EXISTS idx_c_path ON mdm_category(category_path);
    CREATE INDEX IF NOT EXISTS idx_c_external ON mdm_category(external_code);

    CREATE TABLE IF NOT EXISTS mdm_category_map (
      map_id INTEGER PRIMARY KEY AUTOINCREMENT,
      source_system TEXT NOT NULL, source_code TEXT NOT NULL, source_name TEXT,
      target_category_id TEXT NOT NULL, map_type TEXT NOT NULL, rule_code TEXT,
      confidence REAL, row_count INTEGER NOT NULL DEFAULT 0,
      status TEXT NOT NULL DEFAULT 'ACTIVE',
      UNIQUE(source_system, source_code)
    );
    CREATE INDEX IF NOT EXISTS idx_m_target ON mdm_category_map(target_category_id);
    CREATE INDEX IF NOT EXISTS idx_m_type ON mdm_category_map(map_type, status);

    CREATE TABLE IF NOT EXISTS mdm_barcode_alias (
      alias_id INTEGER PRIMARY KEY AUTOINCREMENT,
      alias_barcode TEXT NOT NULL, master_barcode TEXT NOT NULL, alias_type TEXT NOT NULL,
      created_at TEXT DEFAULT CURRENT_TIMESTAMP,
      UNIQUE(alias_barcode, alias_type)
    );
    CREATE INDEX IF NOT EXISTS idx_a_master ON mdm_barcode_alias(master_barcode);

    CREATE TABLE IF NOT EXISTS dq_quarantine (
      quarantine_id INTEGER PRIMARY KEY AUTOINCREMENT,
      batch_id TEXT NOT NULL, barcode TEXT NOT NULL, issue_type TEXT NOT NULL,
      conflict_field TEXT, value_a TEXT, value_b TEXT, reason TEXT,
      source_a TEXT, source_b TEXT, raw_a TEXT, raw_b TEXT,
      decision TEXT, owner TEXT, status TEXT NOT NULL DEFAULT 'OPEN',
      sla_deadline TEXT, resolution TEXT,
      created_at TEXT DEFAULT CURRENT_TIMESTAMP, resolved_at TEXT
    );
    CREATE INDEX IF NOT EXISTS idx_q_barcode ON dq_quarantine(barcode);
    CREATE INDEX IF NOT EXISTS idx_q_type ON dq_quarantine(issue_type, status);

    CREATE TABLE IF NOT EXISTS sys_gov_batch (
      batch_id TEXT PRIMARY KEY, batch_type TEXT NOT NULL, rule_version TEXT NOT NULL,
      input_rows INTEGER NOT NULL DEFAULT 0, valid_rows INTEGER NOT NULL DEFAULT 0,
      excluded_rows INTEGER NOT NULL DEFAULT 0, output_rows INTEGER NOT NULL DEFAULT 0,
      quarantined_rows INTEGER NOT NULL DEFAULT 0, recategorized_rows INTEGER NOT NULL DEFAULT 0,
      auto_decided_rows INTEGER NOT NULL DEFAULT 0, ai_decided_rows INTEGER NOT NULL DEFAULT 0,
      started_at TEXT NOT NULL, finished_at TEXT, status TEXT NOT NULL, remark TEXT
    );

    CREATE TABLE IF NOT EXISTS sys_source_trust (
      source_code TEXT PRIMARY KEY, source_name TEXT NOT NULL,
      trust_weight REAL NOT NULL DEFAULT 1.0, enabled INTEGER NOT NULL DEFAULT 1, remark TEXT
    );

    CREATE TABLE IF NOT EXISTS sys_gov_step (
      step_id INTEGER PRIMARY KEY AUTOINCREMENT,
      batch_id TEXT NOT NULL, step_no INTEGER NOT NULL, step_code TEXT NOT NULL,
      step_name TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'PENDING',
      input_rows INTEGER NOT NULL DEFAULT 0, output_rows INTEGER NOT NULL DEFAULT 0,
      error_code TEXT, error_msg TEXT, retry_count INTEGER NOT NULL DEFAULT 0,
      gate_code TEXT, gate_result TEXT, started_at TEXT, finished_at TEXT,
      duration_sec INTEGER, operator TEXT,
      UNIQUE(batch_id, step_no)
    );

    CREATE TABLE IF NOT EXISTS sys_data_catalog (
      asset_id TEXT PRIMARY KEY, asset_name TEXT NOT NULL, asset_type TEXT NOT NULL,
      layer TEXT NOT NULL, grain TEXT, primary_key TEXT, purpose TEXT, source_system TEXT,
      update_freq TEXT, owner TEXT, sensitivity TEXT, retention TEXT,
      version INTEGER NOT NULL DEFAULT 1, updated_at TEXT DEFAULT CURRENT_TIMESTAMP
    );

    CREATE TABLE IF NOT EXISTS sys_field_dict (
      dict_id INTEGER PRIMARY KEY AUTOINCREMENT,
      table_name TEXT NOT NULL, column_name TEXT NOT NULL, cn_name TEXT, description TEXT,
      data_type TEXT, nullable INTEGER, is_pk INTEGER NOT NULL DEFAULT 0,
      value_domain TEXT, source_expr TEXT, sensitivity TEXT, owner TEXT,
      version INTEGER NOT NULL DEFAULT 1, updated_at TEXT DEFAULT CURRENT_TIMESTAMP,
      UNIQUE(table_name, column_name)
    );

    CREATE VIEW IF NOT EXISTS v_goods_category_stat AS
      SELECT g.barcode, g.goods_name, g.category_id, g.category_path, g.category_source,
             g.outprice, g.inprice, g.status, g.quality_grade,
             c2.category_name AS leaf_name, c1.category_name AS parent_name,
             c1.category_id AS parent_id, g.governance_batch
      FROM mdm_goods g
      LEFT JOIN mdm_category c2 ON g.category_id = c2.category_id
      LEFT JOIN mdm_category c1 ON c2.parent_id = c1.category_id;

    CREATE VIEW IF NOT EXISTS v_category_quality AS
      SELECT c.category_id, c.category_name, c.category_level, c.quality_grade,
             COUNT(g.barcode) AS goods_count,
             SUM(CASE WHEN g.category_source='AI_FILLBACK' THEN 1 ELSE 0 END) AS ai_filled,
             SUM(CASE WHEN g.category_source='UNCLASSIFIED' THEN 1 ELSE 0 END) AS unclassified
      FROM mdm_category c LEFT JOIN mdm_goods g ON g.category_id = c.category_id
      GROUP BY c.category_id, c.category_name, c.category_level, c.quality_grade;

    CREATE VIEW IF NOT EXISTS v_gov_process AS
      SELECT b.batch_id, b.batch_type, b.status AS batch_status, b.rule_version,
             b.input_rows, b.output_rows, s.step_no, s.step_name, s.status AS step_status,
             s.input_rows AS step_in, s.output_rows AS step_out, s.retry_count,
             s.gate_code, s.gate_result, s.error_code, s.operator, s.duration_sec
      FROM sys_gov_batch b LEFT JOIN sys_gov_step s ON s.batch_id=b.batch_id
      ORDER BY b.started_at DESC, s.step_no;

    CREATE VIEW IF NOT EXISTS v_catalog_lineage AS
      SELECT d.table_name, d.column_name, d.cn_name, d.source_expr AS field_lineage,
             c.source_system, c.update_freq, c.owner, c.sensitivity
      FROM sys_field_dict d JOIN sys_data_catalog c ON c.asset_id=d.table_name
      WHERE d.source_expr IS NOT NULL
      ORDER BY d.table_name, d.column_name;
    """)
    # 来源权重默认值
    con.execute("INSERT OR REPLACE INTO sys_source_trust VALUES(?,?,?,?,?)",
                ("goods_csv","商品信息.csv",0.9,1,"字段更全，默认优先"))
    con.execute("INSERT OR REPLACE INTO sys_source_trust VALUES(?,?,?,?,?)",
                ("merged_csv","merged.csv",0.7,1,"池大但稀疏，创建时间被统一改写"))
    con.commit()

def extract_category_seed(con):
    """从 goods.csv 抽 SORT_ID↔名称、ID↔父ID（实测 0 冲突），按 02/03 编码生成 category_id + 物化路径"""
    import csv
    # id -> {name, parent}
    id_info = {}
    with open(C.SRC_GOODS, encoding="utf-8-sig", newline="") as f:
        for row in csv.DictReader(f):
            sid = (row.get("SORT_ID") or "").strip()
            if not sid or sid in id_info:
                continue
            id_info[sid] = {
                "name": (row.get("SORT_NAME") or "").strip(),
                "parent": (row.get("PARENT_SORT_ID") or "").strip(),
                "pname": (row.get("PARENT_SORT_NAME") or "").strip(),
            }
    # 大类 = parent 集合（02开头）；未分类 = 01999999（父 -1）
    parents = sorted({v["parent"] for v in id_info.values() if v["parent"] and v["parent"] != "-1"})
    # 内部稳定 id：大类 C01..C10，末级 C01xx
    pmap = {}   # external 02xxxxxx -> internal Cxx
    for i, p in enumerate(parents, 1):
        pmap[p] = "C%02d" % i
    # 先插大类
    for p in parents:
        cid = pmap[p]
        # 大类名称取子级 pname（实测一致）
        pname = next((v["pname"] for v in id_info.values() if v["parent"]==p and v["pname"]), p)
        con.execute("INSERT OR REPLACE INTO mdm_category VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
                    (cid, None, 1, "/%s/"%cid, pname, p, 0, i, None, None, "ACTIVE", 1))
    # 末级：03xxxxxx，父为 02xxxxxx
    leaf_counter = {}
    for sid, v in sorted(id_info.items()):
        if sid == "01999999":
            continue
        if sid in parents:
            continue
        par = v["parent"]
        p_int = pmap.get(par, "C00")
        leaf_counter[p_int] = leaf_counter.get(p_int, 0) + 1
        cid = "%s%02d" % (p_int, leaf_counter[p_int])
        path = "/%s/%s/" % (p_int, cid)
        con.execute("INSERT OR REPLACE INTO mdm_category VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
                    (cid, p_int, 2, path, v["name"] or sid, sid, 1, leaf_counter[p_int], None, None, "ACTIVE", 1))
    # 未分类占位
    con.execute("INSERT OR REPLACE INTO mdm_category VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
                (C.CAT_ROOT, None, 1, "/%s/"%C.CAT_ROOT, "未分类", C.UNCLASSIFIED_ID, 1, 0, None, None, "ACTIVE", 1))
    con.commit()

    # 分类映射表：internal id by external code（含大类/末级/未分类）
    ext2int = {row[0]: row[1] for row in con.execute("SELECT external_code, category_id FROM mdm_category WHERE external_code IS NOT NULL")}
    ext2int[C.UNCLASSIFIED_ID] = C.CAT_ROOT

    # 生成映射：goods 来源全部码 DIRECT（未分类标 UNMAPPED）；merged 来源码按交集 DIRECT / 独有卷烟细分 ROLLUP
    goods_codes = set(id_info.keys())
    merged_codes = set()
    with open(C.SRC_MERGED, encoding="utf-8-sig", newline="") as f:
        for row in csv.DictReader(f):
            s = (row.get("SORT_ID") or "").strip()
            if s:
                merged_codes.add(s)
    # 卷烟末级 internal id（名称含"卷烟"或"烟"）
    tobacco_target = None
    for row in con.execute("SELECT category_id, category_name FROM mdm_category WHERE category_level=2"):
        if "卷烟" in (row[1] or "") or "烟" in (row[1] or ""):
            tobacco_target = row[0]; break
    if not tobacco_target:
        # 兜底：大类下第一个末级
        tobacco_target = con.execute("SELECT category_id FROM mdm_category WHERE category_level=2 LIMIT 1").fetchone()[0]

    n_direct = n_rollup = n_unmapped = 0
    for code in sorted(goods_codes):
        if code == C.UNCLASSIFIED_ID:
            tgt, mt, rc = C.CAT_ROOT, "UNMAPPED", "UNMAPPED"
        else:
            tgt, mt, rc = ext2int.get(code), "DIRECT", "CODE_MAP"
        if tgt is None:
            tgt, mt, rc = C.CAT_ROOT, "UNMAPPED", "UNMAPPED"
        if mt == "UNMAPPED": n_unmapped += 1
        else: n_direct += 1
        con.execute("INSERT OR REPLACE INTO mdm_category_map(source_system,source_code,source_name,target_category_id,map_type,rule_code,confidence,row_count,status) VALUES(?,?,?,?,?,?,?,?,?)",
                    ("goods_csv", code, id_info[code]["name"], tgt, mt, rc, 1.0 if mt=="DIRECT" else None, 0, "ACTIVE"))
    for code in sorted(merged_codes):
        if code == C.UNCLASSIFIED_ID:
            tgt, mt, rc = C.CAT_ROOT, "UNMAPPED", "UNMAPPED"; n_unmapped += 1
        elif code in goods_codes and code in ext2int:
            tgt, mt, rc = ext2int[code], "DIRECT", "CODE_MAP"; n_direct += 1
        else:
            # merged 独有码（55 卷烟细分为主）上卷到卷烟末级
            tgt, mt, rc = tobacco_target, "ROLLUP", "NAME_MAP"; n_rollup += 1
        con.execute("INSERT OR REPLACE INTO mdm_category_map(source_system,source_code,source_name,target_category_id,map_type,rule_code,confidence,row_count,status) VALUES(?,?,?,?,?,?,?,?,?)",
                    ("merged_csv", code, id_info.get(code,{}).get("name"), tgt, mt, rc, 0.9 if mt=="ROLLUP" else (1.0 if mt=="DIRECT" else None), 0, "ACTIVE"))
    con.commit()
    return {
        "parents": len(parents), "leaf_codes": len([c for c in id_info if c not in parents and c!=C.UNCLASSIFIED_ID]),
        "goods_codes": len(goods_codes), "merged_codes": len(merged_codes),
        "map_direct": n_direct, "map_rollup": n_rollup, "map_unmapped": n_unmapped,
        "tobacco_target": tobacco_target,
    }

def main():
    import json, time
    t0 = time.time()
    con = sqlite3.connect(C.RESULT_DB)
    build_schema(con)
    C.log("[step0] 成果库骨架建成：10 表 4 视图")
    seed = extract_category_seed(con)
    C.log("[step0] 分类基线：%s" % json.dumps(seed, ensure_ascii=False))
    # 资产目录登记（16 项）
    assets = [
      ("mdm_goods","商品主档黄金记录","TABLE","RESULT","一条码一条黄金记录","barcode","治理后唯一可信商品主档","治理流水线","FULL_BATCH","数据工程部","内部"),
      ("mdm_category","分类维表","TABLE","RESULT","分类树节点","category_id","N级分类树+物化路径","goods.csv","ON_DEMAND","业务运营部","公开"),
      ("mdm_category_map","分类来源映射","TABLE","RESULT","来源码→统一分类","source_system+source_code","各来源分类码归一","两源CSV","FULL_BATCH","业务运营部","公开"),
      ("mdm_barcode_alias","条码别名","TABLE","RESULT","别名条码","alias_barcode+alias_type","一物多码映射","治理流水线","ON_DEMAND","数据工程部","内部"),
      ("dq_quarantine","隔离区","TABLE","RESULT","待处理异常条码","quarantine_id","同码异物/D级/分类低置信","治理流水线","FULL_BATCH","运营负责人","内部"),
      ("sys_gov_batch","治理批次","TABLE","MANAGEMENT","批次","batch_id","规则版本与输入输出统计","治理流水线","FULL_BATCH","数据工程部","内部"),
      ("sys_source_trust","来源可信度","TABLE","MANAGEMENT","来源","source_code","平票破局权重","配置","ON_DEMAND","数据工程部","内部"),
      ("sys_gov_step","治理步骤台账","TABLE","MANAGEMENT","批次内步骤","batch_id+step_no","七步状态/对账/关卡","治理流水线","FULL_BATCH","数据工程部","内部"),
      ("sys_data_catalog","数据资产目录","TABLE","MANAGEMENT","资产","asset_id","资产登记与发现","配置","ON_DEMAND","数据治理组","内部"),
      ("sys_field_dict","字段数据字典","TABLE","MANAGEMENT","字段","table_name+column_name","字段口径与字段级血缘","配置","ON_DEMAND","数据治理组","内部"),
      ("v_goods_category_stat","分类统计宽表","VIEW","STAT","商品-分类扁平","-","分类统计直接GROUP BY","-","ON_DEMAND","业务运营部","公开"),
      ("v_category_quality","分类质量看板","VIEW","STAT","分类覆盖率","-","监控覆盖率/未分类率","-","ON_DEMAND","业务运营部","公开"),
      ("v_gov_process","过程看板","VIEW","STAT","批次-步骤","-","过程进度与对账","-","ON_DEMAND","数据工程部","内部"),
      ("v_catalog_lineage","字段血缘查询","VIEW","STAT","字段血缘","-","字段级血缘+责任人","-","ON_DEMAND","数据治理组","内部"),
      ("ods_lx_grtdb_pub_goodsinfo_merged.csv","merged源快照","FILE","SOURCE","行级","file","原始快照与回查","外部系统","ON_DEMAND","数据工程部","敏感"),
      ("商品信息.csv","商品信息源快照","FILE","SOURCE","行级","file","原始快照与回查","外部系统","ON_DEMAND","数据工程部","敏感"),
    ]
    con.executemany("INSERT OR REPLACE INTO sys_data_catalog(asset_id,asset_name,asset_type,layer,grain,primary_key,purpose,source_system,update_freq,owner,sensitivity) VALUES(?,?,?,?,?,?,?,?,?,?,?)", assets)
    # 字段字典（核心字段血缘）
    fd = [
      ("mdm_goods","barcode","商品条码","规范化主键=商品唯一标识","VARCHAR(32)","N",1,"8或13位","BARCODE 规范化(校验位通过)","内部","数据工程部"),
      ("mdm_goods","goods_name","商品名称","众数采纳名称","TEXT","N",0,"-","MODE(GODS_NAME:goods_csv+merged_csv;平票TIE_C1/C2)","内部","数据工程部"),
      ("mdm_goods","category_id","统一末级分类","统计稳定锚点","TEXT","Y",0,"关联mdm_category","mdm_category_map.target_category_id(DIRECT/ROLLUP/FILLBACK)","公开","业务运营部"),
      ("mdm_goods","category_path","分类物化路径","任意层级前缀聚合","TEXT","Y",0,"/Cxx/Cxxyy/","mdm_category.category_path","公开","业务运营部"),
      ("mdm_goods","category_source","分类来源","ADOPT/MAPPING/AI_FILLBACK/UNCLASSIFIED","TEXT","Y",0,"4类","分类归一规则","公开","业务运营部"),
      ("mdm_goods","unit_id","单位编码","小包装单位","TEXT","Y",0,"-","MODE(UNIT_ID)","内部","数据工程部"),
      ("mdm_goods","inprice","众数进价","唯一值","REAL","Y",0,"-","MODE(INPRICE 剔除异常与倒挂;平票TIE_C2/C4)","内部","数据工程部"),
      ("mdm_goods","outprice","众数参考价","参考价非权威成交价","REAL","Y",0,"-","MODE(OUTPRICE 剔除异常与倒挂;平票TIE_C2/C4_MEDIAN)","内部","数据工程部"),
      ("mdm_goods","quality_grade","质量等级","A/B/C/D","TEXT","N",0,"A/B/C/D","QUALITY_SCORE(完整/一致/唯一/有效/可信)","内部","数据工程部"),
      ("mdm_goods","decision_trace","决策依据","每字段采纳值+来源+规则","TEXT","Y",0,"JSON","每字段{ v,src,rule }冲突字段附votes/win（值级血缘）","内部","数据工程部"),
      ("mdm_goods","governance_batch","治理批次","产出批次","TEXT","N",0,"-","sys_gov_batch.batch_id","内部","数据工程部"),
    ]
    con.executemany("INSERT OR REPLACE INTO sys_field_dict(table_name,column_name,cn_name,description,data_type,nullable,is_pk,value_domain,source_expr,sensitivity,owner) VALUES(?,?,?,?,?,?,?,?,?,?,?)", fd)
    con.commit()
    con.close()
    C.log("[step0] 完成，用时 %.1fs" % (time.time()-t0))

if __name__ == "__main__":
    main()
