"""Catalog import (CSV UTF-8 / XLSX): preview per line, then atomic, idempotent application."""

import csv
import hashlib
import io
import re

from django.conf import settings
from django.db import IntegrityError, transaction
from django.utils import timezone

from apps.audit.models import audit
from apps.catalog.models import Category, ImportBatch, PriceTier, Product, SellerOffer
from apps.catalog.services import get_or_create_brand, has_history
from apps.common.errors import conflict, invalid, not_found
from apps.common.money import AmountFormatError, format_tnd, tnd_to_millimes
from apps.inventory.models import InventoryBalance, StockMovement
from apps.inventory.services import apply_movement, lock_balances
from apps.subscriptions import services as subs

COLUMNS = [
    "sku",
    "gtin",
    "name_fr",
    "name_ar",
    "brand",
    "category",
    "pack_size",
    "min_qty",
    "step_qty",
    "price_tnd",
    "physical_stock",
    "low_stock_threshold",
]
SKU_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9\-_.]{0,63}$")
GTIN_RE = re.compile(r"^\d{8,14}$")
MESSAGES = {
    "REQUIRED": "Valeur obligatoire",
    "INVALID_SKU": "SKU invalide (lettres, chiffres, - _ .)",
    "DUPLICATE_SKU": "SKU présent plusieurs fois dans le fichier",
    "INVALID_GTIN": "GTIN invalide (8 à 14 chiffres, saisi en texte)",
    "AMBIGUOUS_NUMBER_CELL": "Cellule numérique : saisissez cet identifiant en texte pour conserver les zéros",
    "UNKNOWN_CATEGORY": "Catégorie inconnue",
    "NOT_INTEGER": "Nombre entier attendu",
    "MIN_1": "Doit être supérieur ou égal à 1",
    "NEGATIVE": "Valeur négative interdite",
    "AMBIGUOUS_PRICE": "Format de prix ambigu (utilisez 24,500 ou 24.500)",
    "PRICE_TOO_PRECISE": "Plus de 3 décimales",
    "INVALID_PRICE": "Prix invalide",
    "PRICE_NOT_POSITIVE": "Le prix doit être positif",
    "BELOW_RESERVED": "Stock inférieur à la quantité réservée par des commandes",
    "PACK_CHANGE_FORBIDDEN": "Conditionnement modifié sur une offre déjà mouvementée : créez un nouveau SKU",
    "TIERS_INCOMPATIBLE": "Nouveau prix incompatible avec les paliers existants",
    "OFFER_ARCHIVED": "Offre archivée",
}


def _cell(v):
    if v is None:
        return ""
    return str(v).strip()


def parse_file(uploaded):
    cfg = settings.STOCKLINK
    if uploaded.size > cfg["IMPORT_MAX_BYTES"]:
        raise invalid("FILE_TOO_LARGE", "Fichier trop volumineux (5 Mo maximum).")
    name = (uploaded.name or "").lower()
    raw = uploaded.read()
    digest = hashlib.sha256(raw).hexdigest()
    rows = []
    if name.endswith(".csv"):
        try:
            text = raw.decode("utf-8-sig")
        except UnicodeDecodeError:
            raise invalid("ENCODING", "Le fichier CSV doit être encodé en UTF-8.")
        sample = text[:2048]
        delimiter = ";" if sample.count(";") > sample.count(",") else ","
        reader = csv.reader(io.StringIO(text), delimiter=delimiter)
        data = [[c.strip() for c in r] for r in reader if any(c.strip() for c in r)]
        if not data:
            raise invalid("EMPTY_FILE", "Fichier vide.")
        header, body = [h.lower() for h in data[0]], data[1:]
        for r in body:
            rows.append({h: (r[i] if i < len(r) else "") for i, h in enumerate(header)})
            for h in header:
                rows[-1].setdefault(f"__type_{h}", "s")
    elif name.endswith(".xlsx"):
        from openpyxl import load_workbook

        try:
            # data_only: never evaluate formulas; xlsx cannot carry VBA macros (xlsm refused).
            wb = load_workbook(io.BytesIO(raw), read_only=True, data_only=True)
        except Exception:
            raise invalid("INVALID_XLSX", "Fichier XLSX illisible.")
        ws = wb.worksheets[0]
        it = ws.iter_rows(values_only=True)
        try:
            header = [_cell(h).lower() for h in next(it)]
        except StopIteration:
            raise invalid("EMPTY_FILE", "Fichier vide.")
        for r in it:
            if r is None or not any(v not in (None, "") for v in r):
                continue
            row = {}
            for i, h in enumerate(header):
                v = r[i] if i < len(r) else None
                row[h] = _cell(v) if not isinstance(v, float) or not v.is_integer() else str(int(v))
                row[f"__type_{h}"] = "n" if isinstance(v, int | float) and not isinstance(v, bool) else "s"
            rows.append(row)
        wb.close()
    else:
        raise invalid("FILE_TYPE", "Formats acceptés : .csv (UTF-8) ou .xlsx.")
    missing = [c for c in COLUMNS if c not in header]
    if missing:
        raise invalid("MISSING_COLUMNS", "Colonnes manquantes.", {"missing": missing, "expected": COLUMNS})
    if len(rows) > cfg["IMPORT_MAX_ROWS"]:
        raise invalid("TOO_MANY_ROWS", f"Limite de {cfg['IMPORT_MAX_ROWS']} lignes dépassée.")
    return rows, digest


