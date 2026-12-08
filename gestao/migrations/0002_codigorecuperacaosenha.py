# Generated for secure SOLIS password recovery codes.
import django.db.models.deletion
import django.utils.timezone
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("gestao", "0001_initial"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.CreateModel(
            name="CodigoRecuperacaoSenha",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("codigo_hash", models.CharField(max_length=128)),
                ("canal", models.CharField(choices=[("email", "E-mail"), ("whatsapp", "WhatsApp")], max_length=12)),
                ("criado_em", models.DateTimeField(default=django.utils.timezone.now)),
                ("expira_em", models.DateTimeField()),
                ("tentativas", models.PositiveSmallIntegerField(default=0)),
                ("utilizado", models.BooleanField(default=False)),
                ("usuario", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="codigos_recuperacao", to=settings.AUTH_USER_MODEL)),
            ],
            options={"ordering": ["-criado_em"]},
        ),
    ]
