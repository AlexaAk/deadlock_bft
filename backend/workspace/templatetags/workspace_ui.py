from decimal import Decimal

from django import template

from core.access import (
    APPLICANT,
    can_create_request,
    corporate_access,
    can_manage_employees,
    DEPARTMENT_MANAGER,
    DIT,
    IT_DIRECTOR,
    is_administrator,
)
from core.demo_labels import demo_source_label

from workspace.demo import STATUS_TONES

register = template.Library()
register.filter("source_label", demo_source_label)


@register.filter
def short_unit(value):
    return "лиц." if value.casefold() == "лицензия" else value


@register.simple_tag
def workspace_access(actor):
    roles = (
        list(actor.roles.all()) if actor.is_authenticated and actor.is_active else []
    )
    codes = {role.code for role in roles}
    administrator = is_administrator(actor)
    names = [role.name for role in roles]
    if administrator:
        names.insert(0, "Администратор")
    return {
        "names": names,
        "administrator": administrator,
        "applicant": can_create_request(actor),
        "requests": administrator or bool(codes & {APPLICANT, DIT, IT_DIRECTOR, DEPARTMENT_MANAGER}),
        "employees": can_manage_employees(actor),
        "dit": administrator or DIT in codes,
        "summary": corporate_access(actor),
        "resources": bool(codes & {APPLICANT, DEPARTMENT_MANAGER, DIT, IT_DIRECTOR}) or administrator,
        "admin_access": corporate_access(actor) and actor.is_staff,
        "director": administrator or IT_DIRECTOR in codes,
    }


@register.filter
def money(value):
    if value is None:
        return "—"
    if isinstance(value, Decimal):
        value = float(value)
    formatted = f"{value:,.2f}".rstrip("0").rstrip(".")
    integer, _, decimals = formatted.partition(".")
    integer = integer.replace(",", " ")
    if decimals:
        return f"{integer},{decimals} ₽"
    return f"{integer} ₽"


@register.filter
def status_tone(value):
    return STATUS_TONES.get(value, "neutral")


@register.filter
def percent(value):
    return f"{value:g}%"


@register.filter
def ru_plural(value, forms):
    one, few, many = forms.split(",")
    number = abs(int(value))
    tail = number % 100
    if 11 <= tail <= 14:
        return many
    tail %= 10
    if tail == 1:
        return one
    if 2 <= tail <= 4:
        return few
    return many


@register.filter
def status_color(label):
    """One stable branded colour for both sector and legend, independent of order."""
    return {
        "Черновик": "#b3b3b3", "На проверке": "#052a77",
        "На доработке": "#9baed4", "На согласовании": "#496ba8",
        "Утверждена": "#eb1932", "В исполнении": "#8f1022",
        "Ожидает подтверждения": "#637ba6", "Закрыта": "#717680",
        "Отклонена": "#55101a", "Утратила актуальность": "#a4a7ae",
        "Отменена": "#a34f60",
    }.get(str(label), "#696969")
