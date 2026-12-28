from django import template
from desk.views import money
register = template.Library()
register.filter("rub",money)
