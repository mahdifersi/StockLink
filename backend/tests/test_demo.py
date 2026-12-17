"""seed_demo: complete, consistent and re-runnable; isolated from test fixtures (factories)."""

from collections import Counter

import pytest
from django.core.management import call_command

from apps.catalog.services import visible_offers
from apps.common.demo import DemoSeeder
from apps.inventory.services import reconcile
from apps.orders.models import Order
from apps.organizations.models import Organization

pytestmark = pytest.mark.django_db


def test_seed_demo_contents_and_rerun(capsys):
    call_command("seed_demo")
    out = capsys.readouterr().out
    assert "admin@example.test" in out  # generated secrets shown once at init
    assert Organization.objects.filter(kind="WHOLESALER", business_id__startswith="DEMO-").count() == 3
    assert Organization.objects.filter(kind="RETAILER", business_id__startswith="DEMO-").count() == 5
    statuses = Counter(Order.objects.values_list("status", flat=True))
    assert {"SUBMITTED", "ACCEPTED", "PREPARING", "SHIPPED", "DELIVERED", "READY_FOR_PICKUP", "COMPLETED",
            "REJECTED", "CANCELLED"} <= set(statuses)
    # Seller C has an expired subscription: its offers stay out of searches.
    c = Organization.objects.get(business_id="DEMO-W-C")
    assert not visible_offers().filter(seller=c).exists()
    assert visible_offers().count() >= 50
    comparable = Counter(visible_offers().values_list("product_id", flat=True))
    assert sum(1 for n in comparable.values() if n >= 2) >= 10
    for seller in Organization.objects.filter(kind="WHOLESALER"):
        assert reconcile(seller) == []
    from apps.pricing.models import PromoCode

    assert PromoCode.objects.filter(seller__business_id="DEMO-W-A", code="BIENVENUE10", is_active=True).exists()
    # Contractual buyer order: 10 cartons at the tier price + 8,000 delivery = 233,000 TND
    o = Order.objects.get(status="SUBMITTED")
    assert (o.subtotal_millimes, o.fee_millimes, o.total_millimes) == (225000, 8000, 233000)

    before = (Order.objects.count(), Organization.objects.count())
    call_command("seed_demo")
    assert "Aucun nouveau compte" in capsys.readouterr().out
    assert (Order.objects.count(), Organization.objects.count()) == before


def test_seed_refused_in_production(settings):
    settings.ENVIRONMENT = "production"
    from django.core.management.base import CommandError

    with pytest.raises(CommandError):
        call_command("seed_demo")
    assert not Organization.objects.exists()


def test_reset_passwords_regenerates_only_demo_accounts():
    DemoSeeder().run()
    report = DemoSeeder(reset_passwords=True).run()
    assert report.created_users and all(e.endswith("@example.test") for e, _, _ in report.created_users)


def test_demo_import_files(tmp_path):
    """docs/demo files: valid CSV and XLSX preview without errors, the errors file reports each case."""
    from django.core.files.uploadedfile import SimpleUploadedFile

    from apps.catalog import imports
    from apps.organizations.models import Membership

    call_command("seed_demo")
    call_command("demo_files", out=str(tmp_path))
    seller = Organization.objects.get(business_id="DEMO-W-A")
    actor = Membership.objects.filter(organization=seller, role="OWNER").first().user

    def preview(name):
        data = (tmp_path / name).read_bytes()
        batch, _ = imports.create_preview(
            seller=seller, actor=actor, uploaded=SimpleUploadedFile(name, data), client_import_id=name
        )
        return batch

    for name in ("catalogue-valide.csv", "catalogue-valide.xlsx"):
        b = preview(name)
        assert b.errors == [], (name, b.errors)
        assert b.summary["creates"] >= 2
    assert preview("catalogue-valide.csv").summary["updates"] >= 1
    bad = preview("catalogue-avec-erreurs.csv")
    assert bad.summary["error_lines"] >= 8, bad.errors
    batch = preview("catalogue-valide.csv")
    imports.confirm(seller=seller, actor=actor, batch_id=batch.id)
    assert reconcile(seller) == []


def test_seed_demo_accounts_file(tmp_path):
    import json

    target = tmp_path / "accounts.json"
    call_command("seed_demo", accounts_file=str(target))
    accounts = json.loads(target.read_text(encoding="utf-8"))
    assert "grossiste-a@example.test" in accounts and len(accounts["grossiste-a@example.test"]) >= 12
