"""Pure unit tests: millimes, quantity rules, tiers, delivery totals, need comparison (T04, T23 calculations)."""

import pytest

from apps.common.geo import PhoneFormatError, normalize_tn_phone
from apps.common.money import AmountFormatError, divide_round_half_up, format_tnd, tnd_to_millimes
from apps.pricing.engine import (
    DeliveryTerms,
    OfferTerms,
    Tier,
    applicable_unit_price,
    group_totals,
    line_total,
    next_valid_quantity,
    previous_valid_quantity,
    propose_for_need,
    quantity_error,
    validate_tiers,
)

A = OfferTerms(min_qty=2, step_qty=2, pieces_per_unit=12, base_price_millimes=24000, tiers=(Tier(10, 22500),))
A_DELIVERY = DeliveryTerms("DELIVERY", min_order_millimes=100000, fee_millimes=8000, free_threshold_millimes=250000, lead_time_days=1)
C = OfferTerms(min_qty=1, step_qty=1, pieces_per_unit=6, base_price_millimes=13000)


@pytest.mark.parametrize(
    "raw,expected",
    [("24", 24000), ("24,5", 24500), ("24.500", 24500), ("0,001", 1), ("1 234,500", 1234500), (7, 7000)],
)
def test_tnd_to_millimes_exact(raw, expected):
    assert tnd_to_millimes(raw) == expected


@pytest.mark.parametrize("raw,code", [("1,234.5", "ambiguous"), ("1.2.3", "ambiguous"), ("2,0005", "too_many_decimals"),
                                      ("abc", "invalid"), ("", "empty"), ("NaN", "invalid")])
def test_tnd_to_millimes_rejects(raw, code):
    with pytest.raises(AmountFormatError) as exc:
        tnd_to_millimes(raw)
    assert str(exc.value) == code


def test_round_half_up_per_piece_display():
    assert divide_round_half_up(24000, 12) == 2000
    assert divide_round_half_up(22500, 12) == 1875
    assert divide_round_half_up(1000, 3) == 333
    assert divide_round_half_up(5, 2) == 3  # 2.5 → 3 (half up)
    assert divide_round_half_up(13000, 6) == 2167  # 2166.67


def test_format_tnd_french():
    assert format_tnd(278000) == "278,000 TND"
    assert format_tnd(1234500) == "1 234,500 TND"
    assert format_tnd(5) == "0,005 TND"


@pytest.mark.parametrize("q,err", [(2, None), (4, None), (10, None), (12, None), (9, "QTY_STEP"), (1, "QTY_BELOW_MIN"), (0, "QTY_BELOW_MIN")])
def test_quantity_rules(q, err):
    assert quantity_error(q, 2, 2) == err


def test_next_and_previous_valid():
    assert next_valid_quantity(9, 2, 2) == 10
    assert next_valid_quantity(1, 2, 2) == 2
    assert previous_valid_quantity(9, 2, 2) == 8
    assert previous_valid_quantity(1, 2, 2) is None
    assert previous_valid_quantity(6, 2, 2) == 6


def test_quantity_not_integer():
    assert quantity_error(True, 1, 1) == "QTY_NOT_INTEGER"
    assert quantity_error(2.0, 1, 1) == "QTY_NOT_INTEGER"


def test_t04_reference_quantities():
    # 4 cartons: 96,000 TND → below the 100,000 minimum
    t4 = group_totals(line_total(A, 4), A_DELIVERY)
    assert t4.subtotal_millimes == 96000 and not t4.meets_minimum and t4.missing_millimes == 4000
    # 9 cartons: invalid step
    assert quantity_error(9, 2, 2) == "QTY_STEP"
    # 10 cartons: tier 22,500 on the whole line + 8,000 delivery = 233,000 for 120 bottles
    t10 = group_totals(line_total(A, 10), A_DELIVERY)
    assert applicable_unit_price(A, 10) == (22500, 10)
    assert (t10.subtotal_millimes, t10.fee_millimes, t10.total_millimes) == (225000, 8000, 233000)
    assert 10 * A.pieces_per_unit == 120
    # 12 cartons: 270,000, free delivery
    t12 = group_totals(line_total(A, 12), A_DELIVERY)
    assert (t12.subtotal_millimes, t12.fee_millimes, t12.total_millimes) == (270000, 0, 270000)


def test_pickup_costs_zero_but_keeps_minimum():
    pickup = DeliveryTerms("PICKUP", 30000, 0, None, 0)
    t = group_totals(45000, pickup)
    assert t.fee_millimes == 0 and t.total_millimes == 45000 and t.meets_minimum
    assert not group_totals(29000, pickup).meets_minimum


def test_t23_need_comparison():
    pa = propose_for_need(A, 50)
    assert (pa.lots, pa.pieces_delivered, pa.surplus_pieces, pa.goods_millimes) == (6, 72, 22, 144000)
    pc = propose_for_need(C, 50)
    assert (pc.lots, pc.pieces_delivered, pc.surplus_pieces, pc.goods_millimes) == (9, 54, 4, 117000)
    # A is cheaper per piece, C requires less spend for this need.
    assert pa.per_piece_millimes < pc.per_piece_millimes
    assert pc.goods_millimes < pa.goods_millimes


def test_need_below_minimum_uses_minimum():
    p = propose_for_need(A, 5)
    assert p.lots == 2 and p.surplus_pieces == 19


def test_need_reaching_tier():
    p = propose_for_need(A, 115)  # k = 10 → tier applies
    assert p.lots == 10 and p.unit_price_millimes == 22500 and p.tier_min_qty == 10


def test_tier_validation():
    assert validate_tiers(24000, [Tier(10, 22500), Tier(20, 21000)], 2) == []
    assert "tier_price_not_decreasing" in validate_tiers(24000, [Tier(10, 25000)], 2)
    assert "tier_threshold_not_increasing" in validate_tiers(24000, [Tier(10, 22500), Tier(10, 21000)], 2)
    assert "tier_threshold_must_exceed_min_qty" in validate_tiers(24000, [Tier(2, 22500)], 2)


@pytest.mark.parametrize("raw,expected", [("98 123 456", "+21698123456"), ("+216 22 333 444", "+21622333444"),
                                          ("0021671123456", "+21671123456"), ("216 55 000 111", "+21655000111")])
def test_phone_normalisation(raw, expected):
    assert normalize_tn_phone(raw) == expected


@pytest.mark.parametrize("raw", ["12345", "+33612345678", "1234567890", "01234567"])
def test_phone_rejects(raw):
    with pytest.raises(PhoneFormatError):
        normalize_tn_phone(raw)


def test_timezone_storage_utc_and_local_display(settings):
    from datetime import datetime
    from zoneinfo import ZoneInfo

    from django.utils import timezone

    assert settings.TIME_ZONE == "Africa/Tunis" and settings.USE_TZ
    # 23:30 UTC on 31 Jan is already 1 Feb in Tunis (UTC+1): period attribution must use local dates.
    utc = datetime(2026, 1, 31, 23, 30, tzinfo=ZoneInfo("UTC"))
    assert timezone.localtime(utc).date().isoformat() == "2026-02-01"
