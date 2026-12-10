"""数据质量检查域端点（用户可自助执行的治理规则检查）。

角色边界:
- 检查执行 / 明细 / 导出 / 台账: 所有登录角色
- 作废 / 修复 / 隔离区结案: 仅 Steward（数据管理员）
"""
from __future__ import annotations

import csv
import io
import time
import uuid

from fastapi import APIRouter, Depends, HTTPException, Query
from psycopg2 import Error as DatabaseError

from ..core.streaming import ClosingStreamingResponse

from ..core import auth as A
from ..core.audit import audit
from ..core.db import conn_app
from ..core.errors import BizError, ok
from ..daos import dq as dd
from ..schemas.dq import DqCloseReq, DqVoidReq

router = APIRouter(prefix="/dq", tags=["质量检查"])


def _check_or_404(check_id: str) -> dict:
    check = dd.get_check(check_id)
    if not check:
        raise HTTPException(status_code=404, detail="检查项不存在")
    return check


@router.get("/summary", summary="质量总览（健康分 + 关键指标）")
def dq_summary(_: dict = Depends(A.require_role(*A.ALL_ROLES))):
    with conn_app() as c, c.cursor() as cur:
        return ok(dd.summary(cur))


@router.get("/checks", summary="检查项列表（含最近执行结果）")
def list_checks(_: dict = Depends(A.require_role(*A.ALL_ROLES))):
    with conn_app() as c, c.cursor() as cur:
        return ok({"checks": dd.list_checks(cur)})


@router.post("/checks/{check_id}/run", summary="执行一项检查")
def run_check(check_id: str, user: dict = Depends(A.require_role(*A.ALL_ROLES))):
    _check_or_404(check_id)
    try:
        with conn_app() as c, c.cursor() as cur:
            cur.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ")
            result = dd.run_check(cur, check_id, user["account"])
            audit(cur, entity_type="DQ_CHECK", entity_key=check_id, action="RUN",
                  operator=user["account"], after=result)
    except DatabaseError:
        with conn_app() as c, c.cursor() as cur:
            dd.record_failed_check(cur, check_id, user["account"])
        raise
    return ok(result)


@router.get("/checks/{check_id}/items", summary="问题明细下钻（分页）")
def list_items(
    check_id: str,
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=200),
    _: dict = Depends(A.require_role(*A.ALL_ROLES)),
):
    _check_or_404(check_id)
    with conn_app() as c, c.cursor() as cur:
        return ok(dd.list_items(cur, check_id, page, page_size))


@router.get("/checks/{check_id}/export", summary="问题清单导出 CSV（流式，无行数上限）")
def export_items(check_id: str, user: dict = Depends(A.require_role(*A.ALL_ROLES))):
    _check_or_404(check_id)
    header, sql, args = dd.export_sql(check_id)

    def gen():
        with conn_app() as c:
            cur_name = f"dq_export_{uuid.uuid4().hex[:12]}"
            with c.cursor(name=cur_name) as scur:
                scur.itersize = 5000
                scur.execute(sql, args)
                buf = io.StringIO()
                w = csv.writer(buf)
                w.writerow(header)
                yield "\ufeff" + buf.getvalue()
                for r in scur:
                    buf.seek(0)
                    buf.truncate(0)
                    w.writerow(["" if v is None else str(v) for v in r])
                    yield buf.getvalue()

    stamp = time.strftime("%Y%m%d_%H%M%S")
    filename = f"dq_{check_id}_{stamp}.csv"
    with conn_app() as c, c.cursor() as cur:
        audit(cur, entity_type="DQ_CHECK", entity_key=check_id, action="EXPORT",
              operator=user["account"], after={"check_id": check_id, "exported": "stream"})
    return ClosingStreamingResponse(
        gen(), media_type="text/csv; charset=utf-8",
        headers={
            "Content-Disposition": f'attachment; filename="{filename}"',
            "Access-Control-Expose-Headers": "Content-Disposition",
        },
    )


@router.get("/runs", summary="检查执行台账")
def list_runs(limit: int = Query(30, ge=1, le=100),
              _: dict = Depends(A.require_role(*A.ALL_ROLES))):
    with conn_app() as c, c.cursor() as cur:
        return ok({"runs": dd.list_runs(cur, limit)})


@router.post("/checks/{check_id}/void", summary="按检查口径整批作废（Steward）")
def void_by_check(check_id: str, body: DqVoidReq,
                  user: dict = Depends(A.require_role(A.STEWARD))):
    check = _check_or_404(check_id)
    if not check["voidable"]:
        raise BizError(3101, f"检查项「{check['name']}」不支持作废动作")
    with conn_app() as c, c.cursor() as cur:
        result = dd.void_by_check(cur, check_id, user["account"])
        audit(cur, entity_type="DQ_CHECK", entity_key=check_id, action="VOID",
              operator=user["account"], after={**result, "reason": body.reason})
    return ok(result)


@router.post("/checks/{check_id}/repair", summary="按修复定义整批修复（Steward）")
def repair_by_check(check_id: str, body: DqVoidReq,
                    user: dict = Depends(A.require_role(A.STEWARD))):
    check = _check_or_404(check_id)
    if not check["repairable"]:
        raise BizError(3102, f"检查项「{check['name']}」不支持自动修复")
    with conn_app() as c, c.cursor() as cur:
        result = dd.repair_by_check(cur, check_id, user["account"])
        audit(cur, entity_type="DQ_CHECK", entity_key=check_id, action="REPAIR",
              operator=user["account"], after={**result, "reason": body.reason})
    return ok(result)


@router.post("/checks/{check_id}/close", summary="隔离区记录批量结案（Steward）")
def close_quarantine(check_id: str, body: DqCloseReq,
                     user: dict = Depends(A.require_role(A.STEWARD))):
    _check_or_404(check_id)
    if check_id != dd.QUARANTINE_CHECK_ID:
        raise BizError(3103, "仅隔离区检查项支持结案动作")
    with conn_app() as c, c.cursor() as cur:
        result = dd.close_quarantine(cur, user["account"], body.resolution, body.ids)
        audit(cur, entity_type="DQ_CHECK", entity_key=check_id, action="CLOSE",
              operator=user["account"], after={**result, "resolution": body.resolution})
    return ok(result)
