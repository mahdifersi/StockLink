from datetime import timedelta

from django.db import transaction
from django.utils import timezone

from apps.audit.models import audit
from apps.common.errors import conflict, invalid
from apps.messaging.models import enqueue
from apps.organizations.models import Membership, Organization
from apps.subscriptions.models import Plan, PlanRequest, Subscription, SubscriptionReceipt


def receipt_number(now):
    import uuid

    return f"RS-{now:%Y%m%d}-{uuid.uuid4().hex[:6].upper()}"


def active_subscription(org, at=None):
    at = at or timezone.now()
    return (
        Subscription.objects.select_related("plan")
        .filter(organization=org, status=Subscription.Status.ACTIVE, starts_at__lte=at, ends_at__gt=at)
        .first()
    )


def seller_is_active(org, at=None):
    return (
        org.kind == Organization.Kind.WHOLESALER
        and org.status == Organization.Status.APPROVED
        and (active_subscription(org, at) is not None)
    )


def active_seller_ids_subquery():
    """Sellers with an approved status and a currently valid subscription (for search filtering)."""
    now = timezone.now()
    return Subscription.objects.filter(
        status=Subscription.Status.ACTIVE,
        starts_at__lte=now,
        ends_at__gt=now,
        organization__status="APPROVED",
    ).values("organization_id")


def start_trial_if_eligible(org, actor=None):
    """Trial starts at first approval, once per organization."""
    if org.kind != Organization.Kind.WHOLESALER or org.trial_started_at:
        return None
    plan = Plan.objects.filter(is_trial=True, is_active=True).order_by("position").first()
    if not plan:
        return None
    now = timezone.now()
    org.trial_started_at = now
    org.save(update_fields=["trial_started_at"])
    return Subscription.objects.create(
        organization=org,
        plan=plan,
        starts_at=now,
        ends_at=now + timedelta(days=plan.duration_days),
        activated_by=actor,
    )


def published_offer_count(org):
    from apps.catalog.models import SellerOffer

    return SellerOffer.objects.filter(seller=org, is_published=True, archived_at__isnull=True).count()


def active_member_count(org):
    return Membership.objects.filter(organization=org, status=Membership.Status.ACTIVE).count()


def lock_org(org_id):
    return Organization.objects.select_for_update().get(pk=org_id)


def require_offer_quota(org, additional):
    """Call inside a transaction after lock_org(org)."""
    sub = active_subscription(org)
    if sub is None:
        raise conflict("SUBSCRIPTION_INACTIVE", "Votre abonnement est expiré. Renouvelez-le pour publier.")
    current = published_offer_count(org)
    if current + additional > sub.plan.max_published_offers:
        raise conflict(
            "OFFER_QUOTA_EXCEEDED",
            f"Votre formule autorise {sub.plan.max_published_offers} offres publiées.",
            {"limit": sub.plan.max_published_offers, "current": current, "requested": additional},
        )


def require_member_quota(org, additional=1):
    if org.kind != Organization.Kind.WHOLESALER:
        return
    sub = active_subscription(org)
    if sub is None:
        raise conflict("SUBSCRIPTION_INACTIVE", "Votre abonnement est expiré.")
    current = active_member_count(org)
    if current + additional > sub.plan.max_active_members:
        raise conflict(
            "MEMBER_QUOTA_EXCEEDED",
            f"Votre formule autorise {sub.plan.max_active_members} membres actifs.",
            {"limit": sub.plan.max_active_members, "current": current},
        )


def usage(org):
    sub = active_subscription(org)
    last = Subscription.objects.select_related("plan").filter(organization=org).order_by("-ends_at").first()
    return {
        "active": sub is not None,
        "subscription": sub,
        "last": last,
        "published_offers": published_offer_count(org),
        "active_members": active_member_count(org),
    }


