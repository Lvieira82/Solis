from django.conf import settings
from django.db import migrations, models
import django.db.models.deletion
import django.utils.timezone


class Migration(migrations.Migration):
    dependencies = [
        ("gestao", "0003_protocolo_sequencial_pelotao"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.CreateModel(
            name="AnexoSolicitacao",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("arquivo", models.FileField(upload_to="solicitacoes/comprovantes/%Y/%m/")),
                ("nome_original", models.CharField(max_length=255)),
                ("enviado_em", models.DateTimeField(default=django.utils.timezone.now)),
                ("enviado_por", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, to=settings.AUTH_USER_MODEL)),
                ("solicitacao", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="anexos", to="gestao.solicitacao")),
            ],
        ),
    ]
