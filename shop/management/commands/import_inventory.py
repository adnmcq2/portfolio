import csv
import hashlib
from pathlib import Path
from django.core.management.base import BaseCommand, CommandError
from django.core.files.base import ContentFile
from django.db import transaction
from PIL import Image, ImageOps
from io import BytesIO
from shop.inventory_tools import FIELDS, apply_rows
from shop.models import InventoryItem, InventoryPhoto

class Command(BaseCommand):
    help = 'Import inventory.csv and photos/ by permanent reference; preview with --dry-run.'
    def add_arguments(self, parser):
        parser.add_argument('directory')
        parser.add_argument('--dry-run',action='store_true')
        parser.add_argument('--batch-id', help='Unique stable identifier for a new intake batch; reuse on retries.')
    def handle(self,*args,**opts):
        root=Path(opts['directory']); photo_dir=(root/'photos').resolve()
        try:
            with (root/'inventory.csv').open(encoding='utf-8-sig',newline='') as f:
                reader=csv.DictReader(f)
                if not reader.fieldnames or not {'inventory_reference','name','category_path'} <= set(reader.fieldnames) or set(reader.fieldnames)-set(FIELDS)-{'photos'} or len(set(reader.fieldnames))!=len(reader.fieldnames):
                    raise CommandError('Invalid CSV headers.')
                rows=list(reader)
            if len(rows)>500: raise CommandError('Maximum 500 rows.')
            jobs=[]; clean=[]
            for index,row in enumerate(rows,1):
                if None in row or None in row.values(): raise CommandError('Malformed row.')
                if not row['inventory_reference'].strip():
                    if not opts['batch_id']: raise CommandError('Blank references require --batch-id; reuse it for retries.')
                    row['inventory_reference']='I-'+hashlib.sha256(f"{opts['batch_id']}:{index}".encode()).hexdigest()[:24].upper()
                ref=row['inventory_reference'].strip(); row['inventory_reference']=ref
                for name in row.pop('photos','').split(';'):
                    name=name.strip()
                    if not name: continue
                    path=(photo_dir/name).resolve()
                    if path.parent!=photo_dir or not path.is_file(): raise CommandError(f'Missing or invalid photo: {name}')
                    raw=path.read_bytes(); digest=hashlib.sha256(raw).hexdigest()
                    with Image.open(BytesIO(raw)) as im:
                        im=ImageOps.exif_transpose(im).convert('RGB'); im.thumbnail((1800,1800)); out=BytesIO(); im.save(out,format='JPEG',quality=85)
                    jobs.append((ref,digest,out.getvalue()))
                clean.append(row)
            preview,errors=apply_rows(clean)
            if errors: raise CommandError('\n'.join(errors))
            for action,name,category in preview: self.stdout.write(f'{action}: {name} ({category})')
            self.stdout.write(f'{len(jobs)} photo associations validated.')
            if opts['dry_run']: return
            # Commit metadata first; upload individually so interrupted runs can resume.
            _,errors=apply_rows(clean,commit=True)
            if errors: raise CommandError('\n'.join(errors))
            for ref,digest,raw in jobs:
                item=InventoryItem.objects.get(inventory_reference=ref)
                if InventoryPhoto.objects.filter(item=item,source_hash=digest).exists(): continue
                photo=InventoryPhoto(item=item,source_hash=digest)
                photo.image.save(f'{digest}.jpg',ContentFile(raw),save=True)
            self.stdout.write(self.style.SUCCESS('Import complete.'))
        except (OSError,ValueError) as exc: raise CommandError(str(exc)) from exc
