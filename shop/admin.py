from django.contrib import admin
from django import forms
from django.core.exceptions import ValidationError
from .models import Bike, BikePhoto, Product, ProductPhoto, Category

from django.utils.html import format_html
from django.db.models import Prefetch
from .models import InventoryPhoto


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

from .models import Category, InventoryItem, InventoryPhoto

@admin.register(Category)
class CategoryAdmin(admin.ModelAdmin):
    search_fields = ("name", "parent__name")
    list_display = ("name", "parent")
    autocomplete_fields = ("parent",)


def inventory_photo_preview(obj, width=200, height=150):
    if not obj or not obj.image:
        return "No photo"

    original_url = obj.image.url
    thumbnail_url = original_url

    if "res.cloudinary.com" in original_url and "/upload/" in original_url:
        thumbnail_url = original_url.replace(
            "/upload/",
            f"/upload/w_{width * 2},h_{height * 2},c_fit,q_auto,f_auto/",
            1,
        )

    return format_html(
        '<a href="{}" target="_blank" rel="noopener noreferrer">'
        '<img src="{}" loading="lazy" '
        'style="width:{}px;height:{}px;object-fit:contain;'
        'background:#8881;border-radius:4px;" />'
        '</a>',
        original_url,
        thumbnail_url,
        width,
        height,
    )
class InventoryPhotoInline(admin.TabularInline):
    model = InventoryPhoto
    extra = 0

    fields = (
        "preview",
        "image",
        "caption",
        "edit_photo",
    )

    readonly_fields = (
        "preview",
        "edit_photo",
    )

    @admin.display(description="Photograph")
    def preview(self, obj):
        return inventory_photo_preview(obj, 200, 150)

    @admin.display(description="Manage")
    def edit_photo(self, obj):
        if not obj.pk:
            return "Save first"

        url = reverse(
            "admin:shop_inventoryphoto_change",
            args=[obj.pk],
        )

        return format_html(
            '<a href="{}">Edit / Reassign</a>',
            url,
        )

@admin.register(InventoryItem)
class InventoryItemAdmin(admin.ModelAdmin):
    list_display = ("name", "category", "effective_status", "condition", "quantity", "acquisition_cost", "asking_price", "for_sale")
    list_filter = ("status", "condition", "for_sale")
    search_fields = ("name", "manufacturer", "model", "workshop_notes")
    autocomplete_fields = ("category", "installed_in", "removed_from")
    inlines = [InventoryPhotoInline]
    fieldsets = ((None, {"fields": ("name", "category", "acquisition_cost", "quantity")}), ("Assessment", {"fields": ("status", "condition", "workshop_notes")}), ("Specifications", {"classes": ("collapse",), "fields": ("manufacturer", "model", "year", "frame_size", "specifications")}), ("Pricing and website", {"classes": ("collapse",), "fields": ("acquisition_date", "additional_expenses", "asking_price", "for_sale", "featured", "description", "display_order")}), ("Relationships", {"classes": ("collapse",), "fields": ("installed_in", "removed_from")}))
    def has_delete_permission(self, request, obj=None):
        return False

# Stage 2 inventory administration
import csv
from django.urls import path, reverse
from django.shortcuts import render, redirect, get_object_or_404
from django.http import HttpResponse, HttpResponseForbidden
from django.db import transaction
from django.core import signing
from django.contrib import messages
from .inventory_tools import InventoryForm, UploadForm, SaleForm, FIELDS, read_rows, apply_rows
from .models import Sale, InventoryMovement
from .assembly import AssemblyForm, apply_assembly, sell_inventory
from .browser_import import import_zip
from .browser_backup import download_backup



