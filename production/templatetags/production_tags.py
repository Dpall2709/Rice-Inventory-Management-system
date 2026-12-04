from django import template

from production.services.export import cell_text

register = template.Library()


@register.simple_tag
def report_cell(row, field, kind):
    """One cell of a production report table, formatted by its kind."""
    if not row or field not in row:
        return ""
    return cell_text(row.get(field), kind)
