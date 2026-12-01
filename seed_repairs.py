"""Add the workshop menu without overwriting existing records."""
from django.db import transaction
from repairs.models import ServiceCategory, RepairService

menu = [
    ("À La Carte Repairs", 10, [
        ("Quick repairs & adjustments", "Flat tire repair\nBrake adjustments\nGear shifting fixes\nChain replacement\nCable adjustments\nGeneral quick fixes", "range", 25, 50, "15–45 minutes"),
    ]),
    ("Tune-up Packages", 20, [
        ("Basic Tune-up", "Clean, lubricate and adjust brakes and shifting. Inspect and adjust bearings, align steering and true wheels.", "fixed", 100, None, "Approx. 1 hour"),
        ("Advanced Tune-up", "Basic tune-up plus drivetrain removal and degreasing and rebuilding serviceable bearings.", "fixed", 200, None, "Approx. 2 hours"),
        ("Complete Overhaul", "Full frame-up disassembly, detailed cleaning and rebuild. Replace worn components as needed.", "fixed", 300, None, "Approx. 3 hours"),
    ]),
    ("Wednesday Customs", 30, [
        ("Custom builds & upgrades", "Component upgrades\nHandlebar and stem changes\nWheel builds and upgrades\nCustom builds\nVintage restorations\nFit adjustments\nAccessory installation", "quote", None, None, "Varies by project"),
    ]),
]
with transaction.atomic():
    for name, order, services in menu:
        category, _ = ServiceCategory.objects.get_or_create(name=name, defaults={"display_order": order, "description": "Labor rate: $100/hr" if order == 10 else ""})
        for i, (title, description, kind, price, maximum, duration) in enumerate(services):
            obj, created = RepairService.objects.get_or_create(category=category, name=title, defaults={
                "description": description, "price_type": kind, "price": price, "price_max": maximum,
                "duration": duration, "display_order": i, "parts_included": False,
            })
            print(("Created: " if created else "Kept: ") + title)
