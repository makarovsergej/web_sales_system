from decimal import Decimal
from django import forms
from .models import Client, Product

class ClientForm(forms.ModelForm):
    class Meta:
        model = Client
        fields = ["name", "phone", "email"]
        labels = {"name":"Название клиента", "phone":"Телефон", "email":"Электронная почта"}

class ProductForm(forms.Form):
    revision = forms.IntegerField(widget=forms.HiddenInput,required=False)
    name = forms.CharField(label="Товар", max_length=100)
    unit = forms.CharField(label="Единица измерения", max_length=15)
    cost = forms.DecimalField(label="Цена, руб.", min_value=Decimal(0), max_digits=9, decimal_places=2)
    stock = forms.IntegerField(label="Физический остаток", min_value=0, max_value=1000000)

class OrderForm(forms.Form):
    client = forms.ModelChoiceField(label="Клиент", queryset=Client.objects.order_by("name"), empty_label="Выберите клиента")
    version = forms.IntegerField(widget=forms.HiddenInput, required=False)
    def __init__(self, *args, products, **kwargs):
        super().__init__(*args, **kwargs)
        self.products = products
        for p in products:
            self.fields[f"qty_{p.pk}"] = forms.IntegerField(label=p.name, required=False, min_value=1, max_value=1000000)
    def clean(self):
        data = super().clean()
        self.quantities = {p.pk:data[f"qty_{p.pk}"] for p in self.products if data.get(f"qty_{p.pk}")}
        if not self.quantities and not self.errors:
            raise forms.ValidationError("Добавьте хотя бы одну позицию.")
        return data
