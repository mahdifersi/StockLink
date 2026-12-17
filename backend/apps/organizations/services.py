import secrets
from datetime import timedelta

from django.conf import settings
from django.db import IntegrityError, transaction
from django.utils import timezone

from apps.accounts.models import User, hash_token
from apps.audit.models import audit
from apps.common.errors import conflict, forbidden, invalid, not_found
from apps.common.geo import GOVERNORATE_CODES, PhoneFormatError, normalize_tn_phone
from apps.messaging.models import enqueue
from apps.organizations.models import ROLES_BY_KIND, Invitation, Membership, Organization
from apps.subscriptions import services as subs

REQUIRED_FIELDS = ["legal_name", "phone", "governorate", "city", "address_line", "business_id"]
EDITABLE_STATUSES = {Organization.Status.DRAFT, Organization.Status.REJECTED}


def missing_fields(org):
    missing = [f for f in REQUIRED_FIELDS if not getattr(org, f)]
    if org.kind == Organization.Kind.WHOLESALER and not org.documents.exists():
        missing.append("document")
    return missing


def clean_profile(data):
    cleaned, errors = {}, {}
    for field in ("legal_name", "display_name", "city", "address_line", "business_id"):
        if field in data:
            cleaned[field] = (data.get(field) or "").strip()
    if "phone" in data:
        try:
            cleaned["phone"] = normalize_tn_phone(data.get("phone") or "")
        except PhoneFormatError:
            errors["phone"] = ["INVALID_TN_PHONE"]
    if "governorate" in data:
        if data["governorate"] not in GOVERNORATE_CODES:
            errors["governorate"] = ["INVALID_GOVERNORATE"]
        else:
            cleaned["governorate"] = data["governorate"]
    if "business_id" in cleaned and cleaned["business_id"] and len(cleaned["business_id"]) < 5:
        errors["business_id"] = ["TOO_SHORT"]
    if errors:
        raise invalid("VALIDATION_ERROR", "Certaines valeurs sont invalides.", {"fields": errors})
    return cleaned


@transaction.atomic
def update_registration(org, data, actor):
    org = Organization.objects.select_for_update().get(pk=org.pk)
    if org.status not in EDITABLE_STATUSES:
        raise conflict("NOT_EDITABLE", "Le dossier ne peut plus être modifié dans cet état.")
    for k, v in clean_profile(data).items():
        setattr(org, k, v)
    if not org.display_name:
        org.display_name = org.legal_name
    org.version += 1
    org.save()
    return org


@transaction.atomic
def submit_for_review(org, actor):
    org = Organization.objects.select_for_update().get(pk=org.pk)
    if org.status not in EDITABLE_STATUSES:
        raise conflict("NOT_SUBMITTABLE", "Le dossier a déjà été soumis.")
    if not actor.email_verified_at:
        raise conflict("EMAIL_NOT_VERIFIED", "Vérifiez votre adresse email avant de soumettre le dossier.")
    missing = missing_fields(org)
    if missing:
        raise invalid("INCOMPLETE", "Le dossier est incomplet.", {"missing": missing})
    org.status = Organization.Status.PENDING_REVIEW
    org.submitted_at = timezone.now()
    org.version += 1
    org.save()
    audit(actor, "ORG_SUBMITTED", org, organization=org)
    enqueue("ORG_SUBMITTED", f"org_submitted:{org.id}:{org.version}", organization_id=str(org.id))
    return org


REVIEW_TRANSITIONS = {
    "APPROVE": ({Organization.Status.PENDING_REVIEW}, Organization.Status.APPROVED),
    "REJECT": ({Organization.Status.PENDING_REVIEW}, Organization.Status.REJECTED),
    "SUSPEND": ({Organization.Status.APPROVED}, Organization.Status.SUSPENDED),
    "REINSTATE": ({Organization.Status.SUSPENDED}, Organization.Status.APPROVED),
}


