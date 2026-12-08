from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("gestao", "0001_initial"),
    ]

    operations = [
        migrations.AlterField(
            model_name="solicitacao",
            name="tipo",
            field=models.CharField(max_length=120),
        ),
    ]