class HierarchicalCategoryFilter(admin.SimpleListFilter):
    title = 'category'
    parameter_name = 'category'
    template = 'admin/shop/category_filter.html'

    def lookups(self, request, model_admin):
        from django.db.models import Count

        categories = list(
            Category.objects.order_by('name')
        )

        children = {}

        for category in categories:
            children.setdefault(
                category.parent_id, []
            ).append(category)

        direct_counts = dict(
            model_admin.get_queryset(request)
            .order_by()
            .values('category_id')
            .annotate(total=Count('pk'))
            .values_list('category_id', 'total')
        )

        totals = {}

        def count_branch(category):
            total = direct_counts.get(category.pk, 0)

            for child in children.get(category.pk, []):
                total += count_branch(child)

            totals[category.pk] = total
            return total

        for root in children.get(None, []):
            count_branch(root)

        self.category_tree = []

        def walk(parent_id=None, depth=0):
            for category in children.get(parent_id, []):
                total = totals.get(category.pk, 0)

                if not total:
                    continue

                self.category_tree.append({
                    'id': str(category.pk),
                    'parent': str(category.parent_id or ''),
                    'depth': depth,
                    'name': category.name,
                    'count': total,
                    'has_children': any(
                        totals.get(child.pk, 0)
                        for child in children.get(category.pk, [])
                    ),
                })

                yield (
                    str(category.pk),
                    f'{category.name} ({total})'
                )

                yield from walk(category.pk, depth + 1)

        return list(walk())

    def choices(self, changelist):
        yield {
            'selected': self.value() is None,
            'query_string': changelist.get_query_string(
                remove=[self.parameter_name]
            ),
            'display': 'All',
            'id': '',
            'parent': '',
            'depth': 0,
            'has_children': False,
        }

        for node in self.category_tree:
            yield {
                **node,
                'selected': self.value() == node['id'],
                'query_string': changelist.get_query_string({
                    self.parameter_name: node['id']
                }),
                'display': (
                    f"{node['name']} ({node['count']})"
                ),
            }

    def queryset(self, request, queryset):
        if not self.value():
            return queryset

        try:
            selected = int(self.value())
        except (TypeError, ValueError):
            return queryset.none()

        categories = {selected}
        frontier = {selected}

        while frontier:
            frontier = set(
                Category.objects.filter(
                    parent_id__in=frontier
                ).values_list('pk', flat=True)
            ) - categories

            categories.update(frontier)

        return queryset.filter(
            category_id__in=categories
        )

admin.site.unregister(InventoryItem)

