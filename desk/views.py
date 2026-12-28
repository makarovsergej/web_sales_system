import csv
from datetime import date
from decimal import Decimal
from functools import wraps
from django import forms
from django.contrib.auth import login, logout
from django.contrib.auth.forms import AuthenticationForm
from django.contrib.auth.models import Group, User
from django.contrib.auth.decorators import login_required
from django.db import IntegrityError, OperationalError, transaction
from django.db.models import Prefetch
from django.http import HttpResponse
from django.shortcuts import render, redirect, get_object_or_404
from django.views.decorators.http import require_POST
from .inventory import available_products
from .forms import ClientForm, ProductForm, OrderForm
from .models import Client, Product, Order
from .services import ADMIN, MANAGER, STORE, RULES, S, Conflict, require, role, reserved, save_order, transition

def nav(request):
    return {"role": role(request.user)}

def guarded(*roles):
    def decorate(view):
        @login_required
        @wraps(view)
        def wrapper(request, *args, **kwargs):
            require(request.user, *roles)
            try:
                return view(request, *args, **kwargs)
            except OperationalError as e:
                if "locked" not in str(e):
                    raise
                return render(request,"error.html",{"message":"База занята. Обновите карточку и повторите действие."},status=503)
        return wrapper
    return decorate

def signin(request):
    form = AuthenticationForm(request, data=request.POST if request.method=="POST" else None)
    if request.method=="POST" and form.is_valid():
        login(request, form.get_user())
        return redirect("orders")
    return render(request,"login.html",{"form":form})

@require_POST
def signout(request):
    logout(request)
    return redirect("login")

def money(n):
    return f"{Decimal(n)/100:,.2f}".replace(","," ").replace(".",",")

@guarded(MANAGER,STORE,ADMIN)
def orders(request, export=False):
    rows = Order.objects.select_related("client").prefetch_related("items").order_by("-id")
    filters = {k: request.GET.get(k,"") for k in ("client","state","day")}
    if filters["client"].isdigit():
        rows = rows.filter(client_id=filters["client"])
    if filters["state"]:
        rows = rows.filter(state=filters["state"])
    if filters["day"]:
        try:
            rows = rows.filter(created__date=date.fromisoformat(filters["day"]))
        except ValueError:
            return render(request,"error.html",{"message":"Введите дату в формате ГГГГ-ММ-ДД."},status=400)
    if export:
        out = HttpResponse(content_type="text/csv; charset=utf-8-sig")
        out["Content-Disposition"] = 'attachment; filename="orders.csv"'
        out.write("\ufeff")
        writer = csv.writer(out,delimiter=";")
        writer.writerow(["Заказ","Клиент","Статус","Сумма, руб."])
        for x in rows:
            name = x.client.name
            writer.writerow([x.pk, "'" + name if name[:1] in "=+-@\t\r" else name,x.get_state_display(),money(x.total)])
        return out
    return render(request,"orders.html",{"rows":rows,"states":S.choices,"clients":Client.objects.order_by("name"),"filters":filters})

@guarded(MANAGER,STORE,ADMIN)
def detail(request, pk, message="", status=200):
    o=get_object_or_404(Order.objects.select_related("client"),pk=pk)
    products = Prefetch("product", queryset=available_products())
    items = list(o.items.prefetch_related(products))
    actions=[(key,r[3]) for key,r in RULES.items() if o.state in r[1] and r[0]==role(request.user)]
    return render(request,"detail.html",{"o":o,"items":items,"actions":actions,"editable":o.state in (S.NEW,S.REVIEW) and role(request.user)==MANAGER,"message":message},status=status)

