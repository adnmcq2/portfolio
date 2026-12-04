import json
from zipfile import ZipFile, ZIP_DEFLATED
from django.core import serializers
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from shop.models import Category, InventoryItem, InventoryPhoto, Sale, InventoryMovement

class Command(BaseCommand):
    help = 'Export inventory snapshot including photo bytes. Pause inventory edits first.'
    def add_arguments(self, parser):
        parser.add_argument('archive')
    @transaction.atomic
    def handle(self, archive, **options):
        rows = []
        for model in (Category, InventoryItem, InventoryPhoto, Sale, InventoryMovement):
            rows.extend(model.objects.order_by('pk'))
        photos = [r for r in rows if isinstance(r, InventoryPhoto)]
        try:
            with ZipFile(archive, 'x', ZIP_DEFLATED) as z:
                z.writestr('inventory.json', serializers.serialize('json', rows))
                for photo in photos:
                    with photo.image.open('rb') as f:
                        z.writestr(f'photos/{photo.pk}', f.read())
        except Exception as exc:
            raise CommandError(f'Export failed; discard incomplete archive if created: {exc}') from exc
        self.stdout.write(self.style.SUCCESS(f'Exported {len(rows)} records, {len(photos)} photos.'))
