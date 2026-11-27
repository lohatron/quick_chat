from django import template
from webapp.rendering import render_assistant_markdown

register = template.Library()


@register.filter(name="assistant_markdown")
def assistant_markdown(value):
    return render_assistant_markdown(value)
