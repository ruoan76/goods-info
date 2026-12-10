import csv
import io
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from app.core import db
from app.main import app
from app.services import export_worker as worker
from test_contracts import hdr

pytestmark = pytest.mark.usefixtures("contract_users")


def test_export_survives_interruption_and_download_is_owner_scoped(tmp_path, monkeypatch):
    monkeypatch.setattr(worker, "EXPORT_DIR", tmp_path)
    with TestClient(app) as owner, TestClient(app) as other:
        created = owner.post("/api/v1/goods/export/task", headers=hdr("Viewer"),
                             json={"q": "已定价商品"})
        task_id = created.json()["data"]["task_id"]
        assert created.json()["data"]["status"] == "QUEUED"
        assert worker.claim_one()[0] == task_id
        partial = tmp_path / f".goods_export_{task_id}.csv.tmp"
        partial.write_text("incomplete")
        worker.recover_interrupted()
        assert not partial.exists()
        claimed = worker.claim_one()
        assert claimed == (task_id, {"q": "已定价商品"})
        worker.run_export(*claimed)
        task_path = f"/api/v1/goods/export/task/{task_id}/download"

        assert other.get("/api/v1/goods/export/tasks", headers=hdr("Operator")).json()["data"] == []
        assert other.get(task_path, headers=hdr("Operator")).status_code == 404
        assert owner.get(task_path).status_code == 401
        admission = owner.get(task_path, params={"prepare": "true"}, headers=hdr("Viewer"))
        assert admission.status_code == 200
        assert "HttpOnly" in admission.headers["set-cookie"]
        assert f"Path={task_path}" in admission.headers["set-cookie"]
        download = owner.get(task_path, headers={"Range": "bytes=0-2"})
        assert download.status_code == 206
        assert download.content == b"\xef\xbb\xbf"
        full = owner.get(task_path)
        rows = list(csv.reader(io.StringIO(full.content.decode("utf-8-sig"))))
        assert rows == [worker.CSV_HEADER, ["6900000000001", "已定价商品", "食品", "饮料"]]
        with db.conn_app() as conn, conn.cursor() as cur:
            cur.execute("SELECT status, attempts, total_rows FROM sys_export_task WHERE task_id=%s", (task_id,))
            assert cur.fetchone() == ("DONE", 2, 1)
        other.cookies.set("goods_export_download", owner.cookies.get("goods_export_download"))
        unrelated = f"/api/v1/goods/export/task/EXP-{uuid4().hex[:16]}/download"
        assert other.get(unrelated).status_code == 401
        assert other.get("/api/v1/goods", headers={
            "Authorization": "Bearer " + owner.cookies.get("goods_export_download")
        }).status_code == 401


def test_recovery_caps_interrupted_attempts(tmp_path, monkeypatch):
    monkeypatch.setattr(worker, "EXPORT_DIR", tmp_path)
    task_id = f"EXP-{uuid4().hex[:16]}"
    with db.conn_app() as conn, conn.cursor() as cur:
        cur.execute(
            """INSERT INTO sys_export_task(task_id,account,status,attempts)
               VALUES (%s,'ct_viewer','RUNNING',%s)""",
            (task_id, worker.MAX_ATTEMPTS),
        )
    worker.recover_interrupted()
    with db.conn_app() as conn, conn.cursor() as cur:
        cur.execute("SELECT status, finished_at FROM sys_export_task WHERE task_id=%s", (task_id,))
        status, finished_at = cur.fetchone()
        assert status == "FAILED"
        assert finished_at is not None


def test_worker_retries_transient_failures_with_backoff():
    task_id = f"EXP-{uuid4().hex[:16]}"
    with db.conn_app() as conn, conn.cursor() as cur:
        cur.execute(
            """INSERT INTO sys_export_task(task_id,account,status,attempts)
               VALUES (%s,'ct_viewer','RUNNING',1)""",
            (task_id,),
        )
    worker._fail(task_id)
    with db.conn_app() as conn, conn.cursor() as cur:
        cur.execute(
            "SELECT status,attempts,available_at > now(),finished_at FROM sys_export_task WHERE task_id=%s",
            (task_id,),
        )
        assert cur.fetchone() == ("QUEUED", 1, True, None)
