"""数据质量检查域 DAO。

规则注册表 CHECKS 是唯一口径来源：检查执行、明细下钻、作废/修复动作共用同一 where，
保证"查出来的就是治理的"。条件里只使用 IMMUTABLE DB 函数与常量与参考表，不接受用户输入。

口径来源（治理批次沉淀）:
- R41: 全零条码 / 空白名称
- R42: GS1 前缀分配表 / 限制流通段 / 前缀合规但名称异常（非69码）
- R44: 名称噪音(可修复) / 缺价 / 缺单位 / 同名不同码 / 冻结字典比对
- 方案二: 一码多品隔离区
"""
from __future__ import annotations

import time
import uuid
from typing import Any

from ..services.categories import goods_category_path
from ..services.ironrules import register_voided_bans
from .goods import PRICE_PENDING_SQL

RULE_VERSION = "r47-price-v1"

QUARANTINE_CHECK_ID = "quarantine_conflict"
DUPLICATE_CHECK_ID = "name_duplicate"

CHECKS: list[dict[str, Any]] = [
    {
        "id": "barcode_zero",
        "name": "全零条码",
        "desc": "条码为全零（GS1 校验对全零无防御，属历史脏数据）",
        "severity": "HIGH",
        "voidable": True,
        "repairable": False,
        "weight": 2,
        "where": "g.barcode ~ '^0+$'",
        "extra": "''::text",
    },
    {
        "id": "barcode_format",
        "name": "条码格式非标准",
        "desc": "非纯数字，或长度不是 8/12/13/14 位",
        "severity": "HIGH",
        "voidable": True,
        "repairable": False,
        "weight": 2,
        "where": "NOT (g.barcode ~ '^[0-9]{8}$' OR g.barcode ~ '^[0-9]{12}$' "
                 "OR g.barcode ~ '^[0-9]{13}$' OR g.barcode ~ '^[0-9]{14}$')",
        "extra": "'长度 ' || length(g.barcode)",
    },
    {
        "id": "barcode_checkdigit",
        "name": "GS1 校验位错误",
        "desc": "条码位数与格式合规但校验位计算不符（扫码器无法正确识读）",
        "severity": "HIGH",
        "voidable": True,
        "repairable": False,
        "weight": 2,
        "where": "NOT gs1_check_ok(g.barcode)",
        "extra": "''::text",
    },
    {
        "id": "barcode_prefix_unallocated",
        "name": "条码前缀未分配（自编码）",
        "desc": "3 位前缀不在 GS1 官方分配表内，确定为企业自造码",
        "severity": "HIGH",
        "voidable": True,
        "repairable": False,
        "weight": 2,
        "where": "g.barcode ~ '^[0-9]{8}$|^[0-9]{12}$|^[0-9]{13}$|^[0-9]{14}$' "
                 "AND NOT gs1_prefix_allocated(substring(g.barcode, 1, 3)) "
                 "AND NOT barcode_prefix_restricted(substring(g.barcode, 1, 3))",
        "extra": "'前缀 ' || substring(g.barcode, 1, 3)",
    },
    {
        "id": "barcode_restricted_prefix",
        "name": "店内码 / 限制流通段",
        "desc": "前缀为 020-029 / 040-049 / 200-299（GS1 限制流通段，仅限店内使用）",
        "severity": "HIGH",
        "voidable": True,
        "repairable": False,
        "weight": 2,
        "where": "substring(g.barcode, 1, 3) BETWEEN '020' AND '029' "
                 "OR substring(g.barcode, 1, 3) BETWEEN '040' AND '049' "
                 "OR substring(g.barcode, 1, 3) BETWEEN '200' AND '299'",
        "extra": "'前缀段 ' || substring(g.barcode, 1, 3)",
    },
    {
        "id": "name_blank",
        "name": "空白名称",
        "desc": "商品名称为空或纯空格",
        "severity": "HIGH",
        "voidable": True,
        "repairable": False,
        "weight": 2,
        "where": "g.goods_name IS NULL OR btrim(g.goods_name) = ''",
        "extra": "''::text",
    },
    {
        "id": "name_lowquality",
        "name": "名称质量分低",
        "desc": "硬垃圾名称拦截：评分 < 30（v2 六维评分：长度/语言构成/乱码/规格型号/品类词/噪音；乱码、纯符号、长数字串、短外文串；全量抽样确认为真垃圾）",
        "severity": "MID",
        "voidable": True,
        "repairable": False,
        "weight": 1,
        "where": "name_quality_score(g.goods_name) < 30",
        "extra": "'评分 ' || name_quality_score(g.goods_name)",
    },
    {
        "id": "name_suspect",
        "name": "名称可疑待补全",
        "desc": "评分 30-39（泛称单字名、短品牌名、无品类词短名：正当但可辨识度不足，建议人工补全，不计入健康分）",
        "severity": "LOW",
        "voidable": False,
        "repairable": False,
        "weight": 0,
        "where": "int4range(30, 40) @> name_quality_score(g.goods_name)",
        "extra": "'评分 ' || name_quality_score(g.goods_name)",
    },
    {
        "id": "barcode_valid_prefix_badname",
        "name": "前缀合规但名称异常（非69码）",
        "desc": "前缀在 GS1 分配表内但非 69 开头，且名称质量分 < 30（v2 硬垃圾口径，疑似贴牌自编码；R42 曾按 <40 口径作废一批）",
        "severity": "MID",
        "voidable": True,
        "repairable": False,
        "weight": 1,
        "where": "substring(g.barcode, 1, 2) <> '69' "
                 "AND gs1_prefix_allocated(substring(g.barcode, 1, 3)) "
                 "AND NOT barcode_prefix_restricted(substring(g.barcode, 1, 3)) "
                 "AND name_quality_score(g.goods_name) < 30",
        "extra": "'前缀 ' || substring(g.barcode, 1, 3) || ' · 评分 ' || name_quality_score(g.goods_name)",
    },
    {
        "id": "name_noise",
        "name": "名称格式噪音",
        "desc": "名称含换行/制表符/全角空格/首尾空格/连续空格（可一键规范化修复，只改格式不改内容）",
        "severity": "MID",
        "voidable": False,
        "repairable": True,
        "weight": 0.5,
        "where": "g.goods_name ~ E'[\\r\\n\\t\\u3000]' "
                 "OR g.goods_name <> btrim(g.goods_name) OR g.goods_name ~ '  +'",
        "extra": "''::text",
    },
    {
        "id": "name_duplicate",
        "name": "同名不同码",
        "desc": "同一条码体系内多个条码使用完全相同的名称（多渠道导入重复建档，需人工裁决合并）",
        "severity": "MID",
        "voidable": False,
        "repairable": False,
        "weight": 0.5,
        "where": "",  # 特殊检查：按名称分组
        "extra": "",
    },
    {
        "id": "price_missing",
        "name": "价格待补",
        "desc": "进价或售价缺失或为零（治理动作走「价格待补清单」，不提供作废）",
        "severity": "MID",
        "voidable": False,
        "repairable": False,
        "weight": 0.5,
        "where": PRICE_PENDING_SQL,
        "extra": "CASE WHEN coalesce(g.inprice, 0)=0 AND coalesce(g.outprice, 0)=0 THEN '进价+售价缺失' "
                 "WHEN coalesce(g.inprice, 0)=0 THEN '进价待补' ELSE '售价待补' END",
    },
    {
        "id": "unit_missing",
        "name": "单位缺失",
        "desc": "未设置计量单位（影响出入库与报表口径）",
        "severity": "MID",
        "voidable": False,
        "repairable": False,
        "weight": 0.5,
        "where": "g.unit_id IS NULL OR g.unit_id = ''",
        "extra": "''::text",
    },
    {
        "id": "category_empty",
        "name": "未分类商品",
        "desc": "分类为空或驻留在 C00 待分类桶（治理动作是重新分类，不提供作废）",
        "severity": "MID",
        "voidable": False,
        "repairable": False,
        "weight": 1,
        "where": "g.category_id IS NULL OR g.category_id = 'C00'",
        "extra": "coalesce(g.category_id, '（空）')",
    },
    {
        "id": "category_not_in_dict",
        "name": "分类不在冻结字典",
        "desc": "分类不在业务确认的 48 组冻结字典内（冻结字典在 ref_category_dict，新增类目需业务确认）",
        "severity": "MID",
        "voidable": False,
        "repairable": True,
        "weight": 1,
        "where": "g.category_id IS NOT NULL AND g.category_id <> 'C00' "
                 "AND NOT EXISTS (SELECT 1 FROM ref_category_dict r WHERE r.l2_id = g.category_id)",
        "extra": "g.category_id || ' · ' || coalesce(c.category_name, '悬挂')",
    },
    {
        "id": QUARANTINE_CHECK_ID,
        "name": "隔离区一码多品",
        "desc": "同一条码对应不同商品描述，待治理裁决（本系统禁止新增/修改，可批量关闭结案）",
        "severity": "MID",
        "voidable": False,
        "repairable": False,
        "weight": 1,
        "where": "",  # 特殊检查：扫 dq_quarantine
        "extra": "",
    },
]

