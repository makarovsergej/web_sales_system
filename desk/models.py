from django.db import models
from django.contrib.auth.models import User

class Client(models.Model):
    name = models.CharField(max_length=100, unique=True)
    phone = models.CharField(max_length=30, blank=True)
    email = models.EmailField(blank=True)
    def __str__(self):
        return self.name

class Product(models.Model):
    name = models.CharField(max_length=100, unique=True)
    unit = models.CharField(max_length=15)
    price = models.PositiveIntegerField()  # копейки
    stock = models.PositiveIntegerField()
    revision = models.PositiveIntegerField(default=1)
    def __str__(self):
        return self.name

class Order(models.Model):
    class State(models.TextChoices):
        NEW = "new", "Новый"
        REVIEW = "review", "Уточнение"
        HELD = "held", "Подтверждён"
        QUEUED = "queued", "Передан на склад"
        SHIPPED = "shipped", "Отгружен"
        CANCELLED = "cancelled", "Отменён"
    client = models.ForeignKey(Client, on_delete=models.PROTECT)
    state = models.CharField(max_length=12, choices=State, default=State.NEW, db_index=True)
    created = models.DateTimeField(auto_now_add=True)
    version = models.PositiveIntegerField(default=1)
    @property
    def total(self):
        return sum(item.amount for item in self.items.all())

class Item(models.Model):
    order = models.ForeignKey(Order, on_delete=models.CASCADE, related_name="items")
    product = models.ForeignKey(Product, on_delete=models.PROTECT)
    qty = models.PositiveIntegerField()
    price = models.PositiveIntegerField()
    class Meta:
        constraints = [models.UniqueConstraint(fields=["order", "product"], name="one_product_line"),
                       models.CheckConstraint(condition=models.Q(qty__gt=0), name="positive_quantity")]
    @property
    def amount(self):
        return self.qty * self.price

class Event(models.Model):
    order = models.ForeignKey(Order, on_delete=models.CASCADE, related_name="events")
    actor = models.ForeignKey(User, on_delete=models.PROTECT)
    previous = models.CharField(max_length=12, choices=Order.State, blank=True)
    current = models.CharField(max_length=12, choices=Order.State)
    at = models.DateTimeField(auto_now_add=True)
    reason = models.TextField()

    class Meta:
        ordering = ["at", "pk"]
