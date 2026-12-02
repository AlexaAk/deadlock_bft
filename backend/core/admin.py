from django.contrib import admin
from django.contrib.auth.admin import UserAdmin

from core.access import can_edit_catalog

from .models import (
    Allocation,
    AnnualApprovalChange,
    AnnualLimit,
    AnnualReserve,
    AppUser,
    Category,
    CostObservation,
    Department,
    Request,
    RequestComponent,
    RequestEvent,
    RequestItem,
    RequestStatus,
    Resource,
    ResourceBalance,
    ResourceHistory,
    ResourceOperation,
    Role,
    StateImport,
    Tariff,
    UserRole,
    VirtualMachine,
)


@admin.register(AnnualReserve)
class AnnualReserveAdmin(admin.ModelAdmin):
    list_display = ("year", "currency", "amount")
    list_filter = ("year", "currency")


class UserRoleInline(admin.TabularInline):
    model = UserRole
    extra = 1


@admin.register(AppUser)
class AppUserAdmin(UserAdmin):
    model = AppUser
    list_display = ("username", "display_name", "department", "is_staff", "is_active")
    list_filter = ("department", "is_staff", "is_superuser", "is_active")
    search_fields = ("username", "display_name", "email")
    ordering = ("display_name",)
    inlines = [UserRoleInline]
    fieldsets = (
        (None, {"fields": ("username", "password")}),
        ("Профиль", {"fields": ("display_name", "email", "department")}),
        (
            "Права",
            {
                "fields": (
                    "is_active",
                    "is_staff",
                    "is_superuser",
                    "groups",
                    "user_permissions",
                )
            },
        ),
        ("Даты", {"fields": ("last_login", "date_joined")}),
    )
    add_fieldsets = (
        (
            None,
            {
                "classes": ("wide",),
                "fields": (
                    "username",
                    "display_name",
                    "department",
                    "password1",
                    "password2",
                ),
            },
        ),
    )


@admin.register(Department)
class DepartmentAdmin(admin.ModelAdmin):
    list_display = ("name",)
    search_fields = ("name",)


@admin.register(Role)
class RoleAdmin(admin.ModelAdmin):
    list_display = ("code", "name")
    search_fields = ("code", "name")


@admin.register(ResourceHistory)
class ResourceHistoryAdmin(admin.ModelAdmin):
    list_display = ("department", "resource", "year", "quantity")
    list_filter = ("year", "department")


@admin.register(UserRole)
class UserRoleAdmin(admin.ModelAdmin):
    list_display = ("user", "role")
    list_filter = ("role",)
    search_fields = ("user__username", "user__display_name", "role__code")


class CatalogAdmin(admin.ModelAdmin):
    def has_add_permission(self, request):
        return can_edit_catalog(request.user) and super().has_add_permission(request)

    def has_change_permission(self, request, obj=None):
        return can_edit_catalog(request.user) and super().has_change_permission(
            request, obj
        )

    def has_delete_permission(self, request, obj=None):
        return can_edit_catalog(request.user) and super().has_delete_permission(
            request, obj
        )


@admin.register(Category)
class CategoryAdmin(CatalogAdmin):
    list_display = ("code", "name")
    search_fields = ("code", "name")


@admin.register(Resource)
class ResourceAdmin(CatalogAdmin):
    list_display = (
        "name",
        "category",
        "unit",
        "cost_method",
        "check_free_balance",
        "release_allowed",
        "is_active",
    )
    list_filter = ("category", "cost_method", "check_free_balance", "release_allowed")
    search_fields = ("name", "category__code", "category__name")


@admin.register(Tariff)
class TariffAdmin(CatalogAdmin):
    list_display = (
        "resource",
        "rate",
        "currency",
        "billing_period",
        "valid_from",
        "valid_to",
    )
    list_filter = ("currency", "billing_period")
    search_fields = ("resource__name", "source_ref")


@admin.register(StateImport)
class StateImportAdmin(admin.ModelAdmin):
    list_display = (
        "source_batch_key",
        "source_ref",
        "snapshot_at",
        "covered_through_seq",
        "loaded_at",
    )
    search_fields = ("source_batch_key", "source_ref")