CHECK_BY_ID = {c["id"]: c for c in CHECKS}

# 修复动作注册表：check_id -> 修复定义（new_expr 基于别名 g 的字段表达式）
REPAIRS: dict[str, dict[str, str]] = {
    "name_noise": {
        "label": "名称格式规范化（去换行/制表符/全角空格，压缩连续空格，去首尾空白）",
        "field": "goods_name",
        "new_expr": "btrim(regexp_replace(regexp_replace(g.goods_name, "
                    "E'[\\r\\n\\t\\u3000]+', ' ', 'g'), ' +', ' ', 'g'))",
    },
    "category_not_in_dict": {
        "label": "悬挂/字典外分类重置为 C00 待分类桶",
        "field": "category_id",
        "new_expr": "'C00'",
    },
}

_ITEM_FROM = (
    "FROM mdm_goods g "
    "LEFT JOIN mdm_category c ON c.category_id = g.category_id"
)


def get_check(check_id: str) -> dict[str, Any] | None:
    return CHECK_BY_ID.get(check_id)


def scanned_rows(cur) -> int:
    cur.execute("SELECT count(*) FROM mdm_goods WHERE status='ACTIVE'")
    return cur.fetchone()[0]


def _count_issue(cur, check: dict) -> int:
    if check["id"] == QUARANTINE_CHECK_ID:
        cur.execute(
            "SELECT count(*) FROM dq_quarantine "
            "WHERE status='OPEN' AND issue_type='SAME_CODE_DIFF_GOODS'"
        )
    elif check["id"] == DUPLICATE_CHECK_ID:
        cur.execute(
            """SELECT count(*) FROM (
                 SELECT btrim(goods_name) FROM mdm_goods
                 WHERE status='ACTIVE' AND goods_name IS NOT NULL AND btrim(goods_name) <> ''
                 GROUP BY 1 HAVING count(DISTINCT barcode) > 1
               ) d"""
        )
    else:
        cur.execute(
            f"SELECT count(*) FROM mdm_goods g "
            f"WHERE g.status='ACTIVE' AND ({check['where']})"
        )
    return cur.fetchone()[0]


