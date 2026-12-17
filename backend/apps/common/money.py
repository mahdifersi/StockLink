"""Monetary helpers. All amounts are integer millimes (1 TND = 1000 millimes)."""

from decimal import ROUND_CEILING, ROUND_HALF_UP, Decimal, InvalidOperation

MILLIMES_PER_TND = 1000


class AmountFormatError(ValueError):
    pass


def tnd_to_millimes(value) -> int:
    """Exact conversion of a decimal TND string ("24", "24.5", "24,500") to millimes.

    Rejects more than 3 decimals (would require silent rounding) and ambiguous formats.
    """
    if isinstance(value, int):
        return value * MILLIMES_PER_TND
    text = str(value).strip().replace(" ", "").replace(" ", "")
    if not text:
        raise AmountFormatError("empty")
    if "," in text and "." in text:
        raise AmountFormatError("ambiguous")
    if text.count(",") > 1 or text.count(".") > 1:
        raise AmountFormatError("ambiguous")
    text = text.replace(",", ".")
    try:
        dec = Decimal(text)
    except InvalidOperation:
        raise AmountFormatError("invalid")
    if not dec.is_finite():
        raise AmountFormatError("invalid")
    exponent = dec.as_tuple().exponent
    if isinstance(exponent, int) and exponent < -3:
        raise AmountFormatError("too_many_decimals")
    millimes = dec * MILLIMES_PER_TND
    if millimes != millimes.to_integral_value():
        raise AmountFormatError("too_many_decimals")
    return int(millimes)


def divide_round_half_up(numerator: int, denominator: int) -> int:
    """Integer division rounded to the nearest millime, half up (for per-piece display only)."""
    if denominator <= 0:
        raise ValueError("denominator must be positive")
    return int((Decimal(numerator) / Decimal(denominator)).quantize(Decimal(1), rounding=ROUND_HALF_UP))


def ceil_div(a: int, b: int) -> int:
    return int((Decimal(a) / Decimal(b)).to_integral_value(rounding=ROUND_CEILING))


def format_tnd(millimes: int) -> str:
    """French display: 1 234,500 TND (non-breaking narrow spaces avoided for PDFs)."""
    sign = "-" if millimes < 0 else ""
    m = abs(millimes)
    units, frac = divmod(m, MILLIMES_PER_TND)
    units_str = f"{units:,}".replace(",", " ")
    return f"{sign}{units_str},{frac:03d} TND"
