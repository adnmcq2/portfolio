from django.db import migrations, models

class Migration(migrations.Migration):
    dependencies = [("shop", "0004_bike_specifications")]
    operations = [
        migrations.CreateModel(name="Category", fields=[
            ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
            ("name", models.CharField(max_length=100)),
            ("parent", models.ForeignKey("shop.category", null=True, blank=True, on_delete=models.PROTECT, related_name="children")),
        ], options={"verbose_name_plural": "Categories", "constraints": [models.UniqueConstraint(fields=["parent", "name"], name="wc_category_sibling_unique"), models.UniqueConstraint(fields=["name"], condition=models.Q(parent__isnull=True), name="wc_category_root_unique")]}),
        migrations.CreateModel(name="InventoryItem", fields=[
            ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
            ("name", models.CharField(max_length=250)),
            ("category", models.ForeignKey("shop.category", on_delete=models.PROTECT, related_name="items")),
            ("manufacturer", models.CharField(max_length=100, blank=True)),
            ("model", models.CharField(max_length=100, blank=True)),
            ("year", models.PositiveIntegerField(null=True, blank=True)),
            ("frame_size", models.CharField(max_length=50, blank=True)),
            ("quantity", models.PositiveIntegerField(default=1)),
            ("status", models.CharField(max_length=20, choices=[("in_stock", "In stock"), ("sold", "Sold"), ("disassembled", "Disassembled"), ("scrapped", "Scrapped")], default="in_stock")),
            ("condition", models.CharField(max_length=20, choices=[("unassessed", "Unassessed"), ("needs_work", "Needs work"), ("unusable", "Unusable"), ("fair", "Fair"), ("good", "Good"), ("excellent", "Excellent"), ("new", "New")], default="unassessed")),
            ("acquisition_date", models.DateField(null=True, blank=True)),
            ("acquisition_cost", models.DecimalField(max_digits=10, decimal_places=2, null=True, blank=True)),
            ("additional_expenses", models.DecimalField(max_digits=10, decimal_places=2, default=0)),
            ("asking_price", models.DecimalField(max_digits=10, decimal_places=2, null=True, blank=True)),
            ("description", models.TextField(blank=True)),
            ("specifications", models.TextField(blank=True)),
            ("workshop_notes", models.TextField(blank=True)),
            ("for_sale", models.BooleanField(default=False)),
            ("featured", models.BooleanField(default=False)),
            ("display_order", models.PositiveIntegerField(default=0)),
            ("installed_in", models.ForeignKey("shop.inventoryitem", null=True, blank=True, on_delete=models.PROTECT, related_name="installed_components")),
            ("removed_from", models.ForeignKey("shop.inventoryitem", null=True, blank=True, on_delete=models.PROTECT, related_name="salvaged_components")),
            ("legacy_bike_id", models.PositiveIntegerField(null=True, blank=True, unique=True, editable=False)),
            ("legacy_product_id", models.PositiveIntegerField(null=True, blank=True, unique=True, editable=False)),
            ("created_at", models.DateTimeField(auto_now_add=True)),
        ]),
        migrations.CreateModel(name="InventoryPhoto", fields=[
            ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
            ("item", models.ForeignKey("shop.inventoryitem", on_delete=models.CASCADE, related_name="photos")),
            ("image", models.ImageField(upload_to="inventory/")),
            ("caption", models.CharField(max_length=200, blank=True)),
        ]),
        migrations.CreateModel(name="Sale", fields=[
            ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
            ("item", models.ForeignKey("shop.inventoryitem", on_delete=models.PROTECT, related_name="sales")),
            ("date", models.DateField()),
            ("quantity", models.PositiveIntegerField(default=1)),
            ("sale_price", models.DecimalField(max_digits=10, decimal_places=2, help_text="Total received for this sale")),
            ("selling_fees", models.DecimalField(max_digits=10, decimal_places=2, default=0)),
        ]),
    ]
