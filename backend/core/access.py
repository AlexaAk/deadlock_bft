from django.core.exceptions import PermissionDenied

from core.models import Request

APPLICANT = "applicant"
DIT = "dit"


def has_role(actor, code):
    return (
        actor.is_authenticated
        and actor.is_active
        and actor.roles.filter(code=code).exists()
    )


def require_applicant(actor):
    if not has_role(actor, APPLICANT):
        raise PermissionDenied


def visible_requests(actor):
    require_applicant(actor)
    return Request.objects.filter(department_id=actor.department_id)
