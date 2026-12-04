from django.db import migrations, models
from uuid import uuid4

def prepare(apps,schema_editor):
    Item=apps.get_model('shop','InventoryItem')
    for item in Item.objects.all():
        changes={}
        if not item.inventory_reference: changes['inventory_reference']='I-'+uuid4().hex[:16].upper()
        if item.for_sale and (item.status!='in_stock' or not item.quantity or item.installed_in_id or item.asking_price is None or item.asking_price<0): changes['for_sale']=False
        if changes: Item.objects.filter(pk=item.pk).update(**changes)

class Migration(migrations.Migration):
    dependencies=[('shop','0007_inventory_reference')]
    operations=[
        migrations.RunPython(prepare,migrations.RunPython.noop),
        migrations.CreateModel(name='InventoryMovement',fields=[('id',models.BigAutoField(auto_created=True,primary_key=True,serialize=False,verbose_name='ID')),('action',models.CharField(max_length=20)),('created_at',models.DateTimeField(auto_now_add=True)),('item',models.ForeignKey(on_delete=models.PROTECT,related_name='movements',to='shop.inventoryitem')),('from_parent',models.ForeignKey(null=True,blank=True,on_delete=models.PROTECT,related_name='+',to='shop.inventoryitem')),('to_parent',models.ForeignKey(null=True,blank=True,on_delete=models.PROTECT,related_name='+',to='shop.inventoryitem'))]),
        migrations.AddConstraint(model_name='inventoryitem',constraint=models.CheckConstraint(condition=models.Q(for_sale=False) | (models.Q(status='in_stock',quantity__gt=0,installed_in__isnull=True,asking_price__isnull=False)&models.Q(asking_price__gte=0)),name='wc_valid_listing')),
        migrations.AddConstraint(model_name='inventoryitem',constraint=models.CheckConstraint(condition=models.Q(installed_in__isnull=True)|models.Q(status='in_stock',quantity=1,for_sale=False),name='wc_valid_install')),
        migrations.AddConstraint(model_name='inventoryitem',constraint=models.CheckConstraint(condition=~models.Q(installed_in=models.F('pk')),name='wc_no_self_install')),
    ]
