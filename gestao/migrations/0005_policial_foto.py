from django.db import migrations, models

class Migration(migrations.Migration):
    dependencies = [
        ("gestao", "0004_anexos_solicitacao"),
    ]
    operations = [
        migrations.AddField(
            model_name="policial",
            name="foto",
            field=models.FileField(blank=True, null=True, upload_to="policiais/perfil/"),
        ),
    ]