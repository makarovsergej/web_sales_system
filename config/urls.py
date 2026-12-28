from django.conf import settings
from django.urls import path
from django.contrib.staticfiles.views import serve
from desk import views as v
handler403 = "desk.views.forbidden"
urlpatterns=[
    path("",v.orders,name="orders"),path("export/",v.orders,{"export":True},name="export"),
    path("login/",v.signin,name="login"),path("logout/",v.signout,name="logout"),
    path("orders/new/",v.edit_order,name="create"),path("orders/<int:pk>/",v.detail,name="detail"),
    path("orders/<int:pk>/edit/",v.edit_order,name="edit"),path("orders/<int:pk>/action/",v.act,name="act"),
    path("clients/",v.clients,name="clients"),path("stock/",v.catalog,name="catalog"),
    path("stock/new/",v.product,name="product_add"),path("stock/<int:pk>/",v.product,name="product"),
    path("roles/",v.roles,name="roles"),
]
if not settings.SALES_HOST:
    urlpatterns.append(path("static/<path:path>",serve,{"insecure":True}))
