import io

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile

from apps.catalog.models import ImportBatch, SellerOffer
from apps.inventory.models import InventoryBalance
from tests import factories as f
from tests.helpers import run_concurrently

pytestmark = pytest.mark.django_db
HEADER = "sku;gtin;name_fr;name_ar;brand;category;pack_size;min_qty;step_qty;price_tnd;physical_stock;low_stock_threshold\n"


def csv_file(rows, name="catalogue.csv"):
    return SimpleUploadedFile(name, (HEADER + "\n".join(rows) + "\n").encode("utf-8"), content_type="text/csv")


def upload(c, file, import_id):
    return c.post("/api/v1/seller/imports", {"file": file, "import_id": import_id})


GOOD = [
    "HUILE-5L;06194000000123;Huile 5 L;زيت 5 لتر;Safia;huiles;4;1;1;52,500;30;5",
    "00123;;Pâtes 500 g;;Warda;pates-semoule;20;2;2;18.000;100;10",
]
BAD = [
    "HUILE-5L;06194000000123;Huile 5 L;;Safia;huiles;4;1;1;52,500;30;5",
    "DUP;;A;;;huiles;1;1;1;1;1;0",
    "DUP;;B;;;huiles;1;1;1;1;1;0",
    "NEG;;C;;;huiles;1;1;1;1;-5;0",
    "AMB;;D;;;huiles;1;1;1;1.234,5;1;0",
    "CAT;;E;;;inconnue;1;1;1;1;1;0",
]


def test_t13_errors_then_corrected_file_replayed():
    s, owner = f.seller()
    c = f.client_for(owner, s)
    r = upload(c, csv_file(BAD), "imp-1")
    assert r.status_code == 201
    assert r.data["summary"]["creates"] == 1 and not r.data["can_confirm"]
    codes = {(e["sku"], e["code"]) for e in r.data["errors"]}
    assert {("DUP", "DUPLICATE_SKU"), ("NEG", "NEGATIVE"), ("AMB", "AMBIGUOUS_PRICE"), ("CAT", "UNKNOWN_CATEGORY")} <= codes
    bid = r.data["id"]
    errors_csv = c.get(f"/api/v1/seller/imports/{bid}/errors.csv")
    assert errors_csv.status_code == 200 and "DUPLICATE_SKU" in errors_csv.content.decode("utf-8-sig")
    r = c.post(f"/api/v1/seller/imports/{bid}/confirm")
    assert r.status_code == 409 and r.data["code"] == "IMPORT_HAS_ERRORS"
    assert SellerOffer.objects.count() == 0  # no partial effect
    r = upload(c, csv_file(GOOD), "imp-2")
    assert r.data["can_confirm"] and r.data["summary"]["creates"] == 2
    bid2 = r.data["id"]
    r = c.post(f"/api/v1/seller/imports/{bid2}/confirm")
    assert r.status_code == 200 and r.data["status"] == "APPLIED"
    # replay: same import id and second confirmation produce nothing more
    assert upload(c, csv_file(GOOD), "imp-2").status_code == 200
    assert c.post(f"/api/v1/seller/imports/{bid2}/confirm").status_code == 200
    assert SellerOffer.objects.count() == 2
    pates = SellerOffer.objects.get(sku="00123")  # leading zeros preserved
    assert pates.base_price_millimes == 18000 and InventoryBalance.objects.get(offer=pates).physical_qty == 100
    huile = SellerOffer.objects.get(sku="HUILE-5L")
    assert huile.product.gtin == "06194000000123" and huile.base_price_millimes == 52500
    assert huile.product.status == "PENDING"  # new reference awaits validation, no automatic merge
    # update via a new file: stock change logged as movement
    r = upload(c, csv_file(["00123;;Pâtes 500 g;;Warda;pates-semoule;20;2;2;18,500;80;10"]), "imp-3")
    assert r.data["summary"]["updates"] == 1
    assert r.data["rows"][0]["changes"] == {"base_price_millimes": [18000, 18500], "physical_qty": [100, 80]}
    c.post(f"/api/v1/seller/imports/{r.data['id']}/confirm")
    from apps.inventory.models import StockMovement

    assert StockMovement.objects.filter(offer=pates, reason="IMPORT").count() == 2


