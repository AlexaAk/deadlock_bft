from django import template

register = template.Library()


@register.filter
def annual_resource_name(value):
    """Hide a seed-only label without changing the catalog or user text."""
    return str(value or "").removeprefix("Демо: ")
