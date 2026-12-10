"""定时刷新当前规则的商品质量检查台账。"""
import json

from ..core.db import conn_app
from ..daos.dq import RULE_VERSION, refresh_checks


def main() -> None:
    with conn_app() as conn, conn.cursor() as cur:
        cur.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ")
        cur.execute("SET LOCAL statement_timeout = '5min'")
        counts = refresh_checks(cur, "system:quality-snapshot")
    print(json.dumps({"rule_version": RULE_VERSION, "checks": counts}, ensure_ascii=False))


if __name__ == "__main__":
    main()
