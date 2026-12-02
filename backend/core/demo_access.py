"""Minimal subject-admin grants for existing workspace roles."""
from django.contrib.auth.models import Permission
from core.models import AppUser


def sync_demo_admin_permissions():
    editable = {"category", "resource", "tariff", "department", "stateimport", "allocation", "resourcebalance", "annualreserve", "resourcehistory"}
    excluded = {"appuser", "role", "userrole"}
    permissions = [p for p in Permission.objects.filter(content_type__app_label="core").select_related("content_type") if p.content_type.model not in excluded and (p.codename.startswith("view_") or (p.content_type.model in editable and p.codename.startswith(("add_", "change_"))))]
    for user in AppUser.objects.filter(is_active=True, roles__code__in=("dit", "it_director")).distinct():
        if not user.is_staff:
            user.is_staff = True
            user.save(update_fields=["is_staff"])
        user.user_permissions.add(*permissions)
