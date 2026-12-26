# Generated for workflow and electronic signatures.
from django.db import migrations, models
import django.db.models.deletion
from django.conf import settings
import django.utils.timezone

class Migration(migrations.Migration):
    dependencies = [("gestao", "0006_perfilusuario"), migrations.swappable_dependency(settings.AUTH_USER_MODEL)]
    operations = [
        migrations.CreateModel(name="TramitacaoSolicitacao", fields=[
            ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
            ("status_aceite", models.CharField(choices=[("nao_aplicavel", "Não aplicável"), ("aguardando", "Aguardando aceite"), ("aceita", "Aceita"), ("recusada", "Recusada")], default="nao_aplicavel", max_length=20)),
            ("aceite_em", models.DateTimeField(blank=True, null=True)),
            ("criado_em", models.DateTimeField(default=django.utils.timezone.now)),
            ("solicitado", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT, related_name="permutas_recebidas", to=settings.AUTH_USER_MODEL)),
            ("solicitacao", models.OneToOneField(on_delete=django.db.models.deletion.CASCADE, related_name="tramitacao", to="gestao.solicitacao")),
        ]),
        migrations.CreateModel(name="CodigoAssinatura", fields=[
            ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
            ("codigo_hash", models.CharField(max_length=128)),
            ("expira_em", models.DateTimeField()),
            ("criado_em", models.DateTimeField(default=django.utils.timezone.now)),
            ("tentativas", models.PositiveSmallIntegerField(default=0)),
            ("utilizado", models.BooleanField(default=False)),
            ("solicitacao", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="codigos_assinatura", to="gestao.solicitacao")),
            ("usuario", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, to=settings.AUTH_USER_MODEL)),
        ]),
        migrations.CreateModel(name="AssinaturaEletronica", fields=[
            ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
            ("papel", models.CharField(max_length=40)),
            ("nome_completo", models.CharField(max_length=180)),
            ("posto_graduacao", models.CharField(blank=True, max_length=80)),
            ("cargo", models.CharField(max_length=100)),
            ("documento_hash", models.CharField(max_length=64)),
            ("registro_hash", models.CharField(max_length=64, unique=True)),
            ("assinado_em", models.DateTimeField(default=django.utils.timezone.now)),
            ("ip_origem", models.GenericIPAddressField(blank=True, null=True)),
            ("user_agent", models.CharField(blank=True, max_length=255)),
            ("solicitacao", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="assinaturas", to="gestao.solicitacao")),
            ("usuario", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, to=settings.AUTH_USER_MODEL)),
        ]),
    ]
