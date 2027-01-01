from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("gestao", "0021_preserva_cadastro_policial_sem_usuario")]

    operations = [
        migrations.AddField(
            model_name="solicitacao",
            name="alerta_subcomandante_enviado_em",
            field=models.DateTimeField(blank=True, null=True),
        ),
        migrations.AddField(
            model_name="abono",
            name="alerta_subcomandante_enviado_em",
            field=models.DateTimeField(blank=True, null=True),
        ),
    ]