@transaction.atomic
def create_plan_request(*, org, plan, user, keep_offer_ids=None, keep_membership_ids=None):
    from apps.catalog.models import SellerOffer

    if not plan.is_active or plan.is_trial:
        raise invalid("PLAN_UNAVAILABLE", "Formule indisponible.")
    if PlanRequest.objects.filter(organization=org, status=PlanRequest.Status.PENDING).exists():
        raise conflict("REQUEST_PENDING", "Une demande est déjà en attente.")
    published = list(
        SellerOffer.objects.filter(seller=org, is_published=True, archived_at__isnull=True).values_list(
            "id", flat=True
        )
    )
    members = list(
        Membership.objects.filter(organization=org, status=Membership.Status.ACTIVE).values_list("id", "role")
    )
    keep_offer_ids = [str(i) for i in (keep_offer_ids or [])]
    keep_membership_ids = [int(i) for i in (keep_membership_ids or [])]
    # Downgrade: owner must pick what stays within the new limits.
    if len(published) > plan.max_published_offers:
        if not keep_offer_ids or len(keep_offer_ids) > plan.max_published_offers:
            raise invalid(
                "SELECTION_REQUIRED",
                f"Sélectionnez au plus {plan.max_published_offers} offres à maintenir.",
                {"limit": plan.max_published_offers, "current": len(published)},
            )
        if not set(keep_offer_ids) <= {str(i) for i in published}:
            raise invalid("INVALID_SELECTION", "Sélection d'offres invalide.")
    else:
        keep_offer_ids = []
    if len(members) > plan.max_active_members:
        owner_ids = {m for m, role in members if role == Membership.Role.OWNER}
        chosen = set(keep_membership_ids) | owner_ids
        if len(chosen) > plan.max_active_members or not set(keep_membership_ids) <= {m for m, _ in members}:
            raise invalid(
                "SELECTION_REQUIRED",
                f"Sélectionnez au plus {plan.max_active_members} membres (propriétaires inclus).",
                {"limit": plan.max_active_members, "current": len(members)},
            )
        keep_membership_ids = sorted(chosen)
    else:
        keep_membership_ids = []
    req = PlanRequest.objects.create(
        organization=org,
        plan=plan,
        requested_by=user,
        keep_offer_ids=keep_offer_ids,
        keep_membership_ids=keep_membership_ids,
    )
    enqueue("PLAN_REQUESTED", f"plan_request:{req.id}", organization_id=str(org.id), plan=plan.name)
    return req


@transaction.atomic
def activate_plan_request(*, request_id, admin, paid_at, method, reference=""):
    from apps.catalog.models import SellerOffer

    req = PlanRequest.objects.select_for_update().select_related("plan", "organization").get(pk=request_id)
    if req.status != PlanRequest.Status.PENDING:
        raise conflict("REQUEST_NOT_PENDING", "Cette demande a déjà été traitée.")
    org = lock_org(req.organization_id)
    plan = req.plan
    now = timezone.now()
    current = (
        Subscription.objects.select_for_update()
        .filter(organization=org, status=Subscription.Status.ACTIVE)
        .first()
    )
    start = now
    if current:
        current.status = Subscription.Status.SUPERSEDED
        current.ends_at = min(current.ends_at, now)
        current.save(update_fields=["status", "ends_at"])
    sub = Subscription.objects.create(
        organization=org,
        plan=plan,
        starts_at=start,
        ends_at=start + timedelta(days=plan.duration_days),
        activated_by=admin,
    )
    if plan.monthly_price_millimes > 0:
        number = receipt_number(now)
        SubscriptionReceipt.objects.create(
            number=number,
            subscription=sub,
            amount_millimes=plan.monthly_price_millimes,
            paid_at=paid_at or now,
            method=method or "VIREMENT",
            reference=reference,
            recorded_by=admin,
        )
    if req.keep_offer_ids:
        SellerOffer.objects.filter(seller=org, is_published=True).exclude(id__in=req.keep_offer_ids).update(
            is_published=False
        )
    if req.keep_membership_ids:
        Membership.objects.filter(organization=org, status=Membership.Status.ACTIVE).exclude(
            id__in=req.keep_membership_ids
        ).update(status=Membership.Status.SUSPENDED_BY_PLAN)
    else:
        # Upgrade: members suspended by an earlier downgrade come back within the new limit.
        suspended = list(
            Membership.objects.filter(organization=org, status=Membership.Status.SUSPENDED_BY_PLAN).order_by(
                "created_at"
            )
        )
        room = plan.max_active_members - active_member_count(org)
        for m in suspended[: max(0, room)]:
            m.status = Membership.Status.ACTIVE
            m.save(update_fields=["status"])
    req.status = PlanRequest.Status.ACTIVATED
    req.decided_by = admin
    req.decided_at = now
    req.save()
    audit(admin, "PLAN_ACTIVATED", req, organization=org, plan=plan.code, subscription=str(sub.id))
    enqueue("PLAN_ACTIVATED", f"plan_activated:{sub.id}", organization_id=str(org.id), plan=plan.name)
    return sub