def _record_run(cur, check_id: str, operator: str, issue: int, scanned: int,
                duration_ms: int, status: str = "SUCCESS", error: str | None = None) -> str:
    run_id = f"DQR-{uuid.uuid4().hex[:12]}"
    cur.execute(
        "INSERT INTO dq_check_run (run_id, check_id, issue_count, scanned_rows,"
        " operator, status, error, duration_ms, started_at, rule_version)"
        " VALUES (%s,%s,%s,%s,%s,%s,%s,%s, statement_timestamp()::text, %s)",
        (run_id, check_id, issue, scanned, operator, status, error, duration_ms, RULE_VERSION),
    )
    return run_id


def record_failed_check(cur, check_id: str, operator: str) -> None:
    _record_run(cur, check_id, operator, 0, 0, 0, status="FAILED", error="检查执行失败")


def run_check(cur, check_id: str, operator: str) -> dict:
    """执行检查：计数 + 落台账。只读检查，无数据改动。"""
    check = CHECK_BY_ID[check_id]
    t0 = time.monotonic()
    scanned = scanned_rows(cur)
    issue = _count_issue(cur, check)
    duration_ms = int((time.monotonic() - t0) * 1000)
    run_id = _record_run(cur, check_id, operator, issue, scanned, duration_ms)
    return {"run_id": run_id, "check_id": check_id, "issue_count": issue,
            "scanned_rows": scanned, "duration_ms": duration_ms, "rule_version": RULE_VERSION}


