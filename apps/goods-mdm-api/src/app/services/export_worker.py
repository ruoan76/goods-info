"""后台导出任务执行器（R-EXPORT-04）。

设计：
- 任务元数据存 sys_export_task（PG），跨 gunicorn worker 共享
- 任务文件写共享目录，任意 worker 都可下载
- 执行线程 daemon，独立于请求生命周期；页面关闭不影响任务
- 服务端命名游标流式写盘，内存只保留 itersize 块
- 清理：创建任务时顺带删除保留期外的 DONE 任务（文件+记录）
"""
from __future__ import annotations

import csv
import datetime as dt
import logging
import threading
from pathlib import Path

from ..core.db import conn_app
from ..daos import goods as dg

_log = logging.getLogger(__name__)

EXPORT_DIR = Path("/data/projects/goods-info/data/working/exports")
RETENTION_DAYS = 7
CSV_HEADER = ["条码", "商品名称", "上级分类", "分类"]


def start_export_task(task_id: str, filters: dict, account: str) -> None:
    """启动后台导出线程（daemon，不阻塞请求）。"""
    t = threading.Thread(target=_run, args=(task_id, filters, account), daemon=True)
    t.start()


def _run(task_id: str, filters: dict, account: str) -> None:
    EXPORT_DIR.mkdir(parents=True, exist_ok=True)
    file_name = f"goods_export_{dt.datetime.now():%Y%m%d_%H%M%S}_{task_id[:8]}.csv"
    path = EXPORT_DIR / file_name
    try:
        where_sql, args = dg.export_where(filters)
        where_clause = ("WHERE " + where_sql) if where_sql else ""
        rows = 0
        with conn_app() as c:
            with c.cursor(name=f"task_{task_id[:16]}") as scur:  # 命名游标含 task_id，双 worker 唯一
                scur.itersize = 5000
                scur.execute(dg.EXPORT_SQL + f" {where_clause} ORDER BY g.barcode", args)
                with open(path, "w", encoding="utf-8-sig", newline="") as f:
                    w = csv.writer(f)
                    w.writerow(CSV_HEADER)
                    for r in scur:
                        w.writerow([r[0], r[1], r[2] or "", r[3] or ""])
                        rows += 1
        with conn_app() as c, c.cursor() as cur:
            cur.execute(
                """UPDATE sys_export_task
                   SET status='DONE', total_rows=%s, file_name=%s, file_path=%s,
                       file_size=%s, finished_at=now()
                   WHERE task_id=%s""",
                (rows, file_name, str(path), path.stat().st_size, task_id),
            )
        _log.info("导出任务完成 %s: %s 行 -> %s", task_id, rows, path)
    except Exception as exc:  # noqa: BLE001 - 任务失败要落库而非让线程静默死亡
        _log.exception("导出任务失败 %s", task_id)
        try:
            with conn_app() as c, c.cursor() as cur:
                cur.execute(
                    "UPDATE sys_export_task SET status='FAILED', error=%s, finished_at=now() WHERE task_id=%s",
                    (str(exc)[:500], task_id),
                )
        except Exception:  # noqa: BLE001 - 状态落库失败只能记日志
            pass
        try:
            path.unlink(missing_ok=True)
        except Exception:  # noqa: BLE001
            pass


def cleanup_expired() -> int:
    """删除保留期外的 DONE 任务（文件+记录），返回清理数。"""
    cleaned = 0
    try:
        with conn_app() as c, c.cursor() as cur:
            cur.execute(
                """SELECT task_id, file_path FROM sys_export_task
                   WHERE status='DONE'
                     AND created_at < now() - make_interval(days => %s)""",
                (RETENTION_DAYS,),
            )
            for task_id, file_path in cur.fetchall():
                try:
                    Path(file_path).unlink(missing_ok=True)
                except Exception:  # noqa: BLE001 - 文件删不掉也要清记录
                    pass
                cur.execute("DELETE FROM sys_export_task WHERE task_id=%s", (task_id,))
                cleaned += 1
    except Exception:  # noqa: BLE001 - 清理失败不影响主流程
        _log.warning("导出任务清理失败", exc_info=True)
    return cleaned