def test_xlsx_import_and_template():
    from openpyxl import Workbook

    s, owner = f.seller()
    c = f.client_for(owner, s)
    assert c.get("/api/v1/seller/imports/template.csv").status_code == 200
    assert c.get("/api/v1/seller/imports/template.xlsx").status_code == 200
    wb = Workbook()
    ws = wb.active
    ws.append(HEADER.strip().split(";"))
    ws.append(["X-1", "", "Savon", "", "", "hygiene", 6, 1, 1, "3,200", 10, 0])
    ws.append(["X-2", 6194000000123, "Lessive", "", "", "entretien", 4, 1, 1, "9", 10, 0])  # numeric GTIN loses zeros
    buf = io.BytesIO()
    wb.save(buf)
    r = upload(c, SimpleUploadedFile("cat.xlsx", buf.getvalue()), "x-1")
    assert r.status_code == 201
    assert [e["code"] for e in r.data["errors"]] == ["AMBIGUOUS_NUMBER_CELL"]
    assert r.data["summary"]["creates"] == 1


def test_import_rejected_without_permission_and_limits(settings):
    s, owner = f.seller()
    sales = f.user()
    f.member(sales, s, "SALES")
    assert upload(f.client_for(sales, s), csv_file(GOOD), "z").status_code == 403
    settings.STOCKLINK = {**settings.STOCKLINK, "IMPORT_MAX_ROWS": 1}
    r = upload(f.client_for(owner, s), csv_file(GOOD), "z")
    assert r.status_code == 400 and r.data["code"] == "TOO_MANY_ROWS"
    r = upload(f.client_for(owner, s), SimpleUploadedFile("macro.xlsm", b"PK"), "y")
    assert r.status_code == 400 and r.data["code"] == "FILE_TYPE"


def test_import_below_reserved_rejected(scenario):
    s = scenario
    c = f.client_for(s["buyer_user"], s["buyer"])
    c.put(f"/api/v1/cart/lines/{s['offer_a'].id}", {"qty": 10}, format="json")
    from tests.helpers import confirm, quote

    q = quote(c, [{"seller_id": str(s["a"].id), "method": "DELIVERY", "address_id": str(s["address"].id)}]).data
    confirm(c, q, f.key())
    sc = f.client_for(s["a_owner"], s["a"])
    r = upload(sc, csv_file(["HUILE-12;06194000000017;Huile;;;huiles;12;2;2;24;5;0"]), "r1")
    assert [e["code"] for e in r.data["errors"]] == ["BELOW_RESERVED"]


def test_export_neutralizes_formulas():
    s, owner = f.seller()
    p = f.product("=HYPERLINK(\"http://evil\")")
    f.offer(s, p, sku="SAFE-1")
    r = f.client_for(owner, s).get("/api/v1/seller/offers/export.csv")
    text = r.content.decode("utf-8-sig")
    assert "'=HYPERLINK" in text


@pytest.mark.django_db(transaction=True)
def test_t28_concurrent_imports_on_modified_offer():
    s, owner = f.seller()
    o = f.offer(s, sku="RIZ-1", pieces=10, min_qty=1, step=1, price=20000, stock=50)
    c = f.client_for(owner, s)
    b1 = upload(c, csv_file(["RIZ-1;;Riz;;;epicerie-seche;10;1;1;20;70;0"]), "i1").data
    b2 = upload(c, csv_file(["RIZ-1;;Riz;;;epicerie-seche;10;1;1;20;20;0"]), "i2").data
    r1, r2 = run_concurrently(lambda: c.post(f"/api/v1/seller/imports/{b1['id']}/confirm"),
                              lambda: c.post(f"/api/v1/seller/imports/{b2['id']}/confirm"))
    assert sorted([r1.status_code, r2.status_code]) == [200, 409]
    winner = b1 if r1.status_code == 200 else b2
    loser_id = b2["id"] if winner is b1 else b1["id"]
    expected = 70 if winner is b1 else 20
    assert InventoryBalance.objects.get(offer=o).physical_qty == expected
    assert ImportBatch.objects.get(pk=loser_id).status == "CONFLICT"
