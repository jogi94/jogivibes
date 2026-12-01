from django import template

from apps.core.navigation import get_menu as build_menu


register = template.Library()


@register.simple_tag(takes_context=True)
def get_menu(context, menu_name):
    return build_menu(context["request"].user, menu_name)
