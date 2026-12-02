from django import template

from core.display_numbers import grouped_number

register = template.Library()
register.filter("ru_number", grouped_number)