@admin.register(AnnualLimit)
class AnnualLimitAdmin(admin.ModelAdmin):
    list_display = ("department", "resource", "year", "approved_qty")
    list_filter = ("year", "department")
    search_fields = ("department__name", "resource__name")


@admin.register(Allocation)
class AllocationAdmin(admin.ModelAdmin):
    list_display = ("department", "resource", "quantity", "state_import")
    list_filter = ("department",)
    search_fields = ("department__name", "resource__name")


@admin.register(ResourceBalance)
class ResourceBalanceAdmin(admin.ModelAdmin):
    list_display = ("resource", "quantity", "state_import")
    search_fields = ("resource__name",)


class RequestComponentInline(admin.TabularInline):
    model = RequestComponent
    extra = 0
    show_change_link = True


@admin.register(RequestItem)
class RequestItemAdmin(admin.ModelAdmin):
    list_display = ("request", "category", "status")
    list_filter = ("status", "category")
    search_fields = ("request__department__name", "category__code", "reason")
    inlines = [RequestComponentInline]


class RequestItemInline(admin.TabularInline):
    model = RequestItem
    extra = 0
    show_change_link = True


class ReadOnlyAdmin:
    def has_add_permission(self, request, obj=None):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(VirtualMachine)
class VirtualMachineAdmin(ReadOnlyAdmin, admin.ModelAdmin):
    list_display = ("name", "department", "vcpu", "ram", "hdd")
    list_filter = ("department",)
    search_fields = ("name",)


class RequestEventInline(ReadOnlyAdmin, admin.TabularInline):
    model = RequestEvent
    extra = 0
    show_change_link = True


@admin.register(Request)
class RequestAdmin(admin.ModelAdmin):
    readonly_fields = ("status", "version")
    list_display = (
        "id",
        "department",
        "author",
        "kind",
        "year",
        "status",
        "reviewer",
        "approver",
        "executor",
        "created_at",
    )
    list_filter = ("status", "kind", "year", "department")
    search_fields = ("department__name", "author__display_name", "contact")
    inlines = [RequestItemInline, RequestEventInline]

    def get_readonly_fields(self, request, obj=None):
        fields = self.readonly_fields
        if obj and obj.version:
            fields = (*fields, "department", "author", "kind", "year", "contact")
        if not request.user.is_superuser:
            return (*fields, "reviewer", "approver", "executor")
        return fields

    def has_delete_permission(self, request, obj=None):
        return (
            obj is not None
            and obj.status == RequestStatus.DRAFT
            and obj.version == 0
            and super().has_delete_permission(request, obj)
        )


@admin.register(RequestComponent)
class RequestComponentAdmin(admin.ModelAdmin):
    list_display = (
        "item",
        "resource",
        "requested_qty",
        "approved_qty",
        "fulfillment_qty",
    )
    list_filter = ("resource__category", "quantity_basis")
    search_fields = ("item__request__department__name", "resource__name")


@admin.register(RequestEvent)
class RequestEventAdmin(ReadOnlyAdmin, admin.ModelAdmin):
    list_display = ("request", "item", "actor", "action", "occurred_at")
    list_filter = ("action",)
    search_fields = ("request__department__name", "actor__display_name", "comment")


@admin.register(AnnualApprovalChange)
class AnnualApprovalChangeAdmin(admin.ModelAdmin):
    list_display = (
        "annual_limit",
        "component",
        "decision_event",
        "qty_before",
        "qty_after",
    )
    search_fields = (
        "annual_limit__department__name",
        "component__resource__name",
        "decision_event__comment",
    )


@admin.register(ResourceOperation)
class ResourceOperationAdmin(admin.ModelAdmin):
    list_display = ("component", "kind", "quantity", "actor", "occurred_at")
    list_filter = ("kind",)
    search_fields = (
        "component__resource__name",
        "execution_key",
        "actor__display_name",
    )


@admin.register(CostObservation)
class CostObservationAdmin(admin.ModelAdmin):
    list_display = ("department", "category", "amount", "currency", "reporting_period")
    list_filter = ("reporting_period", "department", "category")
    search_fields = ("department__name", "category__code", "source_ref")


admin.site.site_header = "БФТ — планирование потребностей"
admin.site.site_title = "БФТ"
