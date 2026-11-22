import re

from django import template
from django.utils.html import conditional_escape
from django.utils.safestring import mark_safe

register = template.Library()

@register.filter
def mul(value, arg):
    """Multiplie deux nombres"""
    try:
        return float(value) * float(arg)
    except (ValueError, TypeError):
        return 0


@register.filter
def feature_html(value):
    """Affiche un avantage de plan : le texte est échappé, seul **gras** devient <strong>."""
    escaped = conditional_escape(value)
    return mark_safe(re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", str(escaped)))


@register.filter
def space_thousands(value):
    """6000 -> « 6 000 » (séparateur de milliers par espace, sans décimales)."""
    try:
        return f"{int(value):,}".replace(",", " ")
    except (ValueError, TypeError):
        return value
