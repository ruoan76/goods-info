"""合成库上的筛选和别名准入。"""
import pytest

from app.core.errors import BizError
from app.daos.goods import list_goods
from app.services.aliases import register_public_alias

pytestmark = pytest.mark.usefixtures("test_db")


def test_pending_filter_excludes_priced_goods(cur):
    for barcode, expected in (("6900000000001", 0), ("6900000000002", 1), ("6900000000003", 1)):
        data = list_goods(cur, {"price_state": "PENDING", "q": barcode})
        assert data["total"] == expected


def test_existing_main_barcode_cannot_become_alias(cur):
    with pytest.raises(BizError, match="已有商品主码不能登记为别名"):
        register_public_alias(cur, "6900000000001", "6900000000002", "BIG_PACK")



def test_sale_pending_excludes_product_missing_only_purchase_price(cur):
    cur.execute("UPDATE mdm_goods SET inprice=NULL WHERE barcode='6900000000001'")
    for barcode, expected in (("6900000000001", 0), ("6900000000002", 1), ("6900000000003", 1)):
        data = list_goods(cur, {"price_state": "sale_unpriced", "status": "ACTIVE", "q": barcode})
        assert data["total"] == expected