@guarded(MANAGER)
def edit_order(request,pk=None):
    o=get_object_or_404(Order,pk=pk) if pk else None
    if o and o.state not in (S.NEW,S.REVIEW):
        return detail(request,pk,"Состав уже зафиксирован.",409)
    initial={"client":o.client_id,"version":o.version} if o else {}
    if o:
        initial.update({f"qty_{i.product_id}":i.qty for i in o.items.all()})
    products = list(available_products().order_by("pk"))
    form=OrderForm(request.POST if request.method=="POST" else None,initial=initial,products=products)
    if request.method=="POST" and form.is_valid():
        try:
            o=save_order(request.user,form.cleaned_data["client"],form.quantities,pk,form.cleaned_data["version"])
            return redirect("detail",pk=o.pk)
        except Conflict as e:
            return detail(request,pk,str(e),409)
        except ValueError as e:
            form.add_error(None,str(e))
    return render(request,"order_form.html",{"form":form,"o":o,"lines":[(p,form[f"qty_{p.pk}"],p.free) for p in products]},status=400 if form.errors else 200)

@require_POST
@guarded(MANAGER,STORE,ADMIN)
def act(request,pk):
    get_object_or_404(Order,pk=pk)
    try:
        transition(request.user,pk,request.POST.get("action"),request.POST.get("version"),request.POST.get("reason",""))
    except ValueError as e:
        return detail(request,pk,str(e),409 if isinstance(e,Conflict) else 400)
    return redirect("detail",pk=pk)

@guarded(MANAGER,ADMIN)
def clients(request):
    form=ClientForm(request.POST if request.method=="POST" else None)
    if request.method=="POST" and form.is_valid():
        try:
            form.save()
            return redirect("clients")
        except IntegrityError:
            form.add_error("name","Название уже занято.")
    q=request.GET.get("q","")
    return render(request,"clients.html",{"form":form,"q":q,"rows":Client.objects.filter(name__icontains=q).order_by("name") if q.isascii() else [x for x in Client.objects.order_by("name") if q.casefold() in x.name.casefold()]})

@guarded(MANAGER,STORE,ADMIN)
def catalog(request):
    rows = available_products().order_by("pk")
    return render(request,"catalog.html",{"rows":rows})

@guarded(ADMIN)
def product(request,pk=None):
    obj=get_object_or_404(Product,pk=pk) if pk else None
    initial={"name":obj.name,"unit":obj.unit,"cost":Decimal(obj.price)/100,"stock":obj.stock,"revision":obj.revision} if obj else {}
    form=ProductForm(request.POST if request.method=="POST" else None,initial=initial)
    if request.method=="POST" and form.is_valid():
        d=form.cleaned_data
        try:
            with transaction.atomic():
                if obj:
                    obj.refresh_from_db()
                    if obj.revision != d["revision"]:
                        raise ValueError("Остаток или каталог изменён. Откройте карточку товара заново.")
                    if obj.unit != d["unit"] and obj.item_set.exists():
                        raise ValueError("Единица уже используется в заказах. Создайте отдельный товар.")
                    obj.revision += 1
                else:
                    obj=Product()
                if obj.pk and d["stock"] < reserved(obj.pk):
                    raise ValueError("Остаток меньше действующего резерва.")
                obj.name,obj.unit,obj.price,obj.stock=d["name"],d["unit"],int(d["cost"]*100),d["stock"]
                obj.save()
            return redirect("catalog")
        except (IntegrityError,ValueError) as e:
            form.add_error(None,str(e) if isinstance(e,ValueError) else "Товар с таким названием уже есть.")
    return render(request,"generic.html",{"form":form,"title":"Карточка товара"})

class RoleForm(forms.Form):
    user=forms.ModelChoiceField(label="Пользователь",queryset=User.objects.order_by("username"))
    role=forms.ChoiceField(label="Роль",choices=[(v,v) for v in (MANAGER,STORE,ADMIN)])

@guarded(ADMIN)
def roles(request):
    form=RoleForm(request.POST if request.method=="POST" else None)
    if request.method=="POST" and form.is_valid():
        user=form.cleaned_data["user"]
        if user==request.user:
            form.add_error("user","Собственную роль меняет другой администратор.")
        else:
            user.groups.set([Group.objects.get(name=form.cleaned_data["role"])])
            return redirect("roles")
    return render(request,"generic.html",{"form":form,"title":"Назначение роли"})

def forbidden(request,exception):
    return render(request,"error.html",{"message":"У вашей роли нет доступа к этой операции."},status=403)
