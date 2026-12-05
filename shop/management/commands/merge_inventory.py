import json
import hashlib
from zipfile import ZipFile
from django.core.management.base import BaseCommand, CommandError
from django.core.files.base import ContentFile
from django.db import transaction
from shop.models import Category, InventoryItem, InventoryPhoto, Sale, InventoryMovement

class Command(BaseCommand):
    help = 'Merge a local inventory snapshot into migrated production. Explicit mapping required; preview by default.'
    def add_arguments(self, parser):
        parser.add_argument('archive')
        parser.add_argument('mapping')
        parser.add_argument('--commit', action='store_true')

    def handle(self, archive, mapping, **opts):
        try:
            with open(mapping) as f: matches = json.load(f)
            with ZipFile(archive) as z, transaction.atomic():
                rows = json.loads(z.read('inventory.json'))
                def group(model): return [r for r in rows if r['model'] == 'shop.'+model]
                cats = {r['pk']:r['fields'] for r in group('category')}
                def path(pk, seen=()):
                    if pk in seen: raise ValueError('Circular category')
                    c=cats[pk]; return (path(c['parent'], seen+(pk,)) if c['parent'] else [])+[c['name']]
                items=group('inventoryitem'); refs=[r['fields']['inventory_reference'] for r in items]
                if not all(refs) or len(set(refs))!=len(refs): raise ValueError('Missing or duplicate references')
                if set(matches)-set(refs) or len(set(matches.values()))!=len(matches): raise ValueError('Invalid match map')
                if group('sale'): raise ValueError('Sale history present: manual reconciliation required')
                # One-time merge: refuse a second committed run instead of duplicating history.
                if InventoryItem.objects.exclude(legacy_bike_id__isnull=False).exists(): raise ValueError('Destination contains non-legacy inventory; stop and review')
                ids={}; matched=set(); pending=[]
                for r in items:
                    f=dict(r['fields']); ref=f['inventory_reference']; cat=f.pop('category'); parent=f.pop('installed_in'); origin=f.pop('removed_from')
                    f.pop('legacy_bike_id'); f.pop('legacy_product_id'); created=f.pop('created_at')
                    if ref in matches:
                        obj=InventoryItem.objects.select_for_update().get(legacy_bike_id=matches[ref]); matched.add(r['pk'])
                        expected_refs = {
                            'P047': 'I-DEB66F94654548A1',
                            'P043': 'I-869BF663D67F4D80',
                            'P041': 'I-1018ACF1CE4243BD',
                            'P040': 'I-06A449E8F40D4FCB',
                        }
                        if obj.inventory_reference not in (None, '', ref, expected_refs.get(ref)):
                            raise ValueError('Conflicting reference: '+ref)
                        if InventoryItem.objects.filter(inventory_reference=ref).exclude(pk=obj.pk).exists():
                            raise ValueError('Reference already in use: '+ref)
                        obj.inventory_reference=ref
                        for k in ('acquisition_date','acquisition_cost','additional_expenses'):
                            if f[k] is not None: setattr(obj,k,f[k])
                        if f['workshop_notes']: obj.workshop_notes='\n'.join(filter(None,[obj.workshop_notes,f['workshop_notes']]))
                        obj.full_clean(); obj.save(); self.stdout.write('Match: '+ref+' -> '+obj.name)
                    else:
                        c=None
                        for name in path(cat): c,_=Category.objects.get_or_create(parent=c,name=name)
                        obj=InventoryItem(category=c,**f); obj.full_clean(); obj.save(); InventoryItem.objects.filter(pk=obj.pk).update(created_at=created)
                        self.stdout.write('Create: '+ref+' '+obj.name)
                    ids[r['pk']]=obj.pk; pending.append((obj.pk,parent,origin))
                for pk,parent,origin in pending:
                    obj = InventoryItem.objects.get(pk=pk)
                    self.stdout.write(
                        f'Restoring relationships: {obj.inventory_reference} '
                        f'parent={parent} origin={origin} '
                        f'for_sale={obj.for_sale}'
                    )
                    InventoryItem.objects.filter(pk=pk).update(
                        installed_in_id=ids[parent] if parent else None,
                        removed_from_id=ids[origin] if origin else None
                    )
                for pk in ids.values(): InventoryItem.objects.get(pk=pk).full_clean()
                for r in group('inventorymovement'):
                    f=dict(r['fields']); created=f.pop('created_at')
                    for k in ('item','from_parent','to_parent'):
                        old=f.pop(k); f[k+'_id']=ids[old] if old is not None else None
                    obj=InventoryMovement.objects.create(**f); InventoryMovement.objects.filter(pk=obj.pk).update(created_at=created)
                count=0
                for r in group('inventoryphoto'):
                    f=r['fields']; raw=z.read(f"photos/{r['pk']}")
                    if f['item'] in matched: continue
                    count+=1
                    if opts['commit']:
                        digest=f['source_hash'] or hashlib.sha256(raw).hexdigest()
                        photo=InventoryPhoto(item_id=ids[f['item']],caption=f['caption'],source_hash=digest)
                        photo.image.save(digest+'.jpg',ContentFile(raw),save=True)
                self.stdout.write(f'{len(matched)} matched; {len(items)-len(matched)} created; {count} new photos.')
                if not opts['commit']: transaction.set_rollback(True); self.stdout.write('Preview only; database rolled back.')
        except Exception as exc: raise CommandError(f'Merge stopped: {exc}. Database changes rolled back; external uploads may remain.') from exc
