from concurrent.futures import ThreadPoolExecutor
from io import StringIO
from threading import Barrier
from unittest.mock import patch
from django.contrib.auth.models import User,Group
from django.core.management import call_command, CommandError
from django.db import connections
from django.test import TestCase, TransactionTestCase, Client as Web, override_settings
from .models import Order,Client,Product,Event
from .services import MANAGER,STORE,ADMIN,S,reserved,transition,save_order


@override_settings(SALES_HOST="192.0.2.1")
class ServerDemoTests(TestCase):
    def test_server_rejects_shared_password(self):
        with self.assertRaises(CommandError):
            call_command("demo")
        self.assertFalse(User.objects.exists())

    def test_generated_credentials_work_and_are_not_repeated(self):
        first = StringIO()
        call_command("demo", "--random-passwords", stdout=first)
        credentials = dict(line.split() for line in first.getvalue().splitlines())
        self.assertEqual(set(credentials), {"manager", "manager2", "store", "admin"})
        self.assertEqual(len(set(credentials.values())), 4)
        second = StringIO()
        call_command("demo", "--random-passwords", stdout=second)
        self.assertEqual(second.getvalue(), "")
        for username, password in credentials.items():
            self.assertTrue(User.objects.get(username=username).check_password(password))
        self.assertEqual(Order.objects.count(), 4)