def refresh_checks(cur, operator: str) -> dict[str, int]:
    """重算同一事务快照的检查结果，名称评分只计算一次。"""
    scanned = scanned_rows(cur)
    score_expr = "name_quality_score(g.goods_name)"
    score_checks = [check for check in CHECKS if score_expr in check["where"]]
    aggregates = ", ".join(
        f"count(*) FILTER (WHERE ({check['where'].replace(score_expr, 'g.name_score')}))"
        for check in score_checks
    )
    started = time.monotonic()
    cur.execute(
        f"""WITH scored AS MATERIALIZED (
                SELECT g.barcode, {score_expr} AS name_score
                FROM mdm_goods g WHERE g.status='ACTIVE'
            )
            SELECT {aggregates} FROM scored g"""
    )
    counts = dict(zip((check["id"] for check in score_checks), cur.fetchone()))
    elapsed_ms = int((time.monotonic() - started) * 1000)
    for check_id, issue_count in counts.items():
        _record_run(cur, check_id, operator, issue_count, scanned, elapsed_ms)
    for check in CHECKS:
        check_id = check["id"]
        if check_id in counts:
            continue
        started = time.monotonic()
        counts[check_id] = _count_issue(cur, check)
        elapsed_ms = int((time.monotonic() - started) * 1000)
        _record_run(cur, check_id, operator, counts[check_id], scanned, elapsed_ms)
    return counts


def list_checks(cur) -> list[dict]:
    """检查项定义 + 每项最近一次执行结果。"""
    cur.execute(
        """SELECT DISTINCT ON (check_id)
                  check_id, issue_count, operator, started_at, duration_ms, status, rule_version
           FROM dq_check_run WHERE rule_version=%s
           ORDER BY check_id, started_at DESC, run_id DESC""", (RULE_VERSION,)
    )
    last = {r[0]: r for r in cur.fetchall()}
    out = []
    for c in CHECKS:
        lr = last.get(c["id"])
        out.append({
            "id": c["id"], "name": c["name"], "desc": c["desc"],
            "severity": c["severity"], "voidable": c["voidable"],
            "repairable": c["repairable"],
            "last_run": {
                "issue_count": lr[1], "operator": lr[2],
                "started_at": lr[3], "duration_ms": lr[4], "status": lr[5], "rule_version": lr[6],
            } if lr else None,
        })
    return out


def list_runs(cur, limit: int = 30) -> list[dict]:
    cur.execute(
        "SELECT run_id, check_id, issue_count, scanned_rows, operator, status,"
        " duration_ms, started_at, rule_version"
        " FROM dq_check_run ORDER BY started_at DESC, run_id DESC LIMIT %s",
        (limit,),
    )
    return [
        {"run_id": r[0], "check_id": r[1], "issue_count": r[2],
         "scanned_rows": r[3], "operator": r[4], "status": r[5],
         "duration_ms": r[6], "started_at": r[7]}
        for r in cur.fetchall()
    ]


