"""Tunisian governorates (codes stable, labels FR/AR) and phone normalisation."""

import re

GOVERNORATES = [
    ("ARIANA", "Ariana", "أريانة"),
    ("BEJA", "Béja", "باجة"),
    ("BEN_AROUS", "Ben Arous", "بن عروس"),
    ("BIZERTE", "Bizerte", "بنزرت"),
    ("GABES", "Gabès", "قابس"),
    ("GAFSA", "Gafsa", "قفصة"),
    ("JENDOUBA", "Jendouba", "جندوبة"),
    ("KAIROUAN", "Kairouan", "القيروان"),
    ("KASSERINE", "Kasserine", "القصرين"),
    ("KEBILI", "Kébili", "قبلي"),
    ("KEF", "Le Kef", "الكاف"),
    ("MAHDIA", "Mahdia", "المهدية"),
    ("MANOUBA", "La Manouba", "منوبة"),
    ("MEDENINE", "Médenine", "مدنين"),
    ("MONASTIR", "Monastir", "المنستير"),
    ("NABEUL", "Nabeul", "نابل"),
    ("SFAX", "Sfax", "صفاقس"),
    ("SIDI_BOUZID", "Sidi Bouzid", "سيدي بوزيد"),
    ("SILIANA", "Siliana", "سليانة"),
    ("SOUSSE", "Sousse", "سوسة"),
    ("TATAOUINE", "Tataouine", "تطاوين"),
    ("TOZEUR", "Tozeur", "توزر"),
    ("TUNIS", "Tunis", "تونس"),
    ("ZAGHOUAN", "Zaghouan", "زغوان"),
]
GOVERNORATE_CHOICES = [(code, fr) for code, fr, _ in GOVERNORATES]
GOVERNORATE_CODES = {code for code, _, _ in GOVERNORATES}


class PhoneFormatError(ValueError):
    pass


def normalize_tn_phone(raw: str) -> str:
    """Normalise a Tunisian number to +216XXXXXXXX (8 national digits)."""
    digits = re.sub(r"[\s\-\.\(\)]", "", raw or "")
    if digits.startswith("00216"):
        digits = digits[5:]
    elif digits.startswith("+216"):
        digits = digits[4:]
    elif digits.startswith("216") and len(digits) == 11:
        digits = digits[3:]
    if not re.fullmatch(r"[2-9]\d{7}", digits):
        raise PhoneFormatError("invalid_tn_phone")
    return "+216" + digits


def normalize_city(value: str) -> str:
    return " ".join((value or "").strip().lower().split())