def _int(row, key, errors, minimum):
    v = row.get(key, "")
    if v == "":
        errors.append((key, "REQUIRED"))
        return None
    if not re.fullmatch(r"-?\d+", v):
        errors.append((key, "NOT_INTEGER"))
        return None
    n = int(v)
    if n < minimum:
        errors.append((key, "MIN_1" if minimum == 1 else "NEGATIVE"))
        return None
    return n


def validate_rows(seller, rows):
    categories = {c.code: c for c in Category.objects.filter(is_active=True)}
    skus = [r.get("sku", "") for r in rows]
    counts = {}
    for s in skus:
        counts[s] = counts.get(s, 0) + 1
    existing = {
        o.sku: o
        for o in SellerOffer.objects.select_related("balance")
        .prefetch_related("tiers")
        .filter(seller=seller, sku__in=skus)
    }
    valid, errors = [], []
    creates = updates = unchanged = 0
    for idx, row in enumerate(rows, start=2):  # line 1 is the header
        errs = []
        sku = row.get("sku", "")
        if not sku:
            errs.append(("sku", "REQUIRED"))
        elif row.get("__type_sku") == "n":
            errs.append(("sku", "AMBIGUOUS_NUMBER_CELL"))
        elif not SKU_RE.match(sku):
            errs.append(("sku", "INVALID_SKU"))
        elif counts.get(sku, 0) > 1:
            errs.append(("sku", "DUPLICATE_SKU"))
        gtin = row.get("gtin", "")
        if gtin:
            if row.get("__type_gtin") == "n":
                errs.append(("gtin", "AMBIGUOUS_NUMBER_CELL"))
            elif not GTIN_RE.match(gtin):
                errs.append(("gtin", "INVALID_GTIN"))
        if not row.get("name_fr"):
            errs.append(("name_fr", "REQUIRED"))
        cat = categories.get(row.get("category", ""))
        if not cat:
            errs.append(("category", "UNKNOWN_CATEGORY" if row.get("category") else "REQUIRED"))
        pack = _int(row, "pack_size", errs, 1)
        min_qty = _int(row, "min_qty", errs, 1)
        step = _int(row, "step_qty", errs, 1)
        stock = _int(row, "physical_stock", errs, 0)
        threshold = _int(row, "low_stock_threshold", errs, 0)
        price = None
        try:
            price = tnd_to_millimes(row.get("price_tnd", ""))
            if price <= 0:
                errs.append(("price_tnd", "PRICE_NOT_POSITIVE"))
        except AmountFormatError as exc:
            code = {
                "ambiguous": "AMBIGUOUS_PRICE",
                "too_many_decimals": "PRICE_TOO_PRECISE",
                "empty": "REQUIRED",
            }.get(str(exc), "INVALID_PRICE")
            errs.append(("price_tnd", code))
        offer = existing.get(sku)
        change = None
        if offer and not errs:
            if offer.archived_at:
                errs.append(("sku", "OFFER_ARCHIVED"))
            balance = getattr(offer, "balance", None)
            if balance and stock is not None and stock < balance.reserved_qty:
                errs.append(("physical_stock", "BELOW_RESERVED"))
            if pack != offer.pieces_per_unit and has_history(offer):
                errs.append(("pack_size", "PACK_CHANGE_FORBIDDEN"))
            tiers = list(offer.tiers.all())
            if tiers and price is not None and price <= tiers[0].unit_price_millimes:
                errs.append(("price_tnd", "TIERS_INCOMPATIBLE"))
            if tiers and min_qty is not None and tiers[0].min_qty <= min_qty:
                errs.append(("min_qty", "TIERS_INCOMPATIBLE"))
            if not errs:
                diffs = {}
                for field, new in (
                    ("pieces_per_unit", pack),
                    ("min_qty", min_qty),
                    ("step_qty", step),
                    ("base_price_millimes", price),
                    ("low_stock_threshold", threshold),
                ):
                    if getattr(offer, field) != new:
                        diffs[field] = [getattr(offer, field), new]
                if balance and balance.physical_qty != stock:
                    diffs["physical_qty"] = [balance.physical_qty, stock]
                change = diffs
        if errs:
            for col, code in errs:
                errors.append(
                    {
                        "line": idx,
                        "sku": sku,
                        "column": col,
                        "code": code,
                        "message": MESSAGES.get(code, code),
                        "value": row.get(col, ""),
                    }
                )
            continue
        entry = {
            "line": idx,
            "sku": sku,
            "gtin": gtin,
            "name_fr": row["name_fr"],
            "name_ar": row.get("name_ar", ""),
            "brand": row.get("brand", ""),
            "category": cat.code,
            "pieces_per_unit": pack,
            "min_qty": min_qty,
            "step_qty": step,
            "base_price_millimes": price,
            "physical_qty": stock,
            "low_stock_threshold": threshold,
        }
        if offer:
            entry.update(
                {
                    "action": "update" if change else "unchanged",
                    "offer_id": str(offer.id),
                    "observed_offer_version": offer.version,
                    "observed_stock_version": offer.balance.version if hasattr(offer, "balance") else None,
                    "changes": change or {},
                }
            )
            if change:
                updates += 1
            else:
                unchanged += 1
        else:
            entry["action"] = "create"
            creates += 1
        valid.append(entry)
    summary = {
        "rows": len(rows),
        "creates": creates,
        "updates": updates,
        "unchanged": unchanged,
        "error_count": len(errors),
        "error_lines": len({e["line"] for e in errors}),
    }
    return valid, errors, summary


