# Generated for individual dispense credits and pilot duty roster.
from django.conf import settings
from django.db import migrations, models
import django.db.models.deletion
import django.utils.timezone

class Migration(migrations.Migration):
    dependencies = [
        ("gestao", "0007_tramitacao_assinaturas"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]
    operations = [
        migrations.CreateModel(name="ConcessaoDispensa", fields=[
            ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
            ("motivo", models.TextField()),
            ("prazo_inicio", models.DateField(blank=True, null=True)),
            ("prazo_fim", models.DateField(blank=True, null=True)),
            ("bloqueio_inicio", models.DateField(blank=True, null=True)),
            ("bloqueio_fim", models.DateField(blank=True, null=True)),
            ("criada_em", models.DateTimeField(default=django.utils.timezone.now)),
            ("comandante", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="dispensas_concedidas", to=settings.AUTH_USER_MODEL)),
        ]),
        migrations.CreateModel(name="EscalaServico", fields=[
            ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
            ("data", models.DateField(unique=True)),
            ("titulo", models.CharField(default="Escala de teste", max_length=120)),
            ("ambiente_teste", models.BooleanField(default=True)),
            ("criada_em", models.DateTimeField(default=django.utils.timezone.now)),
            ("criada_por", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, to=settings.AUTH_USER_MODEL)),
        ], options={"ordering": ["data"]}),
        migrations.CreateModel(name="CreditoDispensa", fields=[
            ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
            ("quantidade_concedida", models.PositiveIntegerField()),
            ("quantidade_utilizada", models.PositiveIntegerField(default=0)),
            ("criado_em", models.DateTimeField(default=django.utils.timezone.now)),
            ("concessao", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="creditos", to="gestao.concessaodispensa")),
            ("policial", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="creditos_dispensa", to="gestao.policial")),
        ]),
        migrations.CreateModel(name="EscalaPolicial", fields=[
            ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
            ("status", models.CharField(choices=[("escalado", "Escalado"), ("dispensado", "Dispensado")], default="escalado", max_length=20)),
            ("observacao", models.CharField(blank=True, max_length=255)),
            ("escala", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="integrantes", to="gestao.escalaservico")),
            ("policial", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="itens_escala", to="gestao.policial")),
        ]),
        migrations.CreateModel(name="UtilizacaoDispensa", fields=[
            ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
            ("data_utilizacao", models.DateField()),
            ("status", models.CharField(choices=[("autorizada", "Autorizada"), ("cancelada", "Cancelada")], default="autorizada", max_length=20)),
            ("solicitada_em", models.DateTimeField(default=django.utils.timezone.now)),
            ("credito", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="utilizacoes", to="gestao.creditodispensa")),
            ("escala", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="dispensas", to="gestao.escalaservico")),
            ("policial", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="dispensas_utilizadas", to="gestao.policial")),
        ], options={"ordering": ["data_utilizacao", "solicitada_em"]}),
        migrations.AddConstraint(model_name="creditodispensa", constraint=models.UniqueConstraint(fields=("concessao", "policial"), name="uniq_concessao_policial")),
        migrations.AddConstraint(model_name="escalapolicial", constraint=models.UniqueConstraint(fields=("escala", "policial"), name="uniq_escala_policial")),
        migrations.AddConstraint(model_name="utilizacaodispensa", constraint=models.UniqueConstraint(fields=("policial", "data_utilizacao"), name="uniq_dispensa_policial_dia")),
    ]