@transaction.atomic
def review(org_id, *, admin, decision, public_reason="", internal_note=""):
    if not admin.is_platform_admin:
        raise forbidden()
    if decision not in REVIEW_TRANSITIONS:
        raise invalid("INVALID_DECISION", "Décision invalide.")
    org = Organization.objects.select_for_update().filter(pk=org_id).first()
    if not org:
        raise not_found()
    allowed, target = REVIEW_TRANSITIONS[decision]
    if org.status not in allowed:
        raise conflict(
            "INVALID_STATE", "Cette décision n'est pas possible dans l'état actuel.", {"status": org.status}
        )
    if decision in ("REJECT", "SUSPEND") and not public_reason.strip():
        raise invalid("REASON_REQUIRED", "Un motif communicable est obligatoire.")
    previous = org.status
    org.status = target
    org.public_reason = public_reason.strip() if decision in ("REJECT", "SUSPEND") else ""
    if target == Organization.Status.APPROVED and not org.approved_at:
        org.approved_at = timezone.now()
    org.version += 1
    org.save()
    if decision == "APPROVE":
        subs.start_trial_if_eligible(org, admin)
    audit(
        admin,
        f"ORG_{decision}",
        org,
        organization=org,
        public_reason=public_reason,
        internal_note=internal_note,
        previous=previous,
        new=target,
    )
    enqueue(
        "ORG_REVIEWED",
        f"org_reviewed:{org.id}:{org.version}",
        organization_id=str(org.id),
        decision=decision,
        public_reason=org.public_reason,
    )
    return org


def _owner_count(org):
    return Membership.objects.filter(
        organization=org, role=Membership.Role.OWNER, status=Membership.Status.ACTIVE
    ).count()


@transaction.atomic
def invite(org, *, email, role, actor):
    email = email.strip().lower()
    if role not in ROLES_BY_KIND[org.kind] or role == Membership.Role.OWNER:
        raise invalid("INVALID_ROLE", "Rôle invalide pour ce type d'entreprise.")
    if Membership.objects.filter(
        organization=org, user__email=email, status=Membership.Status.ACTIVE
    ).exists():
        raise conflict("ALREADY_MEMBER", "Cette personne est déjà membre.")
    org = subs.lock_org(org.id)
    subs.require_member_quota(org)
    Invitation.objects.filter(organization=org, email=email, status=Invitation.Status.PENDING).update(
        status=Invitation.Status.REVOKED
    )
    raw = secrets.token_urlsafe(32)
    inv = Invitation.objects.create(
        organization=org,
        email=email,
        role=role,
        token_hash=hash_token(raw),
        invited_by=actor,
        expires_at=timezone.now() + timedelta(days=settings.STOCKLINK["INVITATION_TTL_DAYS"]),
    )
    audit(actor, "INVITATION_SENT", inv, organization=org, email=email, role=role)
    enqueue(
        "INVITATION",
        f"invitation:{inv.id}",
        invitation_id=str(inv.id),
        email=email,
        organization_name=str(org),
        link=f"{settings.FRONTEND_URL}/invitation?token={raw}",
        sensitive=True,
    )
    return inv, raw


def lookup_invitation(raw):
    inv = Invitation.objects.select_related("organization").filter(token_hash=hash_token(raw or "")).first()
    if not inv or inv.status != Invitation.Status.PENDING or inv.expires_at <= timezone.now():
        raise invalid("INVITATION_INVALID", "Invitation invalide, expirée ou déjà utilisée.")
    return inv