def list_items(cur, check_id: str, page: int, page_size: int) -> dict:
    """问题明细下钻（分页）。"""
    check = CHECK_BY_ID[check_id]
    total = _count_issue(cur, check)
    offset = (page - 1) * page_size
    if check["id"] == QUARANTINE_CHECK_ID:
        cur.execute(
            """SELECT quarantine_id, barcode, conflict_field, value_a, value_b, created_at
               FROM dq_quarantine
               WHERE status='OPEN' AND issue_type='SAME_CODE_DIFF_GOODS'
               ORDER BY quarantine_id LIMIT %s OFFSET %s""",
            (page_size, offset),
        )
        rows = [
            {"barcode": r[1], "goods_name": r[3] or "", "category": r[2] or "",
             "extra": r[4] or "", "created_at": r[5]}
            for r in cur.fetchall()
        ]
    elif check["id"] == DUPLICATE_CHECK_ID:
        # 按名称分组展示：名称 / 涉及商品数 / 分类散布
        cur.execute(
            """SELECT nm, cnt, cats FROM (
                 SELECT btrim(g.goods_name) nm, count(*) cnt,
                        string_agg(DISTINCT coalesce(c.category_name, '未分类'), ',') cats
                 {_FROM}
                 WHERE g.status='ACTIVE' AND g.goods_name IS NOT NULL AND btrim(g.goods_name) <> ''
                 GROUP BY 1 HAVING count(DISTINCT g.barcode) > 1
                 ORDER BY cnt DESC
                 LIMIT %s OFFSET %s
               ) x""".replace("{_FROM}", _ITEM_FROM),
            (page_size, offset),
        )
        rows = [
            {"barcode": "—", "goods_name": r[0], "category": r[2] or "",
             "extra": f"{r[1]} 个商品共用此名"}
            for r in cur.fetchall()
        ]
    else:
        cur.execute(
            f"""SELECT g.barcode, g.goods_name,
                       coalesce(c.category_name, '未分类'), {check['extra']}
                {_ITEM_FROM}
                WHERE g.status='ACTIVE' AND ({check['where']})
                ORDER BY g.barcode LIMIT %s OFFSET %s""",
            (page_size, offset),
        )
        rows = [
            {"barcode": r[0], "goods_name": r[1], "category": r[2], "extra": r[3]}
            for r in cur.fetchall()
        ]
    return {"items": rows, "total": total, "page": page,
            "page_size": page_size, "has_more": offset + len(rows) < total}


def export_sql(check_id: str) -> tuple[list[str], str, list]:
    """导出定义：返回 (表头, 查询SQL, 参数)。SQL 由路由层用命名游标流式执行。"""
    check = CHECK_BY_ID[check_id]
    if check_id == QUARANTINE_CHECK_ID:
        header = ["隔离ID", "条码", "冲突字段", "候选值A", "候选值B", "发现时间"]
        sql = ("SELECT quarantine_id, barcode, conflict_field, value_a, value_b, created_at"
               " FROM dq_quarantine"
               " WHERE status='OPEN' AND issue_type='SAME_CODE_DIFF_GOODS'"
               " ORDER BY quarantine_id")
        return header, sql, []
    if check_id == DUPLICATE_CHECK_ID:
        header = ["商品名称", "条码", "分类", "补充信息"]
        sql = (
            "SELECT btrim(g.goods_name), g.barcode,"
            " coalesce(c.category_name, '未分类'), ''"
            " FROM mdm_goods g LEFT JOIN mdm_category c ON c.category_id=g.category_id"
            " WHERE g.status='ACTIVE' AND g.goods_name IS NOT NULL AND btrim(g.goods_name) <> ''"
            " AND btrim(g.goods_name) IN ("
            "   SELECT btrim(goods_name) FROM mdm_goods"
            "   WHERE status='ACTIVE' AND goods_name IS NOT NULL AND btrim(goods_name) <> ''"
            "   GROUP BY 1 HAVING count(DISTINCT barcode) > 1)"
            " ORDER BY btrim(g.goods_name), g.barcode"
        )
        return header, sql, []
    header = ["条码", "商品名称", "分类", "补充信息"]
    sql = (f"SELECT g.barcode, g.goods_name, coalesce(c.category_name, '未分类'),"
           f" {check['extra']}"
           f" {_ITEM_FROM}"
           f" WHERE g.status='ACTIVE' AND ({check['where']})"
           f" ORDER BY g.barcode")
    return header, sql, []


