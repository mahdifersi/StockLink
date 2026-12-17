"""Demo data set (development only). Built through the real business services so that stock ledger,
order events, audit and outbox stay consistent. Re-runnable: every object has a stable natural key."""

import io
import secrets
from dataclasses import dataclass, field
from datetime import timedelta

from django.conf import settings
from django.db import transaction
from django.utils import timezone

from apps.accounts.models import User
from apps.catalog.models import Brand, Category, PriceTier, Product, SellerOffer
from apps.common.context import PERMISSIONS, OrgContext
from apps.common.geo import normalize_city
from apps.common.idempotency import run_idempotent
from apps.inventory.models import InventoryBalance, StockMovement
from apps.inventory.services import apply_movement, lock_balances
from apps.organizations.models import Address, DeliveryRule, Membership, Organization, OrganizationDocument
from apps.subscriptions.models import Plan, Subscription

DOMAIN = "example.test"

# (name_fr, name_ar, brand, category, variant, gtin, sale_unit, pieces, base price per lot in millimes)
PRODUCTS = [
    (
        "Huile de tournesol 1 L",
        "زيت دوار الشمس 1 لتر",
        "Safia",
        "huiles",
        "Bouteille 1 L",
        "06194000000017",
        "CARTON",
        12,
        24000,
    ),
    (
        "Huile de tournesol 2 L",
        "زيت دوار الشمس 2 لتر",
        "Safia",
        "huiles",
        "Bouteille 2 L",
        "06194000000024",
        "CARTON",
        6,
        23400,
    ),
    (
        "Huile d'olive vierge extra 1 L",
        "زيت زيتون بكر ممتاز 1 لتر",
        "Zitouna",
        "huiles",
        "Bouteille verre 1 L",
        "06194000000031",
        "CARTON",
        12,
        186000,
    ),
    (
        "Huile de maïs 1 L",
        "زيت الذرة 1 لتر",
        "Lesieur",
        "huiles",
        "Bouteille 1 L",
        "06194000000048",
        "CARTON",
        12,
        39600,
    ),
    (
        "Huile végétale 5 L",
        "زيت نباتي 5 لتر",
        "Safia",
        "huiles",
        "Bidon 5 L",
        "06194000000055",
        "CARTON",
        4,
        52000,
    ),
    (
        "Eau minérale 1,5 L",
        "مياه معدنية 1.5 لتر",
        "Safia Eau",
        "eaux",
        "Pack 6 x 1,5 L",
        "06194000000062",
        "PACK",
        6,
        3900,
    ),
    (
        "Eau minérale 0,5 L",
        "مياه معدنية 0.5 لتر",
        "Safia Eau",
        "eaux",
        "Pack 12 x 0,5 L",
        "06194000000079",
        "PACK",
        12,
        4800,
    ),
    (
        "Eau gazeuse 1 L",
        "مياه غازية 1 لتر",
        "Garci",
        "eaux",
        "Pack 6 x 1 L",
        "06194000000086",
        "PACK",
        6,
        6600,
    ),
    (
        "Eau minérale 5 L",
        "مياه معدنية 5 لتر",
        "Sabrine",
        "eaux",
        "Bidon 5 L",
        "06194000000093",
        "PACK",
        2,
        2600,
    ),
    (
        "Eau aromatisée citron 1,5 L",
        "مياه بنكهة الليمون 1.5 لتر",
        "Marwa",
        "eaux",
        "Pack 6 x 1,5 L",
        "06194000000109",
        "PACK",
        6,
        7200,
    ),
    (
        "Farine de blé 1 kg",
        "فارينة قمح 1 كغ",
        "Les Moulins",
        "epicerie-seche",
        "Sachet 1 kg",
        "06194000000116",
        "BAG",
        10,
        9000,
    ),
    (
        "Riz long grain 1 kg",
        "أرز طويل الحبة 1 كغ",
        "Riz d'Or",
        "epicerie-seche",
        "Sachet 1 kg",
        "06194000000123",
        "CARTON",
        10,
        32000,
    ),
    (
        "Lentilles 1 kg",
        "عدس 1 كغ",
        "El Fellah",
        "epicerie-seche",
        "Sachet 1 kg",
        "06194000000130",
        "CARTON",
        10,
        38000,
    ),
    (
        "Pois chiches 1 kg",
        "حمص 1 كغ",
        "El Fellah",
        "epicerie-seche",
        "Sachet 1 kg",
        "06194000000147",
        "CARTON",
        10,
        36000,
    ),
    (
        "Concentré de tomate 400 g",
        "طماطم مركزة 400 غ",
        "Sicam",
        "epicerie-seche",
        "Boîte 400 g",
        "06194000000154",
        "CARTON",
        24,
        43200,
    ),
    (
        "Sucre blanc 1 kg",
        "سكر أبيض 1 كغ",
        "Sucre de Tunisie",
        "sucre-cafe-the",
        "Sachet 1 kg",
        "06194000000161",
        "BAG",
        20,
        26000,
    ),
    (
        "Café moulu 250 g",
        "قهوة مطحونة 250 غ",
        "Bondin",
        "sucre-cafe-the",
        "Paquet 250 g",
        "06194000000178",
        "CARTON",
        20,
        98000,
    ),
    (
        "Thé vert 200 g",
        "شاي أخضر 200 غ",
        "Kasbah",
        "sucre-cafe-the",
        "Boîte 200 g",
        "06194000000185",
        "CARTON",
        24,
        79200,
    ),
    (
        "Thé noir 250 g",
        "شاي أسود 250 غ",
        "Lion",
        "sucre-cafe-the",
        "Boîte 250 g",
        "06194000000192",
        "CARTON",
        24,
        72000,
    ),
    (
        "Café soluble 100 g",
        "قهوة سريعة الذوبان 100 غ",
        "Nescafé",
        "sucre-cafe-the",
        "Bocal 100 g",
        "06194000000208",
        "CARTON",
        12,
        102000,
    ),
    (
        "Spaghetti 500 g",
        "سباغيتي 500 غ",
        "Randa",
        "pates-semoule",
        "Paquet 500 g",
        "06194000000215",
        "CARTON",
        20,
        21000,
    ),
    (
        "Coquillettes 500 g",
        "مقرونة صغيرة 500 غ",
        "Randa",
        "pates-semoule",
        "Paquet 500 g",
        "06194000000222",
        "CARTON",
        20,
        21000,
    ),
    (
        "Couscous moyen 1 kg",
        "كسكسي متوسط 1 كغ",
        "Diari",
        "pates-semoule",
        "Paquet 1 kg",
        "06194000000239",
        "CARTON",
        10,
        19500,
    ),
    (
        "Semoule fine 1 kg",
        "سميد رقيق 1 كغ",
        "Diari",
        "pates-semoule",
        "Paquet 1 kg",
        "06194000000246",
        "CARTON",
        10,
        18000,
    ),
    (
        "Vermicelles 500 g",
        "شعرية 500 غ",
        "Warda",
        "pates-semoule",
        "Paquet 500 g",
        "06194000000253",
        "CARTON",
        20,
        23000,
    ),
    (
        "Savon de toilette 125 g",
        "صابون 125 غ",
        "Palmolive",
        "hygiene",
        "Pain 125 g",
        "06194000000260",
        "CARTON",
        48,
        52800,
    ),
    (
        "Shampooing 400 ml",
        "شامبو 400 مل",
        "Dove",
        "hygiene",
        "Flacon 400 ml",
        "06194000000277",
        "CARTON",
        12,
        86400,
    ),
    (
        "Dentifrice 75 ml",
        "معجون أسنان 75 مل",
        "Signal",
        "hygiene",
        "Tube 75 ml",
        "06194000000284",
        "CARTON",
        24,
        64800,
    ),
    (
        "Papier toilette x4",
        "ورق صحي 4 لفات",
        "Lotus",
        "hygiene",
        "Paquet 4 rouleaux",
        "06194000000291",
        "PACK",
        6,
        21000,
    ),
    (
        "Couches bébé taille 4",
        "حفاضات أطفال مقاس 4",
        "Bimbo",
        "hygiene",
        "Paquet 30",
        "06194000000307",
        "CARTON",
        4,
        96000,
    ),
    (
        "Liquide vaisselle 1 L",
        "سائل غسيل الأواني 1 لتر",
        "Pril",
        "entretien",
        "Flacon 1 L",
        "06194000000314",
        "CARTON",
        12,
        42000,
    ),
    (
        "Lessive poudre 3 kg",
        "مسحوق غسيل 3 كغ",
        "Omo",
        "entretien",
        "Sac 3 kg",
        "06194000000321",
        "CARTON",
        4,
        78000,
    ),
    ("Javel 2 L", "ماء جافيل 2 لتر", "Lilas", "entretien", "Bidon 2 L", "06194000000338", "CARTON", 6, 13800),
    (
        "Nettoyant sol 1 L",
        "منظف أرضيات 1 لتر",
        "Ajax",
        "entretien",
        "Flacon 1 L",
        "06194000000345",
        "CARTON",
        12,
        45600,
    ),
    ("Éponges x3", "إسفنج 3 قطع", "Spontex", "entretien", "Lot de 3", "06194000000352", "CARTON", 24, 28800),
    (
        "Boisson gazeuse cola 1 L",
        "مشروب غازي كولا 1 لتر",
        "Boga",
        "boissons",
        "Pack 6 x 1 L",
        "06194000000369",
        "PACK",
        6,
        9600,
    ),
    (
        "Jus d'orange 1 L",
        "عصير برتقال 1 لتر",
        "Délice",
        "boissons",
        "Brique 1 L",
        "06194000000376",
        "CARTON",
        12,
        33600,
    ),
    (
        "Boisson citron 33 cl",
        "مشروب ليمون 33 صل",
        "Boga",
        "boissons",
        "Pack 24 canettes",
        "06194000000383",
        "PACK",
        24,
        21600,
    ),
    (
        "Lait demi-écrémé 1 L",
        "حليب نصف دسم 1 لتر",
        "Vitalait",
        "boissons",
        "Brique 1 L",
        "06194000000390",
        "PACK",
        6,
        8100,
    ),
    (
        "Sirop grenadine 75 cl",
        "شراب الرمان 75 صل",
        "Randa",
        "boissons",
        "Bouteille 75 cl",
        "06194000000406",
        "CARTON",
        12,
        42000,
    ),
]

