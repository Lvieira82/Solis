from django.conf import settings
from django.db import migrations, models
import django.db.models.deletion
import django.utils.timezone

class Migration(migrations.Migration):
    dependencies = [
        ("gestao", "0017_auditoria_exclusao_historico_tramitacao"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]
    operations = [
        migrations.CreateModel(
            name="SolicitacaoCargaFixa",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("protocolo", models.CharField(editable=False, max_length=40, unique=True)),
                ("descricao", models.TextField(blank=True)),
                ("itens", models.JSONField(default=list)),
                ("etapa", models.CharField(choices=[("smp","Aguardando disponibilidade da SMP"),("corset","Aguardando parecer da CORSET"),("saa","Aguardando parecer da SAA"),("comandante","Aguardando decisão do Comandante"),("concluida","Concluída"),("encerrada","Encerrada por indisponibilidade"),("indeferida","Indeferida")], default="smp", max_length=20)),
                ("disponibilidade_smp", models.CharField(blank=True, choices=[("sim","Sim"),("nao","Não")], max_length=3)),
                ("parecer_smp", models.TextField(blank=True)),
                ("parecer_corset", models.JSONField(blank=True, default=dict)),
                ("assinatura_corset", models.DateTimeField(blank=True, null=True)),
                ("parecer_saa", models.JSONField(blank=True, default=dict)),
                ("assinatura_saa", models.DateTimeField(blank=True, null=True)),
                ("decisao_comandante", models.TextField(blank=True)),
                ("criada_em", models.DateTimeField(default=django.utils.timezone.now)),
                ("solicitante", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="cargas_fixas_solicitadas", to=settings.AUTH_USER_MODEL)),
            ],
            options={"ordering":["-criada_em"],"verbose_name":"Solicitação de carga fixa de material bélico","verbose_name_plural":"Solicitações de carga fixa de material bélico"},
        ),
    ]
