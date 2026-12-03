import csv
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from shop.models import Category

class Command(BaseCommand):
    help = "Import category paths from a CSV file"
    def add_arguments(self, parser):
        parser.add_argument("file")
    @transaction.atomic
    def handle(self, *args, **options):
        created = 0
        with open(options["file"], encoding="utf-8-sig", newline="") as f:
            reader = csv.DictReader(f)
            if "category_path" not in (reader.fieldnames or []):
                raise CommandError("Missing category_path header")
            for row in reader:
                parent = None
                for name in row["category_path"].split("/"):
                    name = name.strip()
                    if not name or len(name)>100:
                        raise CommandError(f"Invalid path at row {reader.line_num}")
                    parent, new = Category.objects.get_or_create(name=name, parent=parent)
                    created += int(new)
        self.stdout.write(self.style.SUCCESS(f"Created {created} categories"))