SELLERS = [
    # key, legal name, display name, governorate, city, pickup
    ("A", "Sfax Distribution SARL", "Grossiste A — Sfax Distribution", "SFAX", "Sfax", False),
    ("B", "Dépôt du Centre SUARL", "Grossiste B — Dépôt du Centre", "SFAX", "Sakiet Ezzit", True),
    ("C", "Tunis Gros SA", "Grossiste C — Tunis Gros", "TUNIS", "Tunis", True),
]
BUYERS = [
    # key, display name, governorate, city, status
    ("sfax", "Épicerie Ben Salah", "SFAX", "Sfax", "APPROVED"),
    ("tunis", "Superette El Amen", "TUNIS", "Tunis", "APPROVED"),
    ("sousse", "Alimentation Sousse Centre", "SOUSSE", "Sousse", "APPROVED"),
    ("ariana", "Mini-marché Ennasr", "ARIANA", "Ariana", "APPROVED"),
    ("sakiet", "Épicerie Sakiet", "SFAX", "Sakiet Ezzit", "PENDING_REVIEW"),
]


@dataclass
class SeedReport:
    created_users: list = field(default_factory=list)  # (email, role label, password)
    counts: dict = field(default_factory=dict)
    skipped: list = field(default_factory=list)


def ctx_for(user, org):
    m = Membership.objects.get(user=user, organization=org, status=Membership.Status.ACTIVE)
    return OrgContext(
        user=user, organization=org, membership=m, permissions=set(PERMISSIONS[(org.kind, m.role)])
    )


