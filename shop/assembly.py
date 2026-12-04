from decimal import Decimal, ROUND_HALF_UP
from django import forms
from django.core.exceptions import ValidationError
from django.db import transaction
from .models import InventoryItem, Category, InventoryPhoto, InventoryMovement, Sale

class AssemblyForm(forms.Form):
    action = forms.ChoiceField(choices=[('install','Install / transfer existing component'),('remove','Remove existing component'),('extract','Extract previously untracked component'),('disassemble','Mark assembly disassembled'),('scrap','Scrap item'),('split','Split one unit into a separate record')])
    component = forms.ModelChoiceField(queryset=InventoryItem.objects.all(), required=False)
    name = forms.CharField(max_length=250, required=False)
    category = forms.ModelChoiceField(queryset=Category.objects.all(), required=False)
    condition = forms.ChoiceField(choices=InventoryItem._meta.get_field('condition').choices, initial='unassessed')

@transaction.atomic
def apply_assembly(pk, data):
    # Serialize assembly edits on existing inventory rows.
    items = {i.pk:i for i in InventoryItem.objects.select_for_update().order_by('pk')}
    parent = items[pk]
    action = data['action']
    if action == 'split':
        return split_one(parent)
    if parent.status != 'in_stock' or parent.quantity != 1:
        raise ValidationError('Select a single in-stock item.')
    def save(obj):
        obj.full_clean(); obj.save()
    if action in ('install','remove'):
        selected = data.get('component')
        if not selected or selected.pk == pk:
            raise ValidationError('Select a different component.')
        part = items[selected.pk]
        if part.status != 'in_stock' or part.quantity < 1:
            raise ValidationError('Component must be in stock.')
        if action == 'install' and part.quantity > 1:
            part = split_one(part)
        if action == 'remove':
            if part.installed_in_id != pk: raise ValidationError('Component is not installed here.')
            part.installed_in = None
            if not part.removed_from_id: part.removed_from = parent
        else:
            if part.condition == 'unusable': raise ValidationError('Unusable component.')
            if part.installed_in_id and not part.removed_from_id: part.removed_from_id = part.installed_in_id
            part.installed_in = parent
        part.for_sale = False; save(part)
    elif action == 'extract':
        if not data.get('name') or not data.get('category'): raise ValidationError('Name and category required.')
        save(InventoryItem(name=data['name'],category=data['category'],condition=data['condition'],removed_from=parent))
    else:
        if parent.installed_in_id: raise ValidationError('Remove this item from its parent first.')
        if action == 'disassemble':
            for part in parent.installed_components.all():
                part.installed_in = None; part.for_sale = False
                if not part.removed_from_id: part.removed_from = parent
                save(part)
            parent.status = 'disassembled'
        elif action == 'scrap':
            if parent.installed_components.exists(): raise ValidationError('Remove tracked components first.')
            parent.status = 'scrapped'
        else: raise ValidationError('Unknown action.')
    parent.for_sale = False; save(parent)


@transaction.atomic
def split_one(source):
    source = InventoryItem.objects.select_for_update().get(pk=source.pk)
    if source.status != 'in_stock' or source.quantity < 2 or source.installed_in_id or source.installed_components.exists():
        raise ValidationError('Only loose grouped stock can be split.')
    fields = ('name','category_id','manufacturer','model','year','frame_size','condition','acquisition_date','acquisition_cost','asking_price','description','specifications','workshop_notes','display_order','removed_from_id')
    values = {field:getattr(source,field) for field in fields}
    share = (source.additional_expenses / source.quantity).quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)
    source.quantity -= 1
    source.additional_expenses -= share
    source.save()
    child = InventoryItem.objects.create(**values, quantity=1, additional_expenses=share, for_sale=False)
    for photo in source.photos.all():
        InventoryPhoto.objects.create(item=child,image=photo.image.name,caption=photo.caption,source_hash=photo.source_hash)
    InventoryMovement.objects.create(item=source,action='split')
    InventoryMovement.objects.create(item=child,action='split')
    return child

@transaction.atomic
def sell_inventory(pk, data):
    items = {i.pk:i for i in InventoryItem.objects.select_for_update().order_by('pk')}
    root = items[pk]
    qty = data['quantity']
    if root.status != 'in_stock' or root.installed_in_id or not 1 <= qty <= root.quantity:
        raise ValidationError('Item unavailable or insufficient quantity.')
    def retire_children(parent):
        for child in [i for i in items.values() if i.installed_in_id == parent.pk]:
            retire_children(child)
            child.removed_from_id = child.removed_from_id or parent.pk
            child.installed_in = None
            child.for_sale = False
            child.quantity = 0
            child.status = 'sold'
            child.save()
            InventoryMovement.objects.create(item=child,from_parent=parent,action='sold_with')
    if qty == root.quantity:
        retire_children(root)
    Sale.objects.create(item=root,**data)
    root.quantity -= qty
    if not root.quantity:
        root.status = 'sold'
        root.for_sale = False
    root.save()
