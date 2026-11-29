from django.contrib import admin
from django import forms
from django.core.exceptions import ValidationError
from .models import Bike, BikePhoto, Product, ProductPhoto


class BikePhotoInline(admin.TabularInline):
    model = BikePhoto
    extra = 1


class BikeAdminForm(forms.ModelForm):
    class Meta:
        model = Bike
        fields = ("specifications", "description", "price", "status", "featured")
        widgets = {
            "specifications": forms.Textarea(attrs={
                "rows": 22, "cols": 70,
                "style": "font-family: monospace; white-space: pre;",
            }),
        }

    def clean_specifications(self):
        text = self.cleaned_data["specifications"]
        self.instance.specifications = text
        try:
            self.instance.apply_specifications()
        except ValidationError as exc:
            raise forms.ValidationError(exc.messages)
        return text


@admin.register(Bike)
class BikeAdmin(admin.ModelAdmin):
    form = BikeAdminForm
    readonly_fields = ("manufacturer", "model", "year", "category", "frame_size", "condition")
    fieldsets = (
        ("Specifications", {"fields": ("specifications",)}),
        ("The Story", {"fields": ("description",)}),
        ("Inventory", {"fields": ("price", "status", "featured")}),
        ("Parsed bicycle information", {"fields": readonly_fields}),
    )

    def get_changelist_form(self, request, **kwargs):
        # Keep list_editable independent of the specification-entry form.
        kwargs.setdefault("form", forms.ModelForm)
        return super().get_changelist_form(request, **kwargs)

    list_display = (
        "manufacturer",
        "model",
        "year",
        "category",
        "price",
        "status",
        "featured",
    )

    list_filter = (
        "category",
        "condition",
        "status",
        "featured",
    )

    list_editable = ("featured",)

    search_fields = (
        "manufacturer",
        "model",
        "description",
    )

    inlines = [BikePhotoInline]

class ProductPhotoInline(admin.TabularInline):

    model = ProductPhoto
    extra = 1


@admin.register(Product)
class ProductAdmin(admin.ModelAdmin):

    list_display = (
        "name",
        "manufacturer",
        "category",
        "condition",
        "price",
        "quantity",
        "stock_status",
        "featured",
        "active",
        "display_order",
    )

    list_editable = (
        "price",
        "quantity",
        "featured",
        "active",
        "display_order",
    )

    list_filter = (
        "category",
        "condition",
        "featured",
        "active",
    )

    search_fields = (
        "name",
        "manufacturer",
        "model",
        "description",
    )

    inlines = [ProductPhotoInline]