@transaction.atomic
def renew_subscription(*, org, plan, admin, paid_at=None, method="ESPECES", reference=""):
    """Manual renewal by the platform admin (no automatic debit).

    The new period starts now and ends after the remaining time of the current period
    plus the plan duration; the current row is kept as history (SUPERSEDED)."""
    now = timezone.now()
    org = lock_org(org.id)
    current = (
        Subscription.objects.select_for_update()
        .filter(organization=org, status=Subscription.Status.ACTIVE)
        .first()
    )
    base_end = now
    if current:
        if current.ends_at > now:
            base_end = current.ends_at
            current.status = Subscription.Status.SUPERSEDED
            current.ends_at = now
        else:
            current.status = Subscription.Status.EXPIRED
        current.save(update_fields=["status", "ends_at"])
    sub = Subscription.objects.create(
        organization=org,
        plan=plan,
        starts_at=now,
        ends_at=base_end + timedelta(days=plan.duration_days),
        activated_by=admin,
    )
    if plan.monthly_price_millimes > 0:
        SubscriptionReceipt.objects.create(
            number=receipt_number(now),
            subscription=sub,
            amount_millimes=plan.monthly_price_millimes,
            paid_at=paid_at or now,
            method=method,
            reference=reference,
            recorded_by=admin,
        )
    audit(admin, "SUBSCRIPTION_RENEWED", sub, organization=org, plan=plan.code)
    enqueue("PLAN_ACTIVATED", f"plan_activated:{sub.id}", organization_id=str(org.id), plan=plan.name)
    return sub


def expire_and_remind(now=None, batch=200):
    """Idempotent periodic task: mark expired subscriptions, send J-7 and J-1 reminders."""
    now = now or timezone.now()
    expired = 0
    with transaction.atomic():
        for sub in (
            Subscription.objects.select_for_update(skip_locked=True)
            .filter(status=Subscription.Status.ACTIVE, ends_at__lte=now)
            .order_by("ends_at")[:batch]
        ):
            sub.status = Subscription.Status.EXPIRED
            sub.save(update_fields=["status"])
            enqueue("SUBSCRIPTION_EXPIRED", f"sub_expired:{sub.id}", organization_id=str(sub.organization_id))
            expired += 1
    reminders = 0
    for days, flag in ((7, "reminder_7_sent"), (1, "reminder_1_sent")):
        with transaction.atomic():
            qs = Subscription.objects.select_for_update(skip_locked=True).filter(
                status=Subscription.Status.ACTIVE,
                ends_at__gt=now,
                ends_at__lte=now + timedelta(days=days),
                **{flag: False},
            )[:batch]
            for sub in qs:
                setattr(sub, flag, True)
                sub.save(update_fields=[flag])
                enqueue(
                    "SUBSCRIPTION_REMINDER",
                    f"sub_reminder:{sub.id}:{days}",
                    organization_id=str(sub.organization_id),
                    days=days,
                    ends_at=sub.ends_at.isoformat(),
                )
                reminders += 1
    return {"expired": expired, "reminders": reminders}
