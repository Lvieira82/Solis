from django.db import migrations, models

class Migration(migrations.Migration):
    dependencies = [("gestao", "0012_renomeia_niveis_funcionais")]
    operations = [
        migrations.AddField(
            model_name="solicitacao",
            name="data_servico_solicitante",
            field=models.DateField(blank=True, null=True),
        ),
        migrations.AddField(
            model_name="solicitacao",
            name="data_servico_solicitado",
            field=models.DateField(blank=True, null=True),
        ),
    ]