@transaction.atomic
def create_preview(*, seller, actor, uploaded, client_import_id):
    if not client_import_id or len(client_import_id) > 64:
        raise invalid("IMPORT_ID_REQUIRED", "Identifiant d'import manquant.")
    existing = ImportBatch.objects.filter(seller=seller, client_import_id=client_import_id).first()
    if existing:
        return existing, False
    rows, digest = parse_file(uploaded)
    valid, errors, summary = validate_rows(seller, rows)
    try:
        with transaction.atomic():
            batch = ImportBatch.objects.create(
                seller=seller,
                client_import_id=client_import_id,
                file_name=uploaded.name[:200],
                file_sha256=digest,
                rows=valid,
                errors=errors,
                summary=summary,
                created_by=actor,
            )
    except IntegrityError:
        return ImportBatch.objects.get(seller=seller, client_import_id=client_import_id), False
    return batch, True


@transaction.atomic
def confirm(*, seller, actor, batch_id):
    org = subs.lock_org(seller.id)
    batch = ImportBatch.objects.select_for_update().filter(pk=batch_id, seller=seller).first()
    if not batch:
        raise not_found()
    if batch.status == ImportBatch.Status.APPLIED:
        return batch, False  # second confirmation: no additional effect
    if batch.errors:
        raise conflict(
            "IMPORT_HAS_ERRORS",
            "Corrigez les erreurs puis envoyez un nouveau fichier.",
            {"error_count": len(batch.errors)},
        )
    if batch.status == ImportBatch.Status.CONFLICT:
        raise conflict("IMPORT_CONFLICT", "Le catalogue a changé depuis l'aperçu. Relancez l'import.")
    updates = [r for r in batch.rows if r["action"] == "update"]
    creates = [r for r in batch.rows if r["action"] == "create"]
    offer_ids = sorted(r["offer_id"] for r in updates)
    offers = {
        str(o.id): o for o in SellerOffer.objects.select_for_update().filter(id__in=offer_ids).order_by("id")
    }
    balances = lock_balances(offer_ids)
    stale = []
    for r in updates:
        o, b = offers.get(r["offer_id"]), balances.get(r["offer_id"])
        if (
            not o
            or o.version != r["observed_offer_version"]
            or (b and b.version != r["observed_stock_version"])
        ):
            stale.append(r["sku"])
    if stale:
        # Record the conflict outside the rolled-back transaction would lose it; we keep the batch
        # status by raising after marking in a savepoint-free way: the client simply re-uploads.
        raise conflict(
            "IMPORT_CONFLICT",
            "Des offres ont été modifiées depuis l'aperçu. Relancez l'import.",
            {"skus": stale},
        )
    if creates:
        subs.require_offer_quota(org, len(creates))
    if SellerOffer.objects.filter(seller=seller, sku__in=[r["sku"] for r in creates]).exists():
        raise conflict("IMPORT_CONFLICT", "Un SKU a été créé entre-temps. Relancez l'import.")
    categories = {c.code: c for c in Category.objects.all()}
    created_ids = []
    for r in creates:
        product = None
        if r["gtin"]:
            product = Product.objects.filter(gtin=r["gtin"], status=Product.Status.APPROVED).first()
        if product is None:
            product = Product.objects.create(
                category=categories[r["category"]],
                brand=get_or_create_brand(r["brand"]),
                name_fr=r["name_fr"],
                name_ar=r["name_ar"],
                gtin=r["gtin"],
                status=Product.Status.PENDING,
                submitted_by=seller,
            )
        offer = SellerOffer.objects.create(
            seller=seller,
            product=product,
            sku=r["sku"],
            sale_unit=SellerOffer.SaleUnit.CARTON if r["pieces_per_unit"] > 1 else SellerOffer.SaleUnit.UNIT,
            pieces_per_unit=r["pieces_per_unit"],
            min_qty=r["min_qty"],
            step_qty=r["step_qty"],
            base_price_millimes=r["base_price_millimes"],
            low_stock_threshold=r["low_stock_threshold"],
            is_published=True,
        )
        balance = InventoryBalance.objects.create(offer=offer)
        if r["physical_qty"]:
            balance = lock_balances([offer.id])[str(offer.id)]
            apply_movement(
                balance,
                physical_delta=r["physical_qty"],
                reserved_delta=0,
                reason=StockMovement.Reason.IMPORT,
                event_key=f"import:{batch.id}:{offer.id}",
                actor=actor,
                reference_type="import",
                reference_id=batch.id,
            )
        created_ids.append(str(offer.id))
    for r in updates:
        o, b = offers[r["offer_id"]], balances.get(r["offer_id"])
        for field in ("pieces_per_unit", "min_qty", "step_qty", "base_price_millimes", "low_stock_threshold"):
            setattr(o, field, r[field])
        o.version += 1
        o.save()
        delta = r["physical_qty"] - b.physical_qty
        if delta:
            apply_movement(
                b,
                physical_delta=delta,
                reserved_delta=0,
                reason=StockMovement.Reason.IMPORT,
                event_key=f"import:{batch.id}:{o.id}",
                actor=actor,
                reference_type="import",
                reference_id=batch.id,
                comment=f"Import {batch.file_name}",
            )
    batch.status = ImportBatch.Status.APPLIED
    batch.applied_at = timezone.now()
    batch.result = {"created": len(creates), "updated": len(updates), "created_offer_ids": created_ids}
    batch.save()
    audit(actor, "IMPORT_APPLIED", batch, organization=seller, **batch.result)
    _ = PriceTier
    return batch, True


