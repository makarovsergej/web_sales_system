import secrets

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.contrib.auth.models import User,Group
from django.db import transaction
from desk.models import Client,Product, Order
from desk.services import MANAGER,STORE,ADMIN,save_order,transition

class Command(BaseCommand):
    help = "Добавить учебный набор при первом запуске"

    def add_arguments(self, parser):
        parser.add_argument(
            "--random-passwords", action="store_true",
            help="Сгенерировать и вывести пароли только для новых пользователей",
        )

    @transaction.atomic
    def handle(self, *args, **options):
        random_passwords = options["random_passwords"]
        if settings.SALES_HOST and not random_passwords:
            raise CommandError("На сервере используйте demo --random-passwords")
        credentials = []
        for login,role in [("manager",MANAGER),("manager2",MANAGER),("store",STORE),("admin",ADMIN)]:
            group,_=Group.objects.get_or_create(name=role)
            if not User.objects.filter(username=login).exists():
                password = secrets.token_urlsafe(24) if random_passwords else "DemoSales-2026"
                user=User.objects.create_user(login,password=password)
                user.groups.add(group)
                if random_passwords:
                    credentials.append(f"{login} {password}")
        products=[
            ("Бумага А4","уп.",10000,10),("Папка архивная","шт.",4050,2),
            ("Карандаш","шт.",1800,40),("Блокнот","шт.",9500,18),("Конверты","уп.",7200,20),
            ("Скобы","уп.",3400,12),("Маркер","шт.",5600,25),("Разделители","уп.",6500,8),
            ("Ластик","шт.",1200,35),("Зажимы","уп.",4400,16)]
        for name,unit,price,stock in products:
            Product.objects.get_or_create(name=name,defaults=dict(unit=unit,price=price,stock=stock))
        clients=[]
        for i,name in enumerate(["Атлас","Берег","Грань","Дельта","Индекс","Контур","Линия","Модуль","Ритм","Форма"],1):
            c,_=Client.objects.get_or_create(name="Учебный клиент «"+name+"»",defaults={"email":f"client{i}@example.test"})
            clients.append(c)
        if not Order.objects.exists():
            m=User.objects.get(username="manager")
            for idx,qty in enumerate((7,5,3,2)):
                p=Product.objects.get(name=products[0 if idx<2 else idx][0])
                o=save_order(m,clients[idx],{p.pk:qty})
                if idx>=2:
                    o=transition(m,o.pk,"confirm",o.version)
                    if idx==3: transition(m,o.pk,"queue",o.version)
        for line in credentials:
            self.stdout.write(line)
        if not random_passwords:
            self.stdout.write("Учебные записи готовы.")