def summary(cur) -> dict:
    """质量总览：健康分 + 关键指标 + 各检查最近问题数。

    健康分按当前规则版本的各次实测基数加权。
    尚缺检查结果时，unknown_checks 列出待测项，健康分待定。
    """
    cur.execute("SELECT count(*) FROM mdm_goods WHERE status='ACTIVE'")
    active = cur.fetchone()[0]
    cur.execute("SELECT count(*) FROM mdm_goods WHERE status='VOIDED'")
    voided = cur.fetchone()[0]
    cur.execute(
        "SELECT count(*) FROM dq_quarantine WHERE status='OPEN'"
        " AND issue_type='SAME_CODE_DIFF_GOODS'"
    )
    quarantine_open = cur.fetchone()[0]

    cur.execute(
        """SELECT DISTINCT ON (check_id)
                  check_id, issue_count, started_at, scanned_rows
           FROM dq_check_run WHERE status='SUCCESS' AND rule_version=%s
           ORDER BY check_id, started_at DESC, run_id DESC""", (RULE_VERSION,)
    )
    latest = {r[0]: r[1:] for r in cur.fetchall()}

    penalty = 0.0
    per_check = []
    unknown = []
    for c in CHECKS:
        lr = latest.get(c["id"])
        if lr is None:
            unknown.append({"id": c["id"], "name": c["name"]})
            issue = None
        else:
            issue = lr[0]
            if lr[2] > 0:
                penalty += c["weight"] * issue / lr[2] * 100
        per_check.append({"id": c["id"], "name": c["name"],
                          "severity": c["severity"],
                          "issue_count": issue,
                          "measured_at": lr[1] if lr else None})
    score = max(0.0, round(100 - penalty, 1)) if active and not unknown else None
    return {
        "health_score": score,
        "rule_version": RULE_VERSION,
        "active_total": active,
        "voided_total": voided,
        "quarantine_open": quarantine_open,
        "penalty": round(penalty, 1),
        "unknown_checks": unknown,
        "checks": per_check,
    }


