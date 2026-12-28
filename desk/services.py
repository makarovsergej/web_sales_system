from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.db.models import Sum
from .models import Order, Item, Product, Event

S = Order.State
ACTIVE = (S.HELD, S.QUEUED)
MANAGER, STORE, ADMIN = "Менеджер", "Склад", "Администратор"
RULES = {
    "confirm": (MANAGER, (S.NEW, S.REVIEW), S.HELD, "Подтвердить"),
    "review": (MANAGER, (S.HELD,), S.REVIEW, "Вернуть на уточнение"),
    "queue": (MANAGER, (S.HELD,), S.QUEUED, "Передать на склад"),
    "cancel": (MANAGER, (S.NEW, S.REVIEW, S.HELD), S.CANCELLED, "Отменить заказ"),
    "ship": (STORE, (S.QUEUED,), S.SHIPPED, "Отгрузить"),
}

class Conflict(ValueError):
    pass

def role(user):
    return user.groups.values_list("name", flat=True).first() if user.is_authenticated else None

def require(user, *roles):
    if role(user) not in roles:
        raise PermissionDenied

def reserved(product_id):
    return Item.objects.filter(product_id=product_id, order__state__in=ACTIVE).aggregate(q=Sum("qty"))["q"] or 0

def remember(order, actor, previous, reason):
    Event.objects.create(order=order, actor=actor, previous=previous, current=order.state, reason=reason)

def check_version(order, expected):
    if str(order.version) != str(expected):
        raise Conflict("Карточка изменилась. Сверьте её с текущей версией.")

@transaction.atomic
def save_order(actor, client, quantities, order_id=None, expected=None):
    require(actor, MANAGER)
    if not client or not quantities or any(not 1 <= q <= 1000000 for q in quantities.values()):
        raise ValueError("Укажите клиента и положительное количество хотя бы одного товара.")
    products = list(Product.objects.filter(pk__in=quantities).order_by("pk"))
    if len(products) != len(quantities):
        raise ValueError("Один из товаров отсутствует в каталоге.")
    if order_id:
        order = Order.objects.get(pk=order_id)
        check_version(order, expected)
        if order.state not in (S.NEW, S.REVIEW):
            raise Conflict("Состав уже зафиксирован.")
        old_prices = dict(order.items.values_list("product_id", "price"))
        order.client = client
        order.version += 1
        order.save()
        order.items.all().delete()
        previous, reason = order.state, "Согласован состав"
    else:
        order = Order.objects.create(client=client)
        old_prices, previous, reason = {}, "", "Заявка зарегистрирована"
    Item.objects.bulk_create([Item(order=order, product=p, qty=quantities[p.pk], price=old_prices.get(p.pk, p.price)) for p in products])
    remember(order, actor, previous, reason)
    return order

@transaction.atomic
def transition(actor, order_id, action, expected, reason=""):
    rule = RULES.get(action)
    if not rule:
        raise ValueError("Неизвестная операция.")
    owner, allowed, target, label = rule
    require(actor, owner)
    order = Order.objects.get(pk=order_id)
    if order.state not in allowed:
        raise Conflict("Операция недоступна в текущем состоянии.")
    check_version(order, expected)
    if action == "cancel" and not 1 <= len(reason.strip()) <= 400:
        raise ValueError("Укажите причину отмены длиной от 1 до 400 символов.")
    items = list(order.items.select_related("product").order_by("product_id"))
    if action == "confirm":
        shortages = []
        for item in items:
            free = item.product.stock - reserved(item.product_id)
            if item.qty > free:
                shortages.append(f"{item.product.name}: запрошено {item.qty}, доступно {free}")
        if shortages:
            target, reason = S.REVIEW, ". ".join(shortages)
    if action == "ship":
        for item in items:
            product = item.product
            product.stock -= item.qty
            product.revision += 1
            product.save(update_fields=["stock", "revision"])
    previous = order.state
    order.state, order.version = target, order.version + 1
    order.save(update_fields=["state", "version"])
    remember(order, actor, previous, reason.strip() or label)
    return order
