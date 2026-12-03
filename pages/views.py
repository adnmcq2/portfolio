from django.shortcuts import render
from shop.views import public_inventory

def home(request):
    return render(request, 'pages/home.html', {'featured_items':public_inventory().filter(featured=True).order_by('-created_at')[:3]})
