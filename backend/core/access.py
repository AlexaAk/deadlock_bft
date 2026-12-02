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


def any_role(actor, *codes):
    return any(has_role(actor, code) for code in codes)


def can_create_request(actor):
    return any_role(actor, APPLICANT, DEPARTMENT_MANAGER, DIT)


def corporate_access(actor):
    return any_role(actor, DIT, IT_DIRECTOR)


def can_manage_employees(actor):
    return any_role(actor, APPLICANT, DEPARTMENT_MANAGER, DIT, IT_DIRECTOR)


def can_link_accounts(actor):
    return any_role(actor, DEPARTMENT_MANAGER, DIT, IT_DIRECTOR)


def can_edit_catalog(actor):
    return corporate_access(actor)


def can_edit_state(actor, department):
    return corporate_access(actor) or (
        has_role(actor, DEPARTMENT_MANAGER) and actor.department_id == department.pk
    )


def require_applicant(actor):
    if not can_create_request(actor):
        raise PermissionDenied


def visible_requests(actor):
    return workflow_visible_requests(actor)


def may_edit_request(actor, entry):
    return corporate_access(actor) or (
        has_role(actor, DEPARTMENT_MANAGER) and actor.department_id == entry.department_id
    ) or (has_role(actor, APPLICANT) and actor.pk == entry.author_id)


def workflow_visible_requests(actor):
    if corporate_access(actor):
        return Request.objects.all()
    if has_role(actor, DEPARTMENT_MANAGER):
        return Request.objects.filter(department_id=actor.department_id)
    if has_role(actor, APPLICANT):
        return Request.objects.filter(author_id=actor.pk, department_id=actor.department_id)
    raise PermissionDenied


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


def can_act_for_author(actor, entry):
    return is_administrator(actor) or has_role(actor, DIT) or (
        has_role(actor, DEPARTMENT_MANAGER) and actor.department_id == entry.department_id
    ) or (has_role(actor, APPLICANT) and actor.pk == entry.author_id)
