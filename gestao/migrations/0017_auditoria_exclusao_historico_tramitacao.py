from django.conf import settings
from django.db import migrations, models
import django.db.models.deletion
import django.utils.timezone


class Migration(migrations.Migration):
    dependencies = [
        ("gestao", "0016_abono_tramitacao_unidade"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.CreateModel(
            name="HistoricoTramitacao",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("etapa", models.CharField(max_length=30)),
                ("iniciado_em", models.DateTimeField(default=django.utils.timezone.now)),
                ("encerrado_em", models.DateTimeField(blank=True, null=True)),
                ("resultado", models.CharField(blank=True, max_length=30)),
                ("abono", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="historico_etapas", to="gestao.abono")),
                ("responsavel", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, to=settings.AUTH_USER_MODEL)),
                ("solicitacao", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="historico_etapas", to="gestao.solicitacao")),
                ("unidade", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, to="gestao.unidadeorganizacional")),
            ],
            options={"ordering": ["iniciado_em"]},
        ),
        migrations.AddIndex(
            model_name="historicotramitacao",
            index=models.Index(fields=["etapa", "iniciado_em"], name="gestia_etapa_ini_idx"),
        ),
        migrations.AddIndex(
            model_name="historicotramitacao",
            index=models.Index(fields=["unidade", "iniciado_em"], name="gestia_unid_ini_idx"),
        ),
        migrations.CreateModel(
            name="RegistroExclusao",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("tipo_registro", models.CharField(max_length=60)),
                ("identificador", models.CharField(max_length=120)),
                ("resumo", models.JSONField(default=dict)),
                ("motivo", models.TextField(blank=True)),
                ("criado_em", models.DateTimeField(default=django.utils.timezone.now)),
                ("usuario", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, to=settings.AUTH_USER_MODEL)),
            ],
            options={"ordering": ["-criado_em"]},
        ),
    ]
