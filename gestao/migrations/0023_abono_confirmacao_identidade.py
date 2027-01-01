from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("gestao", "0022_alerta_subcomandante_enviado")]

    operations = [
        migrations.AddField("abono", "codigo_aceite_hash", models.CharField(blank=True, max_length=128)),
        migrations.AddField("abono", "codigo_aceite_expira_em", models.DateTimeField(blank=True, null=True)),
        migrations.AddField("abono", "codigo_aceite_tentativas", models.PositiveSmallIntegerField(default=0)),
    ]
