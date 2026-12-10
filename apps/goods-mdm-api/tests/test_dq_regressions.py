from datetime import date, timedelta

import pytest
from psycopg2 import errors

from app.daos import dq, goods
from app.services import ironrules

pytestmark = pytest.mark.usefixtures("test_db")


def test_void_updates_ban_history_and_count_together(cur):
    cur.execute("INSERT INTO mdm_goods(barcode,goods_name,status,version) VALUES ('00000000','测试','ACTIVE',3)")
    result = dq.void_by_check(cur, "barcode_zero", "test")
    assert result["voided"] == 1
    cur.execute("SELECT status,version FROM mdm_goods WHERE barcode='00000000'")
    assert cur.fetchone() == ("VOIDED", 4)
    cur.execute("SELECT banned_until FROM mdm_barcode_alias WHERE alias_barcode='00000000' AND alias_type='VOIDED_BAN'")
    assert cur.fetchone()[0] == date.today() + timedelta(days=ironrules.BAN_DAYS)
    cur.execute("SELECT status,version FROM gov_dq_void_snapshot WHERE batch_id=%s", (result["batch_id"],))
    assert cur.fetchone() == ("ACTIVE", 3)
    cur.execute("SELECT input_rows,output_rows,status FROM sys_gov_batch WHERE batch_id=%s", (result["batch_id"],))
    assert cur.fetchone() == (1, 1, "SUCCESS")


def test_void_rolls_back_if_ban_insert_fails(cur, monkeypatch):
    cur.execute("INSERT INTO mdm_goods(barcode,goods_name,status,version) VALUES ('00000000','测试','ACTIVE',3)")
    def fail_registration(cursor, *_):
        cursor.execute("SELECT 1 / 0")

    monkeypatch.setattr(dq, "register_voided_bans", fail_registration)
    cur.execute("SAVEPOINT void_action")
    with pytest.raises(errors.DivisionByZero):
        dq.void_by_check(cur, "barcode_zero", "test")
    cur.execute("ROLLBACK TO void_action")
    cur.execute("SELECT status,version FROM mdm_goods WHERE barcode='00000000'")
    assert cur.fetchone() == ("ACTIVE", 3)
    cur.execute("SELECT count(*) FROM gov_dq_void_snapshot WHERE barcode='00000000'")
    assert cur.fetchone() == (0,)


def test_refresh_uses_versioned_results_and_agrees_with_price_filter(cur):
    cur.execute(
        """INSERT INTO dq_check_run(run_id,check_id,issue_count,scanned_rows,operator)
           VALUES ('legacy-price','price_missing',999999,1000000,'test')"""
    )
    assert dq.summary(cur)["health_score"] is None
    counts = dq.refresh_checks(cur, "test")
    for check in dq.CHECKS:
        assert dq._count_issue(cur, check) == counts[check["id"]]
    assert counts["price_missing"] == goods.list_goods(cur, {"price_state": "unpriced", "status": "ACTIVE"})["total"]
    current = dq.summary(cur)
    assert current["rule_version"] == dq.RULE_VERSION
    assert current["unknown_checks"] == []
    assert current["health_score"] is not None
    assert next(item for item in current["checks"] if item["id"] == "price_missing")["issue_count"] == counts["price_missing"]


def test_category_repair_keeps_denormalized_fields_in_sync(cur):
    cur.execute(
        """INSERT INTO mdm_goods(barcode,goods_name,category_id,category_path,category_source,category_confidence)
           VALUES ('6909876543210','分类测试','ORPHAN','/ORPHAN/','MANUAL',0.8)"""
    )
    assert dq.repair_by_check(cur, "category_not_in_dict", "test")["repaired"] >= 1
    cur.execute(
        """SELECT category_id,category_path,category_source,category_confidence
           FROM mdm_goods WHERE barcode='6909876543210'"""
    )
    assert cur.fetchone() == ("C00", "/C00/", "UNCLASSIFIED", None)
