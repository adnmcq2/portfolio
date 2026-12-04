from django.db import migrations, models
class Migration(migrations.Migration):
    dependencies = [('shop','0006_copy_inventory')]
    operations = [
        migrations.AddField(model_name='inventoryitem',name='inventory_reference',field=models.CharField(max_length=40,null=True,blank=True,unique=True)),
        migrations.AddField(model_name='inventoryphoto',name='source_hash',field=models.CharField(max_length=64,blank=True,editable=False)),
    ]
