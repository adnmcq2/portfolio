"""Bounded ZIP intake using the existing inventory management command."""
import hashlib
import io
import logging
import stat
import tempfile
from pathlib import Path
from zipfile import ZipFile, BadZipFile

from django import forms
from django.core import signing
from django.core.management import call_command, CommandError
from django.http import HttpResponseForbidden
from django.shortcuts import render, redirect

logger = logging.getLogger(__name__)
LIMIT = 40 * 1024 * 1024
SALT = 'wc-browser-import-v1'

class ZipForm(forms.Form):
    file = forms.FileField(label='Inventory ZIP', widget=forms.ClearableFileInput(attrs={'accept': '.zip'}))
    def clean_file(self):
        upload = self.cleaned_data['file']
        if upload.size > LIMIT:
            raise forms.ValidationError('ZIP must be at most 40 MB.')
        return upload


def unpack(upload, root):
    upload.seek(0)
    with ZipFile(upload) as archive:
        entries = archive.infolist()
        if len(entries) > 205 or sum(e.file_size for e in entries) > 80 * 1024 * 1024:
            raise ValueError('Archive exceeds file count or expanded size limit.')
        seen = set()
        for e in entries:
            name = e.filename
            parts = name.split('/')
            if name == 'photos/' and e.is_dir():
                continue
            if (name in seen or '\\' in name or e.is_dir() or e.flag_bits & 1
                    or stat.S_ISLNK(e.external_attr >> 16)
                    or not (name == 'inventory.csv' or (len(parts) == 2 and parts[0] == 'photos' and parts[1] not in ('', '.', '..')))):
                raise ValueError('ZIP must contain only inventory.csv and files directly inside photos/.')
            if e.file_size > (500_000 if name == 'inventory.csv' else 10 * 1024 * 1024):
                raise ValueError('Individual file exceeds size limit.')
            seen.add(name)
            dest = root / name
            dest.parent.mkdir(parents=True, exist_ok=True)
            with archive.open(e) as src, dest.open('wb') as dst:
                dst.write(src.read(e.file_size + 1))
        if 'inventory.csv' not in seen:
            raise ValueError('Missing inventory.csv.')


def import_zip(model_admin, request):
    if not (request.user.is_superuser and model_admin.has_add_permission(request) and model_admin.has_change_permission(request)):
        return HttpResponseForbidden()
    form = ZipForm(request.POST or None, request.FILES or None)
    preview = ''; error = ''; token = ''
    if request.method == 'POST' and form.is_valid():
        upload = form.cleaned_data['file']
        digest = hashlib.sha256()
        for chunk in upload.chunks():
            digest.update(chunk)
        fingerprint = digest.hexdigest()
        identity = {'user': str(request.user.pk), 'sha256': fingerprint}
        committing = request.POST.get('action') == 'commit'
        try:
            if committing:
                if signing.loads(request.POST.get('token', ''), salt=SALT, max_age=900) != identity:
                    raise ValueError('Select the exact ZIP you previewed.')
            with tempfile.TemporaryDirectory(prefix='wc-intake-') as tmp:
                unpack(upload, Path(tmp))
                output = io.StringIO()
                call_command('import_inventory', tmp, dry_run=True, batch_id=fingerprint, stdout=output, no_color=True)
                preview = output.getvalue()
                if committing:
                    call_command('import_inventory', tmp, batch_id=fingerprint, stdout=output, no_color=True)
                    model_admin.message_user(request, 'Inventory ZIP imported successfully.')
                    return redirect('admin:shop_inventoryitem_changelist')
                token = signing.dumps(identity, salt=SALT)
        except (ValueError, BadZipFile, signing.BadSignature, CommandError) as exc:
            error = str(exc)
            if committing:
                error += ' Import may have partially completed; inspect inventory before retrying the same ZIP.'
        except Exception:
            logger.exception('Inventory ZIP import failed')
            error = 'Import failed. Check server logs. If confirming, some updates may already have been saved.'
    return render(request, 'admin/shop/inventoryitem/import_zip.html', dict(model_admin.admin_site.each_context(request), title='Import inventory ZIP', opts=model_admin.model._meta, form=form, preview=preview, error=error, token=token))
