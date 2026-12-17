from apps.common.geo import normalize_city
from apps.organizations.models import DeliveryRule
from apps.pricing.engine import DeliveryTerms

DELIVERY = "DELIVERY"
PICKUP = "PICKUP"


def find_rule(seller, governorate, city, rules=None):
    """City rule wins over governorate rule. `rules` may be a prefetched list."""
    city_n = normalize_city(city)
    candidates = (
        rules
        if rules is not None
        else list(DeliveryRule.objects.filter(seller=seller, governorate=governorate, is_active=True))
    )
    gov_rule = None
    for r in candidates:
        if r.governorate != governorate or not r.is_active:
            continue
        if r.city and normalize_city(r.city) == city_n:
            return r
        if not r.city:
            gov_rule = r
    return gov_rule


def resolve_delivery(seller, method, governorate=None, city=None, rules=None):
    """Return (DeliveryTerms, None) or (None, error_code)."""
    if method == PICKUP:
        if not seller.pickup_enabled:
            return None, "PICKUP_UNAVAILABLE"
        return (
            DeliveryTerms(
                method=PICKUP,
                min_order_millimes=seller.min_order_millimes,
                fee_millimes=0,
                free_threshold_millimes=None,
                lead_time_days=seller.pickup_lead_time_days,
            ),
            None,
        )
    if method != DELIVERY:
        return None, "INVALID_METHOD"
    if not governorate:
        return None, "ADDRESS_REQUIRED"
    rule = find_rule(seller, governorate, city or "", rules)
    if rule is None:
        return None, "OUT_OF_ZONE"
    return (
        DeliveryTerms(
            method=DELIVERY,
            min_order_millimes=max(rule.min_order_millimes, seller.min_order_millimes),
            fee_millimes=rule.fee_millimes,
            free_threshold_millimes=rule.free_threshold_millimes,
            lead_time_days=rule.lead_time_days,
        ),
        None,
    )
