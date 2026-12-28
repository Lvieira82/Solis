# Generated manually for the abono service date.
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("gestao", "0013_datas_servicos_permuta"),
    ]

    operations = [
        migrations.AddField(
            model_name="abono",
            name="data_servico",
            field=models.DateField(blank=True, null=True),
        ),
    ]
