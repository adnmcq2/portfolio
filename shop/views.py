from decimal import Decimal, InvalidOperation
from django.shortcuts import render, get_object_or_404, redirect
from django.db.models import Q
from .models import Category, InventoryItem

SECTIONS = {
    'bike_list': ('Bicycles', ('Bicycles',)),
    'parts_list': ('Parts', ('Components',)),
    'accessories_list': ('Tools and Accessories', ('Tools', 'Accessories', 'Workshop supplies', 'Clothing', 'Protective equipment', 'Merchandise', 'Other')),
}

def public_inventory():
    return InventoryItem.objects.filter(for_sale=True, status='in_stock', quantity__gt=0, installed_in__isnull=True, asking_price__isnull=False).select_related('category').prefetch_related('photos')

def descendants(categories, roots):
    ids = set(roots)
    while True:
        expanded = ids | {c.pk for c in categories if c.parent_id in ids}
        if expanded == ids:
            return ids
        ids = expanded

def section_inventory(request, section):
    title, roots = SECTIONS[section]
    cats = list(Category.objects.all())
    by_id = {c.pk: c for c in cats}
    def label(c):
        names, seen = [], set()
        while c and c.pk not in seen:
            seen.add(c.pk)
            names.append(c.name)
            c = by_id.get(c.parent_id)
        return ' / '.join(reversed(names))
    ids = descendants(cats, {c.pk for c in cats if c.parent_id is None and c.name in roots})
    inventory = public_inventory().filter(category_id__in=ids)
    items = inventory
    params = {k: request.GET.get(k, '') for k in ('manufacturer','category','condition','frame_size','min_price','max_price','sort','q')}
    for field in ('manufacturer','condition','frame_size'):
        if params[field]:
            items = items.filter(**{field: params[field]})
    if params['category']:
        selected = next((c.pk for c in cats if c.pk in ids and str(c.pk) == params['category']), None)
        if selected is not None:
            items = items.filter(category_id__in=descendants(cats, {selected}))
    if params['q']:
        q = params['q'][:200]
        items = items.filter(Q(name__icontains=q)|Q(manufacturer__icontains=q)|Q(model__icontains=q)|Q(description__icontains=q))
    for key, field in [('min_price','asking_price__gte'),('max_price','asking_price__lte')]:
        try:
            value = Decimal(params[key])
            if value.is_finite() and 0 <= value <= Decimal('99999999.99'):
                items = items.filter(**{field:value})
        except InvalidOperation:
            pass
    ordering = {'price_asc':'asking_price','price_desc':'-asking_price','year_asc':'year','year_desc':'-year','manufacturer':'manufacturer','newest':'-created_at'}
    items = items.order_by(ordering.get(params['sort'], '-created_at'), 'pk')
    return render(request,'shop/inventory_list.html', {**params,'items':items,'title':title,'section':section,'is_bicycles':section=='bike_list','categories':sorted([(str(c.pk),label(c)) for c in cats if c.pk in ids],key=lambda pair:pair[1].casefold()),'conditions':InventoryItem._meta.get_field('condition').choices,'manufacturers':inventory.exclude(manufacturer='').order_by('manufacturer').values_list('manufacturer',flat=True).distinct(),'frame_sizes':inventory.exclude(frame_size='').order_by('frame_size').values_list('frame_size',flat=True).distinct()})

def bike_list(request):
    return section_inventory(request,'bike_list')

def parts_list(request):
    return section_inventory(request,'parts_list')

def accessories_list(request):
    return section_inventory(request,'accessories_list')

def bike_detail(request, pk):
    item = get_object_or_404(public_inventory(), legacy_bike_id=pk)
    return redirect('inventory_detail', pk=item.pk)

def inventory_detail(request, pk):
    item = get_object_or_404(public_inventory(), pk=pk)
    root = item.category
    seen = set()
    while root.parent_id and root.pk not in seen:
        seen.add(root.pk)
        root = root.parent
    section = next((key for key, (_, roots) in SECTIONS.items() if root.name in roots),'accessories_list')
    # ASCII input can contain private cost and workshop notes. Only publish non-private lines.
    private = {'PURCHASE','COST','ACQUISITION COST','ADDITIONAL EXPENSES','NOTES','WORKSHOP NOTES','ACQUISITION DATE','FOR SALE','INSTALLED IN','REMOVED FROM','STATUS','SELLING FEES','SALE PRICE'}
    specs = '\n'.join(line for line in item.specifications.splitlines() if line.strip().startswith('---') or ('::' in line and line.split('::',1)[0].strip().upper().replace('_',' ') not in private))
    return render(request,'shop/inventory_detail.html',{'item':item,'section':section,'section_title':SECTIONS[section][0],'public_specs':specs})
