import logging
import tempfile

from pathlib import Path
from datetime import datetime

from django.core.management import call_command
from django.http import (
    FileResponse,
    HttpResponseForbidden,
    HttpResponseNotAllowed,
)
from django.shortcuts import redirect
from django.contrib import messages


logger = logging.getLogger(__name__)


def download_backup(model_admin, request):

    if not (
        request.user.is_superuser
        and model_admin.has_view_permission(request)
    ):
        return HttpResponseForbidden()

    if request.method != 'POST':
        return HttpResponseNotAllowed(['POST'])

    filename = (
        'wednesday_inventory_backup_'
        + datetime.now().strftime('%Y%m%d_%H%M%S')
        + '.zip'
    )

    try:
        with tempfile.TemporaryDirectory(
            prefix='wc-backup-'
        ) as tmp:

            archive = Path(tmp) / filename

            call_command(
                'export_inventory_backup',
                str(archive),
                no_color=True,
            )

            backup_file = archive.open('rb')

            try:
                response = FileResponse(
                    backup_file,
                    as_attachment=True,
                    filename=filename,
                    content_type='application/zip',
                )
                response['Cache-Control'] = 'no-store'
                return response

            except Exception:
                backup_file.close()
                raise

    except Exception:
        logger.exception('Inventory backup failed')

        model_admin.message_user(
            request,
            'Backup failed. Check the server logs.',
            level=messages.ERROR,
        )

        return redirect(
            'admin:shop_inventoryitem_changelist'
        )