@admin.register(InventoryItem)
class InventoryAdminV2(InventoryItemAdmin):
    form = InventoryForm
    change_list_template = 'admin/shop/inventoryitem/change_list.html'
    change_form_template = 'admin/shop/inventoryitem/change_form.html'
    fieldsets = ((None, {'fields': ('inventory_reference','name','category','acquisition_cost','quantity','paste_specs')}),) + InventoryItemAdmin.fieldsets[1:]
    search_fields = InventoryItemAdmin.search_fields + ('inventory_reference',)
    list_display = ('inventory_reference',) + InventoryItemAdmin.list_display
    list_filter = (
        HierarchicalCategoryFilter,
        'status',
        'condition',
        'for_sale',
    )
    list_display = (
        'thumbnail',
        'inventory_reference',
        'name',
        'category',
        'status_badge',
        'condition_badge',
        'quantity',
        'installed_in',
        'acquisition_cost',
        'asking_price',
        'for_sale',
    )
    list_editable = ('asking_price','for_sale','acquisition_cost')
    list_display_links = (
        'thumbnail',
        'inventory_reference',
        'name',
    )
    actions = ['unlist_items']
    @admin.action(description='Remove selected items from public sale')
    def unlist_items(self, request, queryset):
        queryset.update(for_sale=False)
    def get_changelist_form(self, request, **kwargs):
        kwargs.setdefault('form', forms.ModelForm)
        return super().get_changelist_form(request, **kwargs)
    readonly_fields = ('installed_in','removed_from','tracked_components','movement_history')
    autocomplete_fields = ('category',)
    fieldsets = fieldsets + (('Tracked components and history', {'fields': ('tracked_components','movement_history')}),)
    @admin.display(description='Installed components')
    def tracked_components(self,obj):
        return '; '.join(f'{i.inventory_reference}: {i.name}' for i in obj.installed_components.all()) if obj.pk else '—'
    @admin.display(description='Movement history')
    def movement_history(self,obj):
        return '; '.join(f'{m.created_at:%Y-%m-%d}: {m.action} ({m.from_parent or "stock"} → {m.to_parent or "stock"})' for m in obj.movements.select_related('from_parent','to_parent').order_by('-created_at')[:30]) if obj.pk else '—'

    def get_urls(self):
        return [
            path(
                'backup/',
                self.admin_site.admin_view(self.download_backup),
                name='wc_inventory_backup',
            ),
            path(
                'import-zip/',
                self.admin_site.admin_view(self.import_zip),
                name='wc_inventory_import_zip',
            ),
            path(
                '<int:pk>/assembly/',
                self.admin_site.admin_view(self.assembly),
                name='wc_inventory_assembly',
            ),
            path(
                'import/',
                self.admin_site.admin_view(self.import_csv),
                name='wc_inventory_import',
            ),
            path(
                'export/',
                self.admin_site.admin_view(self.export_csv),
                name='wc_inventory_export',
            ),
            path(
                '<int:pk>/sale/',
                self.admin_site.admin_view(self.record_sale),
                name='wc_inventory_sale',
            ),
        ] + super().get_urls()

    def download_backup(self, request):
        return download_backup(self, request)
    def page(self,request,title,**context):
        return render(request,'admin/shop/inventoryitem/tool.html',dict(self.admin_site.each_context(request),title=title,opts=self.model._meta,**context))
    def import_zip(self, request):
        return import_zip(self, request)
    def import_csv(self,request):
        if not (self.has_add_permission(request) and self.has_change_permission(request)): return HttpResponseForbidden()
        form=UploadForm(request.POST or None,request.FILES or None)
        preview=[]; errors=[]; token=None
        if request.method=='POST':
            try:
                if 'token' in request.POST:
                    rows=signing.loads(request.POST['token'],salt='wc-import',max_age=900)
                    preview,errors=apply_rows(rows,commit=True)
                    if not errors:
                        self.message_user(request,f'Imported {len(preview)} items.')
                        return redirect('admin:shop_inventoryitem_changelist')
                elif form.is_valid():
                    rows=read_rows(form.cleaned_data['file'])
                    preview,errors=apply_rows(rows)
                    if not errors and rows: token=signing.dumps(rows,salt='wc-import',compress=True)
            except (ValidationError,signing.BadSignature) as exc: errors=[str(exc)]
        return self.page(request,'Import inventory CSV',form=form,preview=preview,errors=errors,token=token)
    def export_csv(self,request):
        if not self.has_view_permission(request): return HttpResponseForbidden()
        response=HttpResponse(content_type='text/csv; charset=utf-8')
        response['Content-Disposition']='attachment; filename="inventory.csv"'
        response.write('\ufeff')
        writer=csv.writer(response); writer.writerow(FIELDS)
        for obj in self.get_queryset(request):
            writer.writerow([obj.pk if k=='inventory_id' else str(obj.category).replace(' / ','/') if k=='category_path' else getattr(obj,k) for k in FIELDS])
        return response
    def assembly(self,request,pk):
        obj=get_object_or_404(InventoryItem,pk=pk)
        if not (self.has_change_permission(request,obj) and self.has_add_permission(request)): return HttpResponseForbidden()
        form=AssemblyForm(request.POST or None)
        if request.method=='POST' and form.is_valid():
            try:
                apply_assembly(pk,form.cleaned_data)
                self.message_user(request,'Assembly updated.')
                return redirect('admin:shop_inventoryitem_change',pk)
            except ValidationError as exc: form.add_error(None,exc)
        return self.page(request,f'Assembly: {obj.name}',form=form)
    def record_sale(self,request,pk):
        obj=get_object_or_404(InventoryItem,pk=pk)
        if not self.has_change_permission(request,obj): return HttpResponseForbidden()
        form=SaleForm(request.POST or None)
        if request.method=='POST' and form.is_valid():
            try:
                sell_inventory(pk, form.cleaned_data)
                self.message_user(request,'Sale recorded.')
                return redirect('admin:shop_inventoryitem_change',pk)
            except ValidationError as exc:
                form.add_error(None,exc)
        return self.page(request,f'Record sale: {obj.name}',form=form)

    @admin.display(description='Photo')
    def thumbnail(self, obj):
        photos = obj.admin_photos

        if not photos:
            return format_html(
                '<span style="color:#999;">{}</span>',
                'No photo'
            )

        photo = photos[0]

        if not photo.image:
            return '—'

        url = photo.image.url

        # Request a small thumbnail from Cloudinary
        if 'res.cloudinary.com' in url and '/upload/' in url:
            url = url.replace(
                '/upload/',
                '/upload/w_120,h_90,c_fit,q_auto,f_auto/',
                1
            )

        return format_html(
            '<img src="{}" '
            'loading="lazy" '
            'alt="{}" '
            'style="width:80px; height:60px; '
            'object-fit:contain; '
            'border-radius:4px; '
            'background:#8881;" />',
            url,
            obj.name,
        )

    def get_queryset(self, request):
        return super().get_queryset(request).prefetch_related(
            Prefetch(
                'photos',
                queryset=InventoryPhoto.objects.order_by('pk'),
                to_attr='admin_photos',
            )
        )
    @admin.display(description='Condition', ordering='condition')
    def condition_badge(self, obj):
        colors = {
            'unassessed': ('#e5e7eb', '#374151'),
            'needs_work': ('#fed7aa', '#9a3412'),
            'unusable': ('#fecaca', '#991b1b'),
            'fair': ('#fef3c7', '#92400e'),
            'good': ('#dbeafe', '#1e40af'),
            'excellent': ('#dcfce7', '#166534'),
            'new': ('#d1fae5', '#065f46'),
        }

        bg, fg = colors.get(
            obj.condition, ('#e5e7eb', '#374151')
        )

        return format_html(
            '<span style="background:{};color:{};'
            'padding:4px 8px;border-radius:4px;'
            'white-space:nowrap;font-size:11px;'
            'font-weight:600;">{}</span>',
            bg, fg, obj.get_condition_display()
        )

    @admin.display(description='Status', ordering='status')
    def status_badge(self, obj):
        colors = {
            'in_stock': ('#dcfce7', '#166534'),
            'installed': ('#dbeafe', '#1e40af'),
            'sold': ('#e9d5ff', '#6b21a8'),
            'disassembled': ('#fed7aa', '#9a3412'),
            'scrapped': ('#fecaca', '#991b1b'),
        }

        status = 'installed' if obj.installed_in_id else obj.status

        bg, fg = colors.get(
            status, ('#e5e7eb', '#374151')
        )

        label = (
            'Installed' if status == 'installed'
            else obj.get_status_display()
        )

        return format_html(
            '<span style="background:{};color:{};'
            'padding:4px 8px;border-radius:4px;'
            'white-space:nowrap;font-size:11px;'
            'font-weight:600;">{}</span>',
            bg, fg, label
        )
@admin.register(Sale)
class SaleAdmin(admin.ModelAdmin):
    list_display=('item','date','quantity','sale_price','selling_fees')
    def has_add_permission(self,request): return False
    def has_change_permission(self,request,obj=None): return False
    def has_delete_permission(self,request,obj=None): return False


@admin.register(InventoryPhoto)
class InventoryPhotoAdmin(admin.ModelAdmin):

    list_display = (
        "preview",
        "id",
        "item",
        "caption",
    )

    list_display_links = (
        "preview",
        "id",
    )

    list_editable = ("caption",)

    search_fields = (
        "item__name",
        "item__inventory_reference",
        "item__manufacturer",
        "item__model",
        "caption",
    )

    autocomplete_fields = ("item",)

    list_filter = ("item",)

    list_select_related = ("item",)

    readonly_fields = ("preview",)

    fields = (
        "preview",
        "item",
        "image",
        "caption",
    )

    ordering = ("item__name", "pk")

    list_per_page = 30

    @admin.display(description="Photograph")
    def preview(self, obj):
        return inventory_photo_preview(obj, 160, 120)



# Hide legacy models from the admin.
# Retain their database tables for historical reference.

admin.site.unregister(Bike)
admin.site.unregister(Product)