from django.shortcuts import render
from django.db.models import Prefetch

from .models import ServiceCategory, RepairService



def repair_list(request):

    services = RepairService.objects.filter(active=True)

    categories = ServiceCategory.objects.filter(
        active=True,
        services__active=True,
    ).distinct().prefetch_related(
        Prefetch("services", queryset=services)
    )

    return render(request, "repairs/repair_list.html", {"categories": categories})