def batch_data(b):
    return {
        "id": str(b.id),
        "client_import_id": b.client_import_id,
        "file_name": b.file_name,
        "status": b.status,
        "summary": b.summary,
        "errors": b.errors[:500],
        "rows": b.rows[:500],
        "result": b.result,
        "created_at": b.created_at,
        "applied_at": b.applied_at,
        "can_confirm": not b.errors and b.status == "PREVIEW",
    }


def template_rows():
    return [
        [
            "HUILE-1L-12",
            "06194001234567",
            "Huile de tournesol 1 L",
            "زيت دوار الشمس 1 لتر",
            "Safia",
            "huiles",
            "12",
            "2",
            "2",
            "24,000",
            "40",
            "5",
        ]
    ]


def export_rows(seller):
    for o in (
        SellerOffer.objects.select_related("product__brand", "product__category", "balance")
        .filter(seller=seller, archived_at__isnull=True)
        .order_by("sku")
    ):
        yield [
            o.sku,
            o.product.gtin,
            o.product.name_fr,
            o.product.name_ar,
            o.product.brand.name if o.product.brand_id else "",
            o.product.category.code,
            o.pieces_per_unit,
            o.min_qty,
            o.step_qty,
            format_tnd(o.base_price_millimes).replace(" TND", "").replace(" ", ""),
            o.balance.physical_qty if hasattr(o, "balance") else 0,
            o.low_stock_threshold,
        ]