class DemoSeeder:
    def __init__(self, reset_passwords=False, stdout=None):
        self.reset_passwords = reset_passwords
        self.report = SeedReport()
        self.users = {}
        self.orgs = {}
        self.offers = {}
        self.out = stdout

    # ---------- identities ----------
    def user(self, local, first, last, label, admin=False):
        email = f"{local}@{DOMAIN}"
        u = User.objects.filter(email=email).first()
        password = None
        if not u:
            password = secrets.token_urlsafe(12)
            if admin:
                u = User.objects.create_superuser(
                    email=email, password=password, first_name=first, last_name=last
                )
            else:
                u = User.objects.create_user(email=email, password=password, first_name=first, last_name=last)
            u.email_verified_at = timezone.now()
            u.save(update_fields=["email_verified_at"])
        elif self.reset_passwords:
            password = secrets.token_urlsafe(12)
            u.set_password(password)
            u.save(update_fields=["password"])
        if password:
            self.report.created_users.append((email, label, password))
        self.users[local] = u
        return u

    def member(self, u, org, role):
        Membership.objects.get_or_create(user=u, organization=org, defaults={"role": role})

    def organization(self, key, kind, legal, display, gov, city, status="APPROVED", **extra):
        bid = f"DEMO-{kind[0]}-{key.upper()}"
        org, _ = Organization.objects.get_or_create(
            business_id=bid,
            defaults=dict(
                kind=kind,
                status=status,
                legal_name=legal,
                display_name=display,
                phone="+21674000000",
                governorate=gov,
                city=city,
                address_line="Zone d'activité, rue 1",
                submitted_at=timezone.now(),
                approved_at=timezone.now() if status == "APPROVED" else None,
                **extra,
            ),
        )
        self.orgs[key] = org
        return org

    def build_identities(self):
        self.user("admin", "Admin", "StockLink", "Administrateur plateforme", admin=True)
        for key, legal, display, gov, city, pickup in SELLERS:
            org = self.organization(
                key,
                "WHOLESALER",
                legal,
                display,
                gov,
                city,
                pickup_enabled=pickup,
                pickup_address=f"Dépôt {display.split('— ')[-1]}, {city}" if pickup else "",
                pickup_lead_time_days=0 if pickup else 1,
                min_order_millimes=30000 if key == "B" else 0,
                opening_hours="Lun–Sam 7h30–17h",
                description="Grossiste fictif de démonstration.",
            )
            owner = self.user(
                f"grossiste-{key.lower()}",
                "Propriétaire",
                f"Grossiste {key}",
                f"Propriétaire grossiste {key}",
            )
            self.member(owner, org, "OWNER")
        sales = self.user(
            "commercial-a", "Sami", "Commercial", "Commercial grossiste A (ne modifie ni prix ni paiements)"
        )
        self.member(sales, self.orgs["A"], "SALES")
        wh = self.user("magasin-a", "Nadia", "Magasin", "Magasinier grossiste A (stock et préparation)")
        self.member(wh, self.orgs["A"], "WAREHOUSE")
        for key, display, gov, city, status in BUYERS:
            org = self.organization(key, "RETAILER", f"{display} SARL", display, gov, city, status=status)
            owner = self.user(f"epicerie-{key}", "Gérant", display, f"Propriétaire détaillant ({display})")
            self.member(owner, org, "OWNER")
            Address.objects.get_or_create(
                organization=org,
                label="Magasin",
                defaults=dict(
                    recipient_name=display,
                    phone="+21698123456",
                    governorate=gov,
                    city=city,
                    line="Avenue Habib Bourguiba",
                    is_default=True,
                ),
            )
            if status == "PENDING_REVIEW":
                self.document(org, owner)
        buyer = self.user(
            "acheteur-sfax", "Leila", "Achats", "Acheteuse détaillant Sfax (sans gestion d'équipe)"
        )
        self.member(buyer, self.orgs["sfax"], "BUYER")

    def document(self, org, user):
        if OrganizationDocument.objects.filter(organization=org).exists():
            return
        from pathlib import Path

        from reportlab.pdfgen import canvas

        buf = io.BytesIO()
        c = canvas.Canvas(buf)
        c.drawString(72, 760, f"Registre de commerce fictif — {org.display_name} (démonstration)")
        c.save()
        name = f"org_documents/{org.id}/demo-registre.pdf"
        target = Path(settings.PRIVATE_MEDIA_ROOT) / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(buf.getvalue())
        OrganizationDocument.objects.create(
            organization=org,
            original_name="registre-commerce.pdf",
            storage_name=name,
            content_type="application/pdf",
            size=len(buf.getvalue()),
            uploaded_by=user,
        )

    # ---------- subscriptions & zones ----------
    def build_subscriptions(self):
        from apps.subscriptions.services import renew_subscription, start_trial_if_eligible

        admin = self.users["admin"]
        a, b, c = self.orgs["A"], self.orgs["B"], self.orgs["C"]
        if not Subscription.objects.filter(organization=a).exists():
            with transaction.atomic():
                renew_subscription(
                    org=a,
                    plan=Plan.objects.get(code="pro"),
                    admin=admin,
                    method="VIREMENT",
                    reference="VIR-DEMO-001",
                )
        if not Subscription.objects.filter(organization=b).exists():
            with transaction.atomic():
                start_trial_if_eligible(b)
        if not Subscription.objects.filter(organization=c).exists():
            now = timezone.now()
            Subscription.objects.create(
                organization=c,
                plan=Plan.objects.get(code="essentiel"),
                status=Subscription.Status.EXPIRED,
                starts_at=now - timedelta(days=40),
                ends_at=now - timedelta(days=10),
                activated_by=admin,
                reminder_7_sent=True,
                reminder_1_sent=True,
            )

    def build_zones(self):
        rules = {
            "A": [
                ("SFAX", "", 100000, 8000, 250000, 1),
                ("SOUSSE", "", 150000, 12000, 400000, 2),
                ("TUNIS", "", 200000, 15000, 500000, 3),
                ("ARIANA", "", 200000, 15000, 500000, 3),
            ],
            "B": [("SFAX", "Sakiet Ezzit", 30000, 3000, 150000, 1), ("SFAX", "", 60000, 6000, 200000, 2)],
            "C": [
                ("TUNIS", "", 80000, 7000, 300000, 1),
                ("ARIANA", "", 80000, 9000, 300000, 1),
                ("BEN_AROUS", "", 100000, 9000, None, 2),
            ],
        }
        for key, items in rules.items():
            for gov, city, mn, fee, free, lead in items:
                DeliveryRule.objects.get_or_create(
                    seller=self.orgs[key],
                    governorate=gov,
                    city=normalize_city(city),
                    is_active=True,
                    defaults=dict(
                        min_order_millimes=mn,
                        fee_millimes=fee,
                        free_threshold_millimes=free,
                        lead_time_days=lead,
                    ),
                )

    # ---------- catalog ----------
    def build_catalog(self):
        cats = {c.code: c for c in Category.objects.all()}
        products = []
        for name_fr, name_ar, brand, cat, variant, gtin, *_ in PRODUCTS:
            b, _ = Brand.objects.get_or_create(name=brand)
            p, _ = Product.objects.get_or_create(
                gtin=gtin,
                defaults=dict(
                    category=cats[cat],
                    name_fr=name_fr,
                    name_ar=name_ar,
                    brand=b,
                    variant=variant,
                    status=Product.Status.APPROVED,
                ),
            )
            products.append(p)
        plan = {"A": range(0, 30), "B": range(20, 40), "C": range(0, 15)}
        price_factor = {"A": 1.0, "B": 0.97, "C": 1.03}
        for key, idx in plan.items():
            seller = self.orgs[key]
            for i in idx:
                spec = PRODUCTS[i]
                p = products[i]
                sale_unit, pieces, base = spec[6], spec[7], spec[8]
                if key == "A" and i == 0:  # contractual scenario offer (section 06)
                    sku, min_qty, step, price, tiers, stock = "HUILE-12", 2, 2, 24000, [(10, 22500)], 120
                else:
                    sku = f"{key}-{spec[5][-6:]}"
                    min_qty, step = (1, 1) if sale_unit != "CARTON" else (2 if key == "A" else 1, 1)
                    price = int(round(base * price_factor[key] / 100.0)) * 100
                    tiers = [(10, price - max(100, price // 20 // 100 * 100))] if i % 3 == 0 else []
                    stock = 40 + (i * 7) % 160
                offer, created = SellerOffer.objects.get_or_create(
                    seller=seller,
                    sku=sku,
                    defaults=dict(
                        product=p,
                        sale_unit=sale_unit,
                        pieces_per_unit=pieces,
                        min_qty=min_qty,
                        step_qty=step,
                        base_price_millimes=price,
                        is_published=True,
                        lead_time_days=1 if key != "C" else 2,
                        low_stock_threshold=10,
                    ),
                )
                if created:
                    for q, pr in tiers:
                        PriceTier.objects.create(offer=offer, min_qty=q, unit_price_millimes=pr)
                    InventoryBalance.objects.get_or_create(offer=offer, defaults={"physical_qty": 0})
                    with transaction.atomic():
                        bal = lock_balances([offer.id])[str(offer.id)]
                        apply_movement(
                            bal,
                            physical_delta=stock,
                            reserved_delta=0,
                            reason=StockMovement.Reason.INITIAL,
                            event_key=f"demo-initial:{offer.id}",
                            comment="Stock initial (démo)",
                        )
                self.offers[(key, i)] = offer
        # Water pack for seller B used by the contractual scenario (3 packs x 15,000 TND, pickup).
        p_water = products[5]
        offer_b, created = SellerOffer.objects.get_or_create(
            seller=self.orgs["B"],
            sku="EAU-6",
            defaults=dict(
                product=p_water,
                sale_unit="PACK",
                pieces_per_unit=6,
                min_qty=1,
                step_qty=1,
                base_price_millimes=15000,
                is_published=True,
                lead_time_days=0,
                low_stock_threshold=5,
            ),
        )
        if created:
            InventoryBalance.objects.get_or_create(offer=offer_b, defaults={"physical_qty": 0})
            with transaction.atomic():
                bal = lock_balances([offer_b.id])[str(offer_b.id)]
                apply_movement(
                    bal,
                    physical_delta=60,
                    reserved_delta=0,
                    reason=StockMovement.Reason.INITIAL,
                    event_key=f"demo-initial:{offer_b.id}",
                    comment="Stock initial (démo)",
                )
        self.offers[("B", "water")] = offer_b

    # ---------- orders ----------
    def place(self, buyer_key, seller_key, lines, method="DELIVERY", user_local=None):
        from apps.checkout import services as checkout

        org = self.orgs[buyer_key]
        user = self.users[user_local or f"epicerie-{buyer_key}"]
        for offer, qty in lines:
            with transaction.atomic():
                checkout.set_line(user, org, offer.id, qty)
        addr = Address.objects.filter(organization=org, is_default=True).first()
        groups = [
            {
                "seller_id": str(self.orgs[seller_key].id),
                "method": method,
                "address_id": str(addr.id) if method == "DELIVERY" else None,
            }
        ]
        with transaction.atomic():
            quote = checkout.create_quote(user, org, groups)
        key = secrets.token_hex(16)
        payload = {"quote_id": str(quote.id), "cart_version": quote.cart_version}
        _, body = run_idempotent(
            organization=org,
            user=user,
            operation="checkout.confirm",
            key=key,
            payload=payload,
            fn=lambda: checkout.confirm(user, org, payload["quote_id"], payload["cart_version"]),
        )
        return body["orders"][0]["id"]

    def act(self, order_id, action, who, org_key, **kw):
        from apps.orders.models import Order
        from apps.orders.services import transition

        ctx = ctx_for(self.users[who], self.orgs[org_key])
        with transaction.atomic():
            v = Order.objects.get(pk=order_id).version
            transition(order_id, action, ctx=ctx, version=v, **kw)

    def build_orders(self):
        from apps.orders.models import Order
        from apps.orders.services import open_incident, record_payment

        demo_buyers = [self.orgs[k] for k, *_ in BUYERS]
        if Order.objects.filter(buyer__in=demo_buyers).exists():
            self.report.skipped.append("commandes (déjà présentes)")
            return
        A, ga = "A", "grossiste-a"
        oil, today = self.offers[("A", 0)], timezone.localdate().isoformat()
        # 1. Submitted, waiting for acceptance (Sfax, contractual 10 cartons → 233,000 TND)
        self.place("sfax", A, [(oil, 10)])
        # 2. Accepted (Tunis)
        o2 = self.place("tunis", A, [(self.offers[("A", 11)], 6), (self.offers[("A", 15)], 4)])
        self.act(o2, "accept", ga, A)
        # 3. Preparing (Sousse)
        o3 = self.place("sousse", A, [(self.offers[("A", 2)], 2)])
        self.act(o3, "accept", ga, A)
        self.act(o3, "prepare", "magasin-a", A)
        # 4. Shipped (Sfax, by the BUYER collaborator)
        o4 = self.place("sfax", A, [(self.offers[("A", 16)], 2)], user_local="acheteur-sfax")
        for action, who in (("accept", ga), ("prepare", "magasin-a"), ("ship", "magasin-a")):
            self.act(o4, action, who, A)
        # 5. Delivered + payment declared (Tunis)
        o5 = self.place("tunis", A, [(self.offers[("A", 26)], 3)])
        for action, who in (("accept", ga), ("prepare", "magasin-a"), ("ship", "magasin-a")):
            self.act(o5, action, who, A)
        self.act(o5, "deliver", "magasin-a", A, delivered_on=today)
        with transaction.atomic():
            o = Order.objects.get(pk=o5)
            record_payment(
                o5,
                ctx_for(self.users[ga], self.orgs[A]),
                kind="PAYMENT",
                amount_millimes=o.total_millimes,
                method="ESPECES",
                occurred_on=today,
                reference="Reçu 0042",
                version=o.version,
            )
        # 6. Pickup at B: ready for pickup (Sfax) and completed (Sfax)
        water = self.offers[("B", "water")]
        o6 = self.place("sfax", "B", [(water, 3)], method="PICKUP")
        for action in ("accept", "prepare", "ready_for_pickup"):
            self.act(o6, action, "grossiste-b", "B")
        o7 = self.place("sfax", "B", [(self.offers[("B", 21)], 2)], method="PICKUP")
        for action in ("accept", "prepare", "ready_for_pickup", "collect"):
            self.act(o7, action, "grossiste-b", "B")
        self.act(o7, "complete", "epicerie-sfax", "sfax")
        # 7. Rejected (Sousse) and cancelled by the buyer (Tunis)
        o8 = self.place("sousse", A, [(self.offers[("A", 4)], 4)])
        self.act(
            o8, "reject", ga, A, reason="Rupture fournisseur sur ce format, merci de commander le bidon 2 L."
        )
        o9 = self.place("tunis", A, [(self.offers[("A", 12)], 6)])
        self.act(o9, "cancel", "epicerie-tunis", "tunis", reason="Commande passée en double.")
        # 8. Delivered with an open incident (Ariana)
        o10 = self.place("ariana", A, [(self.offers[("A", 27)], 9)])
        for action, who in (("accept", ga), ("prepare", "magasin-a"), ("ship", "magasin-a")):
            self.act(o10, action, who, A)
        self.act(o10, "deliver", "magasin-a", A, delivered_on=today)
        with transaction.atomic():
            o = Order.objects.prefetch_related("items").get(pk=o10)
            item = o.items.first()
            open_incident(
                o10,
                ctx_for(self.users["epicerie-ariana"], self.orgs["ariana"]),
                kind="DAMAGED",
                description="Deux cartons abîmés à la livraison (photos à joindre).",
                lines=[{"order_item_id": item.id, "qty": 2}],
            )

    def build_promos(self):
        """Wholesaler A: a welcome code (10 %, once per retailer, from 100,000 TND of goods)."""
        from apps.pricing.models import PromoCode

        PromoCode.objects.get_or_create(
            seller=self.orgs["A"],
            code="BIENVENUE10",
            defaults=dict(
                kind=PromoCode.Kind.PERCENT,
                percent_bp=1000,
                description="Offre de bienvenue : 10 % sur votre commande",
                min_subtotal_millimes=100_000,
                max_uses_per_buyer=1,
                created_by=self.users["grossiste-a"],
            ),
        )

    def run(self):
        self.build_identities()
        self.build_subscriptions()
        self.build_zones()
        self.build_catalog()
        self.build_orders()
        self.build_promos()
        from apps.orders.models import Order
        from apps.pricing.models import PromoCode

        self.report.counts = {
            "grossistes": Organization.objects.filter(business_id__startswith="DEMO-W-").count(),
            "détaillants": Organization.objects.filter(business_id__startswith="DEMO-R-").count(),
            "produits": Product.objects.filter(gtin__in=[p[5] for p in PRODUCTS]).count(),
            "offres": SellerOffer.objects.filter(seller__business_id__startswith="DEMO-W-").count(),
            "commandes": Order.objects.filter(buyer__business_id__startswith="DEMO-R-").count(),
            "codes promo": PromoCode.objects.filter(seller__business_id__startswith="DEMO-W-").count(),
        }
        return self.report
