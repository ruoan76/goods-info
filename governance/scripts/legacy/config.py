# -*- coding: utf-8 -*-
"""方案一治理执行 · 全局配置
配置与代码分离：改阈值/权重/版本不改流水线代码（重算覆盖的前提）。
"""
import os

# ---------- 数据库（PG 主库；SQLite 成果库仅作历史归档/回退） ----------
DB_BACKEND = "postgresql"   # postgresql | sqlite（历史脚本仍读 RESULT_DB 时用 sqlite）
PG_DSN = os.environ.get("GOODS_MDM_PG_DSN", "host=127.0.0.1 port=5432 dbname=goods_mdm user=goods_app")

# ---------- 路径 ----------
BASE = "/data/projects/goods-info"
SRC_MERGED = os.path.join(BASE, "ods_lx_grtdb_pub_goodsinfo_merged.csv")
SRC_GOODS  = os.path.join(BASE, "商品信息.csv")
WORK       = os.path.join(BASE, "data", "working", "governance-legacy")
OUTPUT     = os.path.join(BASE, "reports", "evidence", "governance-legacy")
TMP_DB     = os.path.join(WORK, "data", "grp_tmp.sqlite3")   # 第一遍分组临时库（计算产物，用完删除）
RESULT_DB  = os.path.join(BASE, "data", "archive", "governance", "goods_mdm.sqlite3")        # 成果库（SQLite 等价实现）

# 测试模式：用环境变量覆盖路径与批次，跑小样本不污染成果库
if os.environ.get("GOV_TEST"):
    TMP_DB    = os.path.join(WORK, "data", "grp_test.sqlite3")
    RESULT_DB = os.path.join(WORK, "data", "test_result.sqlite3")
    BATCH_ID  = "GOV-TEST-0001"
    SAMPLE_LIMIT = int(os.environ.get("GOV_TEST_N", "10000"))
else:
    SAMPLE_LIMIT = 0

# ---------- 批次与版本 ----------
BATCH_ID    = "GOV-20261122-01"
BATCH_TYPE  = "FULL"
RULE_VERSION = "r3.2+llm-off+prompt-na+catmap-1"   # 规则+模型+提示词+分类映射快照；本次 AI 关闭降级

# ---------- 来源权重（TIE_C2_TRUST / 分类冲突裁决）----------
TRUST = {"goods_csv": 0.9, "merged_csv": 0.7}

# ---------- 阈值 ----------
JACCARD_FOREIGN = 0.2      # 同码异物判别阈值（< 判疑似异物 → 隔离）
AI_ENABLED      = False    # 送模合规未定论 → AI 语义步骤关闭；词典命中走规则，未命中降级 UNCLASSIFIED
AI_CONF_AUTO    = 0.9      # AI 回填自动落定阈值（本次不启用）
PRICE_ABNORMAL  = 99999.0  # 价格异常上限
PRICE_HIGH      = 10000.0  # 价格高额告警线

# ---------- 分类 ----------
UNCLASSIFIED_ID = "01999999"   # 未分类占位（external_code）
CAT_ROOT = "C00"               # 未分类内部 id

# ---------- 写库批量 ----------
BATCH_SIZE = 5000

# ---------- 日志 ----------
def log(msg):
    print(msg, flush=True)
