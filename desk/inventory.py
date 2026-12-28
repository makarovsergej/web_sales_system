"""Доступность товара на момент одного запроса к базе."""
from django.db.models import F, Q, Sum

from .models import Product
from .services import ACTIVE


def available_products():
    reserved_quantity = Sum(
        "item__qty",
        filter=Q(item__order__state__in=ACTIVE),
        default=0,
    )
    return Product.objects.annotate(held=reserved_quantity).annotate(
        free=F("stock") - F("held")
    )
