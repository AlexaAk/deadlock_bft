from django.core.exceptions import PermissionDenied
from django.db.models import Q

from core.models import Request, RequestKind, RequestStatus

APPLICANT = "applicant"
DIT = "dit"
IT_DIRECTOR = "it_director"
DEPARTMENT_MANAGER = "department_manager"
WORKSPACE_ROLES = {APPLICANT, DIT, IT_DIRECTOR, DEPARTMENT_MANAGER}


def is_administrator(actor):
    return actor.is_authenticated and actor.is_active and actor.is_superuser


def has_role(actor, code):
    return (
        actor.is_authenticated
        and actor.is_active
        and (
            (actor.is_superuser and code in WORKSPACE_ROLES)
            or actor.roles.filter(code=code).exists()
        )
    )


def require_applicant(actor):
    if not has_role(actor, APPLICANT):
        raise PermissionDenied


def visible_requests(actor):
    require_applicant(actor)
    if is_administrator(actor):
        return Request.objects.all()
    return Request.objects.filter(department_id=actor.department_id)


def may_edit_request(actor, entry):
    return is_administrator(actor) or (
        entry.author_id == actor.pk and entry.department_id == actor.department_id
    )


def workflow_visible_requests(actor):
    if is_administrator(actor):
        return Request.objects.all()
    roles = (
        set(actor.roles.values_list("code", flat=True))
        if actor.is_authenticated and actor.is_active
        else set()
    )
    scope = Q(pk__in=())
    if APPLICANT in roles:
        scope |= Q(department_id=actor.department_id)
    if DIT in roles:
        scope |= ~Q(status=RequestStatus.DRAFT) & (
            Q(reviewer_id=actor.pk) | Q(executor_id=actor.pk)
        )
    if IT_DIRECTOR in roles:
        scope |= Q(approver_id=actor.pk) & ~Q(status=RequestStatus.DRAFT)
    if not roles.intersection({APPLICANT, DIT, IT_DIRECTOR}):
        raise PermissionDenied
    return Request.objects.filter(scope)


def director_annual_requests(actor):
    if not has_role(actor, IT_DIRECTOR):
        raise PermissionDenied
    return Request.objects.filter(kind=RequestKind.ANNUAL, version__gt=0).exclude(
        status=RequestStatus.DRAFT
    )


def viewable_request_details(actor):
    scope = workflow_visible_requests(actor)
    if has_role(actor, IT_DIRECTOR):
        scope |= director_annual_requests(actor)
    return scope