class SalesAcceptance(TransactionTestCase):
    def setUp(self):
        self.users={}
        for name,group in [("m",MANAGER),("n",MANAGER),("s",STORE),("a",ADMIN)]:
            user=User.objects.create_user(name)
            user.groups.add(Group.objects.get_or_create(name=group)[0])
            self.users[name]=user
        self.customer=Client.objects.create(name="Учебный клиент")
        self.p=Product.objects.create(name="Бумага",unit="уп.",price=10000,stock=10)
        self.f=Product.objects.create(name="Папки",unit="шт.",price=4050,stock=1)
    def order(self,q):
        return save_order(self.users["m"],self.customer,{self.p.pk:q})
    def web(self,user):
        web=Web()
        web.force_login(self.users[user])
        return web
    def step(self,o,action,usr="m",reason=""):
        return transition(self.users[usr],o.pk,action,o.version,reason)
    def test_input(self):
        web=self.web("m")
        for data in ({f"qty_{self.p.pk}":2},{"client":self.customer.pk,f"qty_{self.p.pk}":0},{"client":self.customer.pk}):
            self.assertEqual(web.post("/orders/new/",data).status_code,400)
        self.assertFalse(Order.objects.exists())
    def test_snapshot_and_lines(self):
        o=save_order(self.users["m"],self.customer,{self.p.pk:3,self.f.pk:2})
        self.assertEqual(o.total,38100)
        Product.objects.filter(pk=self.p.pk).update(price=12000)
        self.assertEqual(o.items.get(product=self.p).amount,30000)
        review=self.step(o,"confirm")
        self.assertEqual(review.state,S.REVIEW)
        self.assertEqual(reserved(self.p.pk),0)
        edited=save_order(self.users["m"],self.customer,{self.p.pk:3},o.pk,review.version)
        self.assertEqual(edited.total,30000)
    def test_cancel_and_release(self):
        o=self.step(self.order(7),"confirm")
        self.assertEqual(reserved(self.p.pk),7)
        with self.assertRaises(ValueError): self.step(o,"cancel")
        self.step(o,"cancel",reason="Отказ клиента")
        self.assertEqual(reserved(self.p.pk),0)
        self.assertTrue(o.events.filter(reason="Отказ клиента",current=S.CANCELLED).exists())
    def test_warehouse_and_retry(self):
        o=self.order(7)
        with self.assertRaises(ValueError): self.step(o,"ship","s")
        o=self.step(self.step(o,"confirm"),"queue")
        self.step(o,"ship","s")
        with self.assertRaises(ValueError): self.step(o,"ship","s")
        self.p.refresh_from_db()
        self.assertEqual((self.p.stock,reserved(self.p.pk)),(3,0))
        self.assertEqual(o.events.filter(current=S.SHIPPED).count(),1)
    def test_rollback(self):
        o=self.step(self.step(self.order(7),"confirm"),"queue")
        with patch("desk.services.remember",side_effect=RuntimeError("test")):
            with self.assertRaises(RuntimeError): self.step(o,"ship","s")
        o.refresh_from_db()
        self.p.refresh_from_db()
        self.assertEqual((o.state,self.p.stock,reserved(self.p.pk),o.events.count()),(S.QUEUED,10,7,3))
    def test_permissions(self):
        o=self.order(7)
        for key in ["s","a"]:
            web=self.web(key)
            self.assertEqual(web.post(f"/orders/{o.pk}/action/",{"action":"confirm","version":1}).status_code,403)
        self.assertEqual(self.web("s").get("/roles/").status_code,403)
        self.assertEqual(self.web("m").get(f"/stock/{self.p.pk}/").status_code,403)
        self.assertEqual(o.events.count(),1)
    def test_review_edit_and_reopen(self):
        o=self.step(self.order(7),"confirm")
        web=self.web("m")
        self.assertContains(web.get(f"/orders/{o.pk}/"),"Подтверждён")
        o=self.step(o,"review")
        self.assertEqual(reserved(self.p.pk),0)
        with self.assertRaises(ValueError):
            save_order(self.users["m"],self.customer,{self.p.pk:3},o.pk,o.version-1)
        o=save_order(self.users["m"],self.customer,{self.p.pk:3},o.pk,o.version)
        o=self.step(o,"confirm")
        self.assertEqual(reserved(self.p.pk),3)
    def test_search_filter_export(self):
        web=self.web("m")
        web.post("/clients/",{"name":"Учебная организация","email":"a@example.test"})
        self.assertContains(web.get("/clients/",{"q":"УЧЕБНАЯ"}),"Учебная организация")
        order = self.order(3)
        from django.utils.timezone import localdate
        selection = {"client": self.customer.pk, "state": "new", "day": localdate(order.created).isoformat()}
        self.assertContains(web.get("/", selection), f"№ {order.pk}")
        self.assertContains(web.get("/export/", selection), "300,00")
        self.assertNotContains(web.get("/export/", dict(selection, day="2000-01-01")), "300,00")
        self.assertContains(web.get("/export/",{"state":"new"}),"300,00")
        self.assertNotContains(web.get("/export/",{"state":"shipped"}),"300,00")
    def test_catalog_guard(self):
        self.step(self.order(7),"confirm")
        web=self.web("a")
        data={"name":"Бумага","unit":"уп.","stock":5,"cost":"120.00","revision":1}
        self.assertContains(web.post(f"/stock/{self.p.pk}/",data),"меньше действующего резерва")
        self.p.refresh_from_db()
        self.assertEqual(self.p.stock,10)
        data.update(unit="короб", stock=10)
        self.assertContains(web.post(f"/stock/{self.p.pk}/",data),"Единица уже используется")
    def test_two_sessions(self):
        orders=[self.order(q) for q in (7,5)]
        sessions=[self.web(k) for k in ("m","n")]
        gate=Barrier(2,timeout=10)
        def run(pair):
            o,web=pair
            try:
                self.assertEqual(web.get(f"/orders/{o.pk}/").status_code,200)
                gate.wait()
                return web.post(f"/orders/{o.pk}/action/",{"action":"confirm","version":o.version}).status_code
            finally:
                connections.close_all()
        with ThreadPoolExecutor(2) as pool:
            self.assertEqual(list(pool.map(run,zip(orders,sessions))),[302,302])
        self.assertCountEqual(Order.objects.values_list("state",flat=True),[S.HELD,S.REVIEW])
        self.assertIn(reserved(self.p.pk),(5,7))
        for order in orders:
            order.refresh_from_db()
            self.step(order, "cancel", reason="Независимый прогон")
        a, b = self.order(7), self.order(5)
        self.assertEqual(self.step(b, "confirm").state, S.HELD)
        self.assertEqual(self.step(a, "confirm").state, S.REVIEW)
        self.assertEqual(reserved(self.p.pk), 5)

    def test_exact_available_boundary(self):
        self.step(self.order(7), "confirm")
        for qty, target in [(2, S.HELD), (3, S.HELD), (4, S.REVIEW)]:
            with self.subTest(qty=qty):
                trial = self.step(self.order(qty), "confirm")
                self.assertEqual(trial.state, target)
                free = self.p.stock - reserved(self.p.pk)
                self.assertEqual(free, 3-qty if qty <= 3 else 3)
                self.step(trial, "cancel", reason="Завершение проверки границы")
                self.assertEqual(reserved(self.p.pk), 7)
