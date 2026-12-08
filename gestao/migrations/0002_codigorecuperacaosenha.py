# Generated for secure SOLIS password recovery codes.
import django.db.models.deletion
import django.utils.timezone
from django.conf import settings
from django.db import migrations, models


def criar_tabela_se_necessario(apps, schema_editor):
    """
    Cria a tabela somente se ela ainda não existir no banco.

    Alguns bancos do SOLIS já possuem essa tabela, embora a migração
    correspondente não esteja registrada em django_migrations.
    """
    CodigoRecuperacaoSenha = apps.get_model("gestao", "CodigoRecuperacaoSenha")
    tabela = CodigoRecuperacaoSenha._meta.db_table
    tabelas_existentes = schema_editor.connection.introspection.table_names()

    if tabela not in tabelas_existentes:
        schema_editor.create_model(CodigoRecuperacaoSenha)


class Migration(migrations.Migration):
    dependencies = [
        ("gestao", "0001_initial"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.SeparateDatabaseAndState(
            database_operations=[
                migrations.RunPython(
                    criar_tabela_se_necessario,
                    migrations.RunPython.noop,
                ),
            ],
            state_operations=[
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
            ],
        ),
    ]