@transaction.atomic
def accept_invitation(raw, *, user=None, password=None, first_name="", last_name=""):
    inv = Invitation.objects.select_for_update().filter(token_hash=hash_token(raw or "")).first()
    if not inv or inv.status != Invitation.Status.PENDING or inv.expires_at <= timezone.now():
        raise invalid("INVITATION_INVALID", "Invitation invalide, expirée ou déjà utilisée.")
    if user is not None and user.is_authenticated:
        if user.email.lower() != inv.email:
            raise forbidden(
                "Cette invitation est destinée à une autre adresse email.", code="INVITATION_EMAIL_MISMATCH"
            )
    else:
        user = User.objects.filter(email=inv.email).first()
        if user is not None:
            raise conflict(
                "LOGIN_REQUIRED", "Un compte existe pour cet email : connectez-vous pour accepter."
            )
        from django.contrib.auth.password_validation import validate_password
        from django.core.exceptions import ValidationError

        try:
            validate_password(password or "")
        except ValidationError as exc:
            raise invalid(
                "WEAK_PASSWORD", "Mot de passe trop faible.", {"fields": {"password": exc.messages}}
            )
        user = User.objects.create_user(
            email=inv.email,
            password=password,
            first_name=first_name,
            last_name=last_name,
            email_verified_at=timezone.now(),  # proven by the invitation link
        )
    # Quota checked under the organization lock: two acceptances for the last seat → one wins (T26).
    org = subs.lock_org(inv.organization_id)
    subs.require_member_quota(org)
    existing = Membership.objects.filter(user=user, organization=org).first()
    if existing:
        if existing.status == Membership.Status.ACTIVE:
            raise conflict("ALREADY_MEMBER", "Vous êtes déjà membre de cette entreprise.")
        existing.status = Membership.Status.ACTIVE
        existing.role = inv.role
        existing.revoked_at = None
        existing.save()
        membership = existing
    else:
        try:
            with transaction.atomic():
                membership = Membership.objects.create(user=user, organization=org, role=inv.role)
        except IntegrityError:
            raise conflict("ALREADY_MEMBER", "Vous êtes déjà membre de cette entreprise.")
    inv.status = Invitation.Status.ACCEPTED
    inv.accepted_at = timezone.now()
    inv.save()
    audit(user, "INVITATION_ACCEPTED", inv, organization=org)
    return user, membership


@transaction.atomic
def revoke_invitation(org, inv_id, actor):
    inv = Invitation.objects.select_for_update().filter(organization=org, pk=inv_id).first()
    if not inv:
        raise not_found()
    if inv.status != Invitation.Status.PENDING:
        raise conflict("INVALID_STATE", "Invitation déjà traitée.")
    inv.status = Invitation.Status.REVOKED
    inv.save()
    audit(actor, "INVITATION_REVOKED", inv, organization=org)
    return inv


@transaction.atomic
def revoke_member(org, membership_id, actor):
    subs.lock_org(org.id)
    m = Membership.objects.select_for_update().filter(organization=org, pk=membership_id).first()
    if not m:
        raise not_found()
    if m.status != Membership.Status.ACTIVE:
        raise conflict("INVALID_STATE", "Ce membre n'est plus actif.")
    if m.role == Membership.Role.OWNER and _owner_count(org) <= 1:
        raise conflict("LAST_OWNER", "Impossible de retirer le dernier propriétaire.")
    m.status = Membership.Status.REVOKED
    m.revoked_at = timezone.now()
    m.save()
    audit(actor, "MEMBER_REVOKED", m, organization=org, user=m.user_id)
    return m


@transaction.atomic
def change_role(org, membership_id, role, actor):
    subs.lock_org(org.id)
    m = Membership.objects.select_for_update().filter(organization=org, pk=membership_id).first()
    if not m or m.status != Membership.Status.ACTIVE:
        raise not_found()
    if role not in ROLES_BY_KIND[org.kind]:
        raise invalid("INVALID_ROLE", "Rôle invalide.")
    if m.role == Membership.Role.OWNER and role != Membership.Role.OWNER and _owner_count(org) <= 1:
        raise conflict("LAST_OWNER", "L'entreprise doit garder au moins un propriétaire.")
    previous = m.role
    m.role = role
    m.save()
    audit(actor, "MEMBER_ROLE_CHANGED", m, organization=org, previous=previous, new=role)
    return m


@transaction.atomic
def transfer_ownership(org, target_membership_id, actor, actor_membership):
    subs.lock_org(org.id)
    target = Membership.objects.select_for_update().filter(organization=org, pk=target_membership_id).first()
    if not target or target.status != Membership.Status.ACTIVE:
        raise not_found()
    if target.pk == actor_membership.pk:
        raise invalid("SAME_MEMBER", "Choisissez un autre membre.")
    target.role = Membership.Role.OWNER
    target.save()
    me = Membership.objects.select_for_update().get(pk=actor_membership.pk)
    me.role = Membership.Role.BUYER if org.kind == Organization.Kind.RETAILER else Membership.Role.SALES
    me.save()
    audit(actor, "OWNERSHIP_TRANSFERRED", org, organization=org, to_user=target.user_id)
    return target
