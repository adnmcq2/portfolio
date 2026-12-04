import csv
import io
from django import forms
from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone
from .models import Category, InventoryItem, Sale

FIELDS = ('inventory_id','inventory_reference','name','category_path','quantity','condition','acquisition_cost','acquisition_date','asking_price','for_sale','specifications','workshop_notes','manufacturer','model','year','frame_size','description','additional_expenses','featured','status')

def category_for(path):
    parent = None
    for name in path.split('/'):
        try:
            parent = Category.objects.get(parent=parent, name__iexact=name.strip())
        except Category.DoesNotExist:
            raise ValidationError(f'Unknown category: {path}')
    return parent

class InventoryForm(forms.ModelForm):
    paste_specs = forms.CharField(required=False, widget=forms.Textarea(attrs={'rows':8}), help_text='Optional KEY :: VALUE lines. Recognized fields override the form when supplied. Paste only when you want to apply them.')
    class Meta:
        model = InventoryItem
        fields = '__all__'
    def __init__(self,*args,**kwargs):
        super().__init__(*args,**kwargs)
        self.fields['name'].required = False
        self.fields['category'].required = False
    def clean(self):
        data = super().clean()
        raw = data.get('paste_specs','')
        aliases = {'NAME':'name','MANUFACTURER':'manufacturer','MODEL':'model','YEAR':'year','FRAME SIZE':'frame_size','COST':'acquisition_cost','PURCHASE':'acquisition_cost','NOTES':'workshop_notes','CONDITION':'condition','CATEGORY':'category','PRICE':'asking_price'}
        if raw.strip():
            for line in raw.splitlines():
                if '::' not in line: continue
                key,value = (x.strip() for x in line.split('::',1))
                field = aliases.get(key.upper())
                if not field: continue
                try:
                    if field == 'category':
                        try: value = category_for(value)
                        except ValidationError:
                            value = Category.objects.get(name__iexact=value)
                    elif field == 'condition':
                        value = {'project bike':'needs_work','project':'needs_work'}.get(value.lower(),value.lower().replace(' ','_'))
                    elif field in ('acquisition_cost','asking_price'): value = value.replace('$','').strip()
                    elif field == 'year' and value.lower() == 'unknown': value = ''
                    if field != 'category': value = self.fields[field].clean(value)
                    data[field] = value
                except (ValidationError,Category.DoesNotExist,Category.MultipleObjectsReturned) as exc:
                    self.add_error('paste_specs',f'{key}: invalid or ambiguous value ({value})')
            data['specifications'] = raw
            if not data.get('name'):
                data['name'] = ' '.join(str(data[k]) for k in ('year','manufacturer','model') if data.get(k))
        for field in ('name','category'):
            if not data.get(field): self.add_error(field,'Required.')
        return data

class UploadForm(forms.Form):
    file = forms.FileField()

class SaleForm(forms.Form):
    date = forms.DateField(initial=timezone.localdate,widget=forms.DateInput(attrs={'type':'date'}))
    quantity = forms.IntegerField(min_value=1,initial=1)
    sale_price = forms.DecimalField(min_value=0,max_digits=10,decimal_places=2,label='Total received')
    selling_fees = forms.DecimalField(min_value=0,max_digits=10,decimal_places=2,initial=0)


def read_rows(upload):
    if upload.size > 500000: raise ValidationError('CSV must be under 500 KB.')
    try:
        reader = csv.DictReader(io.StringIO(upload.read().decode('utf-8-sig')))
        if not reader.fieldnames or not ({'inventory_id','inventory_reference'} & set(reader.fieldnames)): raise ValidationError('CSV requires inventory_id or inventory_reference.')
        if len(set(reader.fieldnames)) != len(reader.fieldnames) or set(reader.fieldnames)-set(FIELDS): raise ValidationError('Duplicate or unknown CSV headers.')
        rows = list(reader)
        if len(rows)>500: raise ValidationError('Maximum 500 rows per import.')
        if any(None in row or None in row.values() for row in rows): raise ValidationError('Malformed CSV row.')
        return rows
    except (UnicodeError,csv.Error) as exc: raise ValidationError(str(exc))


def apply_rows(rows,commit=False):
    errors=[]; preview=[]; seen=set()
    with transaction.atomic():
        for line,row in enumerate(rows,2):
            try:
                with transaction.atomic():
                    pk=row.get('inventory_id','').strip()
                    if pk:
                        if pk in seen: raise ValidationError('Duplicate inventory ID in file.')
                        seen.add(pk)
                        obj=InventoryItem.objects.select_for_update().get(pk=int(pk))
                    else:
                        ref=row.get('inventory_reference','').strip()
                        obj=InventoryItem.objects.select_for_update().filter(inventory_reference=ref).first() if ref else None
                        obj=obj or InventoryItem()
                    ref=row.get('inventory_reference','').strip()
                    if pk and ref and obj.inventory_reference and obj.inventory_reference != ref: raise ValidationError('ID and reference disagree.')
                    if ref:
                        if ('ref',ref) in seen: raise ValidationError('Duplicate reference in file.')
                        seen.add(('ref',ref))
                    for key,value in row.items():
                        if key=='inventory_id': continue
                        if key=='category_path':
                            if value.strip(): obj.category=category_for(value)
                            continue
                        if not value.strip(): continue
                        if value == '__CLEAR__':
                            field = obj._meta.get_field(key)
                            if key == 'inventory_reference' or not field.blank: raise ValidationError(f'Cannot clear {key}.')
                            value = None if field.null else ''
                        elif key in ('for_sale','featured'):
                            if value.lower() not in ('true','false','1','0','yes','no'): raise ValidationError(f'Invalid boolean: {key}')
                            value=value.lower() in ('true','1','yes')
                        elif key=='condition': value=value.lower().replace(' ','_')
                        setattr(obj,key,value)
                    existed = bool(obj.pk)
                    obj.full_clean()
                    if obj.quantity < 1 and obj.status=='in_stock': raise ValidationError('In-stock quantity must be positive.')
                    obj.save()
                    preview.append(('Update' if existed else 'Create',obj.name,str(obj.category)))
            except (ValidationError,ValueError,InventoryItem.DoesNotExist) as exc: errors.append(f'Row {line}: {exc}')
        if errors or not commit: transaction.set_rollback(True)
    return preview,errors
