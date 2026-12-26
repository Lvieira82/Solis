from django.db import migrations, models

class Migration(migrations.Migration):
    dependencies = [("gestao", "0009_escala_digital_importada")]
    operations = [
        migrations.AlterField(
            model_name="escalapolicial",
            name="codigo_original",
            field=models.CharField(blank=True, max_length=40),
        ),
    ]
