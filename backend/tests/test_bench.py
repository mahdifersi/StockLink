"""Catalogue search benchmark on 10,000 synthetic offers (spec §15: p95 < 500 ms).

Opt-in: STOCKLINK_BENCH=1 python -m pytest tests/test_bench.py -s
Runs on the isolated test database. Protocol and observed figures: docs/TESTING.md.
"""

import os
import random
import statistics
import time

import pytest
from django.db import connection

from apps.catalog.models import Brand, Category, Product, SellerOffer
from apps.inventory.models import InventoryBalance

from . import factories as f

pytestmark = [
    pytest.mark.django_db,
    pytest.mark.skipif(os.environ.get("STOCKLINK_BENCH") != "1", reason="benchmark: set STOCKLINK_BENCH=1"),
]

N_SELLERS = 20
N_PRODUCTS = 2500
OFFERS_PER_PRODUCT = 4  # 10,000 offers
WORDS = ["Huile", "Eau", "Sucre", "Café", "Thé", "Pâtes", "Semoule", "Riz", "Lait", "Savon", "Lessive", "Tomate",
         "Thon", "Harissa", "Biscuits", "Farine", "Jus", "Javel", "Shampooing", "Couscous"]
VARIANTS = ["250 g", "500 g", "1 kg", "1 L", "1,5 L", "2 L", "5 kg", "400 g"]


def build_dataset():
    rnd = random.Random(42)
    f.ensure_reference()
    cats = list(Category.objects.filter(parent__isnull=False)) or list(Category.objects.all())
    brands = Brand.objects.bulk_create([Brand(name=f"Marque {i:03d}") for i in range(120)])
    sellers = []
    for i in range(N_SELLERS):
        s, _ = f.seller(name=f"Grossiste bench {i:02d}", pickup=i % 3 == 0)
        f.zone(s, governorate=["TUNIS", "SFAX", "SOUSSE", "ARIANA"][i % 4], fee=5000)
        sellers.append(s)
    products = Product.objects.bulk_create([
        Product(category=rnd.choice(cats), brand=rnd.choice(brands), status=Product.Status.APPROVED,
                name_fr=f"{rnd.choice(WORDS)} {rnd.choice(WORDS).lower()} {rnd.choice(VARIANTS)} réf {i}",
                variant=rnd.choice(VARIANTS), gtin=f"619{i:010d}")
        for i in range(N_PRODUCTS)
    ], batch_size=1000)
    offers = []
    for i, p in enumerate(products):
        for s in rnd.sample(sellers, OFFERS_PER_PRODUCT):
            offers.append(SellerOffer(seller=s, product=p, sku=f"B{i:05d}-{s.business_id}", pieces_per_unit=rnd.choice([6, 12, 24]),
                                      min_qty=rnd.choice([1, 2]), step_qty=1, base_price_millimes=rnd.randint(2000, 200000),
                                      is_published=True))
    offers = SellerOffer.objects.bulk_create(offers, batch_size=2000)
    # Synthetic balances written directly (no StockMovement): this dataset only measures reads.
    InventoryBalance.objects.bulk_create([InventoryBalance(offer=o, physical_qty=rnd.randint(0, 300)) for o in offers],
                                         batch_size=2000)
    with connection.cursor() as c:
        c.execute("ANALYZE")
    return products


QUERIES = [
    {},
    {"q": "huile"},
    {"q": "café 250"},
    {"q": "Marque 017"},
    {"q": "6190000001234"},
    {"q": "B01234"},
    {"category": "huiles,eaux"},
    {"available": "1", "sort": "price_asc"},
    {"governorate": "SFAX", "include_pickup": "1"},
    {"q": "savon", "governorate": "TUNIS", "available": "1", "sort": "price_desc"},
    {"price_min": "10000", "price_max": "50000", "page": "3"},
    {"pieces_per_unit": "12", "sort": "newest", "page": "10"},
]


def test_catalog_search_p95_on_10k_offers():
    build_dataset()
    assert SellerOffer.objects.count() == N_PRODUCTS * OFFERS_PER_PRODUCT
    b, u, _ = f.buyer()
    c = f.client_for(u, b)
    for params in QUERIES:  # warm-up
        assert c.get("/api/v1/offers", params).status_code == 200
    timings = {}
    for _ in range(15):
        for i, params in enumerate(QUERIES):
            t0 = time.perf_counter()
            r = c.get("/api/v1/offers", params)
            timings.setdefault(i, []).append((time.perf_counter() - t0) * 1000)
            assert r.status_code == 200
    all_ms = sorted(ms for v in timings.values() for ms in v)
    p50 = statistics.median(all_ms)
    p95 = all_ms[int(len(all_ms) * 0.95) - 1]
    print(f"\n10 000 offres, {len(all_ms)} requêtes : p50={p50:.0f} ms p95={p95:.0f} ms max={all_ms[-1]:.0f} ms")
    for i, params in enumerate(QUERIES):
        v = sorted(timings[i])
        print(f"  {params!s:<75} médiane={statistics.median(v):6.0f} ms  max={v[-1]:6.0f} ms")
    assert p95 < 500
