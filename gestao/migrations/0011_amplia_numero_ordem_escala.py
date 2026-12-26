from django.db import migrations, models

class Migration(migrations.Migration):
    dependencies = [("gestao", "0010_amplia_codigo_original_escala")]
    operations = [
        migrations.AlterField(
            model_name="escalapolicial",
            name="numero_ordem",
            field=models.CharField(blank=True, max_length=40),
        ),
    ]