def void_by_check(cur, check_id: str, operator: str) -> dict:
    """按检查口径整批作废（Steward 专属，单事务由路由层提交）。

    快照 gov_dq_void_snapshot + history + sys_gov_batch 台账；作废后回写一次
    检查结果（应清零），用户侧"执行检查→作废"闭环自证。
    """
    check = CHECK_BY_ID[check_id]
    if not check["voidable"]:
        raise ValueError(f"检查项 {check_id} 不支持作废动作")
    # 事务级咨询锁：同一检查项的治理动作串行化，防双击/并发重复提交
    cur.execute("SELECT pg_advisory_xact_lock(hashtext(%s))",
                (f"dq-void-{check_id}",))
    batch_id = f"DQ-{uuid.uuid4().hex[:24]}"

    # 目标集（事务内临时表，随事务提交/回滚）
    cur.execute(
        f"""CREATE TEMP TABLE dq_void_targets ON COMMIT DROP AS
            SELECT g.barcode, g.goods_name, g.category_id, g.status, g.version
            {_ITEM_FROM}
            WHERE g.status='ACTIVE' AND ({check['where']})
            ORDER BY g.barcode FOR UPDATE OF g"""
    )
    cur.execute("SELECT count(*) FROM dq_void_targets")
    n = cur.fetchone()[0]
    if n == 0:
        return {"voided": 0, "batch_id": batch_id}

    cur.execute(
        "INSERT INTO sys_gov_batch (batch_id, batch_type, rule_version,"
        " input_rows, started_at, status)"
        " VALUES (%s,'DATA_FIX',%s,%s, now()::text,'RUNNING')",
        (batch_id, f"DQ_VOID_{check_id}", n),
    )
    cur.execute(
        """INSERT INTO gov_dq_void_snapshot
           (barcode, goods_name, category_id, status, version, check_id, batch_id, snap_at)
           SELECT barcode, goods_name, category_id, status, version,
                  %s, %s, now()::text
           FROM dq_void_targets""",
        (check_id, batch_id),
    )
    cur.execute(
        """UPDATE mdm_goods g SET status='VOIDED', version=g.version+1, updated_at=now()::text
           FROM dq_void_targets t
           WHERE g.barcode=t.barcode AND g.version=t.version AND g.status=t.status"""
    )
    if cur.rowcount != n:
        raise RuntimeError("批量作废的写入数量与锁定目标不一致")
    register_voided_bans(cur, "SELECT barcode FROM dq_void_targets")
    cur.execute(
        """INSERT INTO mdm_goods_history (barcode, field_name, old_value, new_value,
                                          rule_code, batch_id)
           SELECT barcode, 'status', 'ACTIVE', 'VOIDED',
                  'DQ_VOID(' || %s || ')', %s
           FROM dq_void_targets""",
        (check_id, batch_id),
    )
    remark = (
        f"质量检查页作废动作: 检查项={check_id}, 检查项名称={check['name']}, "
        f"操作人={operator}, 口径=DQ规则注册表"
    )
    cur.execute(
        """UPDATE sys_gov_batch SET finished_at=now()::text,
               valid_rows=%s, output_rows=%s, excluded_rows=0, status='SUCCESS',
               remark=%s
           WHERE batch_id=%s""",
        (n, n, remark, batch_id),
    )

    # 作废后回写检查结果（应清零，形成闭环）
    post = _count_issue(cur, check)
    _record_run(cur, check_id, operator, post, scanned_rows(cur), 0)
    return {"voided": n, "post_issue_count": post, "batch_id": batch_id}


