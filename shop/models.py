from django.db import models
from django.core.exceptions import ValidationError


class Bike(models.Model):

    CATEGORY_CHOICES = [
        ("road", "Road"),
        ("mountain", "Mountain"),
        ("hybrid", "Hybrid"),
        ("cruiser", "Cruiser"),
        ("other", "Other"),
    ]

    CONDITION_CHOICES = [
        ("excellent", "Excellent"),
        ("good", "Good"),
        ("fair", "Fair"),
        ("project", "Project Bike"),
    ]

    STATUS_CHOICES = [
        ("available", "Available"),
        ("reserved", "Reserved"),
        ("sold", "Sold"),
    ]

    manufacturer = models.CharField(max_length=100)
    model = models.CharField(max_length=100)

    year = models.PositiveIntegerField(
        null=True,
        blank=True
    )

    category = models.CharField(
        max_length=20,
        choices=CATEGORY_CHOICES
    )

    frame_size = models.CharField(
        max_length=50,
        blank=True
    )

    condition = models.CharField(
        max_length=20,
        choices=CONDITION_CHOICES
    )

    price = models.DecimalField(
        max_digits=8,
        decimal_places=2
    )

    description = models.TextField()
    specifications = models.TextField(
        blank=True,
        help_text="Preformatted bicycle specifications. Spaces and line breaks are preserved.",
    )

    status = models.CharField(
        max_length=20,
        choices=STATUS_CHOICES,
        default="available"
    )

    created_at = models.DateTimeField(auto_now_add=True)
    featured = models.BooleanField(default=False)

    SPEC_FIELDS = {
        "manufacturer": "manufacturer",
        "model": "model",
        "year": "year",
        "category": "category",
        "frame size": "frame_size",
        "condition": "condition",
    }

    def parse_specifications(self):
        values = {}
        for line in (self.specifications or "").splitlines():
            if "::" not in line:
                continue
            key, value = line.split("::", 1)
            key = " ".join(key.strip().lower().replace("_", " ").split())
            if key not in self.SPEC_FIELDS:
                continue
            field = self.SPEC_FIELDS[key]
            if field in values:
                raise ValidationError(f"Duplicate specification: {key.upper()}")
            value = value.strip()
            if field == "year":
                if value.lower() in ("", "unknown", "n/a"):
                    value = None
                else:
                    try:
                        value = int(value)
                    except ValueError:
                        raise ValidationError("YEAR must be an integer or Unknown.")
                    if not 1 <= value <= 9999:
                        raise ValidationError("YEAR must be between 1 and 9999.")
            elif field in ("category", "condition"):
                choices = self.CATEGORY_CHOICES if field == "category" else self.CONDITION_CHOICES
                lookup = {label.casefold(): code for code, label in choices}
                lookup.update({code.casefold(): code for code, label in choices})
                if value.casefold() not in lookup:
                    raise ValidationError(f"{key.upper()}: choose " + ", ".join(label for code, label in choices))
                value = lookup[value.casefold()]
            try:
                values[field] = self._meta.get_field(field).clean(value, self)
            except ValidationError as exc:
                raise ValidationError([f"{key.upper()}: {msg}" for msg in exc.messages])
        return values

    def apply_specifications(self):
        values = self.parse_specifications()
        for field in ("manufacturer", "model", "category", "condition"):
            value = values.get(field, getattr(self, field))
            if not value:
                raise ValidationError(f"Missing required specification: {field.upper()}")
        for field, value in values.items():
            setattr(self, field, value)
        return set(values)

    def save(self, *args, **kwargs):
        # Partial inventory updates must not reapply old specification text.
        update_fields = kwargs.get("update_fields")
        if update_fields is None or "specifications" in update_fields:
            changed = self.apply_specifications()
            if update_fields is not None:
                kwargs["update_fields"] = set(update_fields) | changed
        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.year or ''} {self.manufacturer} {self.model}".strip()


class BikePhoto(models.Model):

    bike = models.ForeignKey(
        Bike,
        on_delete=models.CASCADE,
        related_name="photos"
    )

    image = models.ImageField(
        upload_to="bikes/"
    )

    caption = models.CharField(
        max_length=200,
        blank=True
    )

    def __str__(self):
        return f"Photo of {self.bike}"


class Product(models.Model):

    CATEGORY_CHOICES = [
        ("tools", "Tools"),
        ("consumables", "Consumables"),
        ("components", "Components"),
        ("accessories", "Accessories"),
        ("equipment", "Workshop Equipment"),
        ("other", "Other"),
    ]

    CONDITION_CHOICES = [
        ("new", "New"),
        ("used", "Used"),
        ("refurbished", "Refurbished"),
    ]

    name = models.CharField(max_length=150)

    manufacturer = models.CharField(
        max_length=100,
        blank=True,
    )

    model = models.CharField(
        max_length=100,
        blank=True,
    )

    category = models.CharField(
        max_length=20,
        choices=CATEGORY_CHOICES,
    )

    condition = models.CharField(
        max_length=20,
        choices=CONDITION_CHOICES,
        default="new",
    )

    description = models.TextField(blank=True)

    price = models.DecimalField(
        max_digits=8,
        decimal_places=2,
    )

    quantity = models.PositiveIntegerField(default=0)

    active = models.BooleanField(default=True)

    featured = models.BooleanField(default=False)

    display_order = models.PositiveIntegerField(default=0)

    created_at = models.DateTimeField(auto_now_add=True)

    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["display_order", "name"]

    def __str__(self):
        return f"{self.manufacturer} {self.name}".strip()

    @property
    def in_stock(self):
        return self.quantity > 0

    @property
    def stock_status(self):
        if self.in_stock:
            return "In stock"
        return "Out of stock"


class ProductPhoto(models.Model):

    product = models.ForeignKey(
        Product,
        on_delete=models.CASCADE,
        related_name="photos",
    )

    image = models.ImageField(upload_to="products/")

    caption = models.CharField(
        max_length=200,
        blank=True,
    )

    def __str__(self):
        return f"Photo of {self.product}"
