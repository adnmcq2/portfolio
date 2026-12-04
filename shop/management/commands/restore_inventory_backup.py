import json
from pathlib import PurePosixPath
from zipfile import ZipFile
from django.core import serializers
from django.core.files.base import ContentFile
from django.core.management.base import BaseCommand, CommandError
from django.core.management.color import no_style
from django.db import connection, transaction
from shop.models import Category, InventoryItem, InventoryPhoto, Sale, InventoryMovement

MODELS = (Category, InventoryItem, InventoryPhoto, Sale, InventoryMovement)
class Command(BaseCommand):
    help = 'Restore an inventory snapshot. Existing inventory requires explicit replacement.'
    def add_arguments(self, parser):
        parser.add_argument('archive')
        parser.add_argument('--replace-inventory', action='store_true')
        parser.add_argument('--dry-run', action='store_true')
    def handle(self, archive, **opts):
        uploaded = []
        try:
            with ZipFile(archive) as z:
                raw = json.loads(z.read('inventory.json'))
                allowed = {m._meta.label_lower for m in MODELS}
                if any(r['model'] not in allowed for r in raw):
                    raise CommandError('Unexpected model in archive.')
                rows = list(serializers.deserialize('json', json.dumps(raw)))
                photos = [r for r in rows if isinstance(r.object, InventoryPhoto)]
                for r in photos:
                    z.getinfo(f'photos/{r.object.pk}')
                self.stdout.write(f'Archive: {len(rows)} records, {len(photos)} photos; destination: {InventoryItem.objects.count()} inventory items.')
                if opts['dry_run']:
                    self.stdout.write('Archive structure checked; no writes. Full restore validation occurs on import.')
                    return
                if InventoryItem.objects.exists() and not opts['replace_inventory']:
                    raise CommandError('Destination contains inventory. Back it up first; use --replace-inventory only if intentional.')
                with transaction.atomic():
                    InventoryMovement.objects.all().delete()
                    Sale.objects.all().delete()
                    InventoryPhoto.objects.all().delete()
                    InventoryItem.objects.update(installed_in=None, removed_from=None)
                    InventoryItem.objects.all().delete()
                    while Category.objects.exists():
                        leaves = Category.objects.exclude(
                            pk__in=Category.objects.filter(
                                parent__isnull=False
                            ).values_list('parent_id', flat=True)
                        )
                        if not leaves.exists():
                            raise CommandError('Circular category hierarchy detected.')
                        leaves.delete()
                    with connection.constraint_checks_disabled():
                        for model in MODELS:
                            for r in rows:
                                obj = r.object
                                if not isinstance(obj, model): continue
                                if model is InventoryPhoto:
                                    name = PurePosixPath(obj.image.name).name or 'photo.jpg'
                                    obj.image.save(name, ContentFile(z.read(f'photos/{obj.pk}')), save=False)
                                    uploaded.append((obj.image.storage, obj.image.name))
                                r.save()
                        connection.check_constraints()
                    for obj in InventoryItem.objects.all():
                        obj.full_clean()
                    for sql in connection.ops.sequence_reset_sql(no_style(), MODELS):
                        with connection.cursor() as cursor: cursor.execute(sql)
        except Exception as exc:
            # Database rollback does not roll back external media. Leave uploads for manual review rather than risk deleting shared files.
            raise CommandError(f'Restore failed: {exc}. Database transaction rolled back; {len(uploaded)} uploaded media files may remain.') from exc
        self.stdout.write(self.style.SUCCESS('Inventory restored.'))