def repair_by_check(cur, check_id: str, operator: str) -> dict:
    """按修复定义整批修复（Steward 专属）。

    支持字段级快照 gov_dq_repair_snapshot + history + sys_gov_batch 台账；
    修复后回写检查结果（应清零）闭环自证。
    """
    check = CHECK_BY_ID[check_id]
    if not check["repairable"]:
        raise ValueError(f"检查项 {check_id} 不支持修复动作")
    # 事务级咨询锁：防双击/并发重复修复
    cur.execute("SELECT pg_advisory_xact_lock(hashtext(%s))",
                (f"dq-repair-{check_id}",))
    rep = REPAIRS[check_id]
    batch_id = f"DQR-{uuid.uuid4().hex[:24]}"

    cur.execute(
        f"""CREATE TEMP TABLE dq_repair_targets ON COMMIT DROP AS
            SELECT g.barcode, g.version,
                   {'g.goods_name' if rep['field'] == 'goods_name' else 'g.category_id'} AS old_val,
                   {rep['new_expr']} AS new_val
            {_ITEM_FROM}
            WHERE g.status='ACTIVE' AND ({check['where']})
            ORDER BY g.barcode FOR UPDATE OF g"""
    )
    cur.execute("SELECT count(*) FROM dq_repair_targets")
    n = cur.fetchone()[0]
    if n == 0:
        return {"repaired": 0, "batch_id": batch_id}

    cur.execute(
        "INSERT INTO sys_gov_batch (batch_id, batch_type, rule_version,"
        " input_rows, started_at, status)"
        " VALUES (%s,'DATA_FIX',%s,%s, now()::text,'RUNNING')",
        (batch_id, f"DQ_REPAIR_{check_id}", n),
    )
    cur.execute(
        """INSERT INTO gov_dq_repair_snapshot
           (barcode, field_name, old_value, new_value, check_id, batch_id, snap_at)
           SELECT barcode, %s, old_val, new_val, %s, %s, now()::text
           FROM dq_repair_targets""",
        (rep["field"], check_id, batch_id),
    )
    assignment = f"{rep['field']} = t.new_val"
    params = ()
    if rep["field"] == "category_id":
        assignment += ", category_path = %s, category_source = 'UNCLASSIFIED', category_confidence = NULL"
        params = (goods_category_path(cur, "C00"),)
    cur.execute(
        f"""UPDATE mdm_goods g SET {assignment},
               version = g.version + 1, updated_at = now()::text
           FROM dq_repair_targets t WHERE g.barcode = t.barcode AND g.version = t.version""",
        params,
    )
    if cur.rowcount != n:
        raise RuntimeError("批量修复的写入数量与锁定目标不一致")
    cur.execute(
        """INSERT INTO mdm_goods_history (barcode, field_name, old_value, new_value,
                                          rule_code, batch_id)
           SELECT barcode, %s, old_val, new_val,
                  'DQ_REPAIR(' || %s || ')', %s
           FROM dq_repair_targets""",
        (rep["field"], check_id, batch_id),
    )
    remark = (
        f"质量检查页修复动作: 检查项={check_id}, 修复={rep['label']}, "
        f"操作人={operator}, 影响={rep['field']}"
    )
    cur.execute(
        """UPDATE sys_gov_batch SET finished_at=now()::text,
               valid_rows=%s, output_rows=%s, excluded_rows=0, status='SUCCESS',
               remark=%s
           WHERE batch_id=%s""",
        (n, n, remark, batch_id),
    )

    post = _count_issue(cur, check)
    _record_run(cur, check_id, operator, post, scanned_rows(cur), 0)
    return {"repaired": n, "post_issue_count": post, "batch_id": batch_id}


def close_quarantine(cur, operator: str, resolution: str | None,
                     ids: list[int] | None = None) -> dict:
    """关闭隔离区记录（结案，不删数据，可追溯）。

    ids 为空时关闭全部 OPEN 的同码不同品记录；传入 ids 时仅关闭指定记录。
    """
    ts = time.strftime("%Y%m%d%H%M%S")
    batch_id = f"DQ-close_quarantine-{ts}"
    # 事务级咨询锁：防双击/并发重复结案
    cur.execute("SELECT pg_advisory_xact_lock(hashtext(%s))",
                (f"dq-close-quarantine",))
    where = "WHERE status='OPEN' AND issue_type='SAME_CODE_DIFF_GOODS'"
    args: list = []
    if ids:
        where += f" AND quarantine_id = ANY(%s)"
        args.append(list(ids))
    cur.execute(f"SELECT count(*) FROM dq_quarantine {where}", args)
    n = cur.fetchone()[0]
    if n == 0:
        return {"closed": 0, "batch_id": batch_id}
    res = resolution or f"质量检查页批量结案（操作人 {operator}）"
    cur.execute(
        f"""UPDATE dq_quarantine SET status='CLOSED', resolution=%s,
               resolved_at=now()::text {where}""",
        [res] + args,
    )
    scope = f"指定 {len(ids)} 条" if ids else "全部 OPEN"
    cur.execute(
        """INSERT INTO sys_gov_batch (batch_id, batch_type, rule_version, input_rows,
               started_at, finished_at, valid_rows, output_rows, excluded_rows, status, remark)
           VALUES (%s,'DATA_FIX','DQ_CLOSE_QUARANTINE',%s, now()::text, now()::text,%s,%s,0,'SUCCESS',
                   %s)""",
        (batch_id, n, n, n, f"隔离区一码多品结案({scope}): {res}"),
    )
    _record_run(cur, QUARANTINE_CHECK_ID, operator, 0, n, 0)
    return {"closed": n, "batch_id": batch_id}
