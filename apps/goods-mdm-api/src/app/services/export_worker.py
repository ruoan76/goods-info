"""Export queued jobs in a dedicated systemd process."""
from __future__ import annotations

import csv
import fcntl
import logging
import os
import re
import shutil
import time
from pathlib import Path

from ..core.db import conn_app, conn_ro
from ..daos import goods as dg

_log = logging.getLogger(__name__)
EXPORT_DIR = Path("/data/projects/goods-info/data/working/exports")
RETENTION_DAYS = 7
MAX_ATTEMPTS = 3
MIN_FREE_BYTES = 5 * 1024**3
CSV_HEADER = ["条码", "商品名称", "上级分类", "分类"]


def export_path(path: str | Path) -> Path:
    file = Path(path)
    if file.parent != EXPORT_DIR or file.is_symlink() or file.resolve().parent != EXPORT_DIR.resolve():
        raise ValueError("导出文件路径无效")
    return file


def claim_one() -> tuple[str, dict] | None:
    with conn_app() as conn, conn.cursor() as cur:
        cur.execute(
            """WITH next_task AS (
                 SELECT task_id FROM sys_export_task WHERE status='QUEUED' AND available_at <= now()
                 ORDER BY created_at, task_id LIMIT 1 FOR UPDATE SKIP LOCKED
               )
               UPDATE sys_export_task t
                  SET status='RUNNING', started_at=now(), attempts=t.attempts+1, error=NULL, available_at=now()
                FROM next_task n WHERE t.task_id=n.task_id
                RETURNING t.task_id, t.filters"""
        )
        return cur.fetchone()


def run_export(task_id: str, filters: dict) -> None:
    if not re.fullmatch(r"EXP-[0-9a-f]{16}", task_id):
        _fail(task_id)
        return
    file_name = f"goods_export_{task_id}.csv"
    final_path = EXPORT_DIR / file_name
    temp_path = EXPORT_DIR / f".{file_name}.tmp"
    rows = 0
    try:
        export_path(final_path)
        export_path(temp_path).unlink(missing_ok=True)
        where_sql, args = dg.export_where(filters)
        where_clause = f"WHERE {where_sql}" if where_sql else ""
        with conn_ro() as conn, conn.cursor() as control:
            control.execute("SET LOCAL statement_timeout = '120s'")
            with conn.cursor(name="goods_export_task") as cur:
                cur.itersize = 5000
                cur.execute(dg.EXPORT_SQL + f" {where_clause} ORDER BY g.barcode", args)
                with temp_path.open("x", encoding="utf-8-sig", newline="") as output:
                    writer = csv.writer(output)
                    writer.writerow(CSV_HEADER)
                    for row in cur:
                        if rows % cur.itersize == 0 and shutil.disk_usage(EXPORT_DIR).free < MIN_FREE_BYTES:
                            raise OSError("导出目录可用空间不足")
                        writer.writerow(row)
                        rows += 1
                    output.flush()
                    os.fsync(output.fileno())
        os.replace(temp_path, final_path)
        directory_fd = os.open(EXPORT_DIR, os.O_RDONLY | os.O_DIRECTORY)
        try:
            os.fsync(directory_fd)
        finally:
            os.close(directory_fd)
    except Exception:
        _log.exception("export task failed: %s", task_id)
        _remove_files(temp_path, final_path)
        _fail(task_id)
        return

    # A failed DB commit leaves the file available for recovery. The next run
    # replaces the same file atomically and records completion.
    with conn_app() as conn, conn.cursor() as cur:
        cur.execute(
            """UPDATE sys_export_task
               SET status='DONE', total_rows=%s, file_name=%s, file_path=%s,
                   file_size=%s, finished_at=now()
               WHERE task_id=%s AND status='RUNNING'""",
            (rows, file_name, str(final_path), final_path.stat().st_size, task_id),
        )


def _remove_files(*paths: Path) -> None:
    for path in paths:
        try:
            export_path(path).unlink(missing_ok=True)
        except (OSError, ValueError):
            _log.warning("could not safely remove export artifact %s", path.name)


def _fail(task_id: str) -> None:
    with conn_app() as conn, conn.cursor() as cur:
        cur.execute(
            """UPDATE sys_export_task SET
                   status=CASE WHEN attempts < %s THEN 'QUEUED' ELSE 'FAILED' END,
                   error=CASE WHEN attempts < %s THEN '导出遇到临时错误，稍后重试' ELSE '导出多次失败，请重新创建任务' END,
                   available_at=now() + make_interval(secs => LEAST(300, 15 * attempts)),
                   finished_at=CASE WHEN attempts < %s THEN NULL ELSE now() END
               WHERE task_id=%s AND status='RUNNING'""",
            (MAX_ATTEMPTS, MAX_ATTEMPTS, MAX_ATTEMPTS, task_id),
        )


def cleanup_expired() -> None:
    with conn_app() as conn, conn.cursor() as cur:
        cur.execute(
            """SELECT task_id, file_path FROM sys_export_task
               WHERE status IN ('DONE','FAILED')
                 AND coalesce(finished_at, created_at) < now() - make_interval(days => %s)
               ORDER BY created_at LIMIT 100""",
            (RETENTION_DAYS,),
        )
        for task_id, path in cur.fetchall():
            try:
                if path:
                    export_path(path).unlink(missing_ok=True)
            except (OSError, ValueError):
                _log.warning("could not safely remove export file for %s", task_id)
                continue
            cur.execute("DELETE FROM sys_export_task WHERE task_id=%s", (task_id,))


def recover_interrupted() -> None:
    with conn_app() as conn, conn.cursor() as cur:
        cur.execute(
            """UPDATE sys_export_task SET
                   status=CASE WHEN attempts < %s THEN 'QUEUED' ELSE 'FAILED' END,
                   error=CASE WHEN attempts < %s THEN NULL ELSE '导出多次中断，请重新创建任务' END,
                   finished_at=CASE WHEN attempts < %s THEN NULL ELSE now() END,
                   started_at=NULL
               WHERE status='RUNNING' RETURNING task_id""",
            (MAX_ATTEMPTS, MAX_ATTEMPTS, MAX_ATTEMPTS),
        )
        for (task_id,) in cur.fetchall():
            if re.fullmatch(r"EXP-[0-9a-f]{16}", task_id):
                _remove_files(EXPORT_DIR / f".goods_export_{task_id}.csv.tmp",
                              EXPORT_DIR / f"goods_export_{task_id}.csv")


def main() -> None:
    logging.basicConfig(level=logging.INFO)
    EXPORT_DIR.mkdir(parents=True, exist_ok=True, mode=0o700)
    with (EXPORT_DIR / ".worker.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        recover_interrupted()
        next_cleanup = 0.0
        while True:
            if time.monotonic() >= next_cleanup:
                cleanup_expired()
                next_cleanup = time.monotonic() + 300
            task = claim_one()
            if task:
                run_export(*task)
            else:
                time.sleep(2)


if __name__ == "__main__":
    main()
