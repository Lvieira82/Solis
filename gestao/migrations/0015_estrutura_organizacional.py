from django.conf import settings
from django.db import migrations, models
import django.db.models.deletion


def criar_estrutura_organizacional(apps, schema_editor):
    UnidadeOrganizacional = apps.get_model("gestao", "UnidadeOrganizacional")

    estrutura = [
        ("COMANDO", "comando", "comando", None),
        ("SUBCOMANDO", "subcomando", "subcomando", "COMANDO"),
        ("CORSET", "corset", "secao", "SUBCOMANDO"),
        ("SAA", "saa", "secao", "SUBCOMANDO"),
        ("SPO", "spo", "secao", "SUBCOMANDO"),
        ("SOINT", "soint", "secao", "COMANDO"),
        ("Pelotão de Comando e Serviços", "pel-comando-servicos", "pelotao", "SAA"),
        ("SMP", "smp", "secao", "Pelotão de Comando e Serviços"),
        ("Almoxarife", "almoxarife", "secao", "Pelotão de Comando e Serviços"),
        ("STM", "stm", "secao", "Pelotão de Comando e Serviços"),
        ("1º Pelotão", "pelotao-1", "pelotao", "SPO"),
        ("2º Pelotão", "pelotao-2", "pelotao", "SPO"),
        ("3º Pelotão", "pelotao-3", "pelotao", "SPO"),
        ("4º Pelotão", "pelotao-4", "pelotao", "SPO"),
        ("5º Pelotão", "pelotao-5", "pelotao", "SPO"),
    ]

    unidades_criadas = {}
    for nome, sigla, tipo, unidade_superior in estrutura:
        superior = unidades_criadas.get(unidade_superior)
        unidade, _ = UnidadeOrganizacional.objects.get_or_create(
            sigla=sigla,
            defaults={
                "nome": nome,
                "tipo": tipo,
                "superior": superior,
            },
        )
        unidades_criadas[nome] = unidade


class Migration(migrations.Migration):
    dependencies = [
        ("gestao", "0014_data_servico_abono"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.CreateModel(
            name="UnidadeOrganizacional",
            fields=[
                (
                    "id",
                    models.BigAutoField(
                        auto_created=True,
                        primary_key=True,
                        serialize=False,
                        verbose_name="ID",
                    ),
                ),
                ("nome", models.CharField(max_length=120, unique=True)),
                ("sigla", models.SlugField(max_length=40, unique=True)),
                (
                    "tipo",
                    models.CharField(
                        choices=[
                            ("comando", "Comando"),
                            ("subcomando", "Subcomando"),
                            ("secao", "Seção"),
                            ("pelotao", "Pelotão"),
                        ],
                        max_length=20,
                    ),
                ),
                ("ativa", models.BooleanField(default=True)),
                (
                    "superior",
                    models.ForeignKey(
                        blank=True,
                        null=True,
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="subunidades",
                        to="gestao.unidadeorganizacional",
                    ),
                ),
                (
                    "responsavel",
                    models.OneToOneField(
                        blank=True,
                        null=True,
                        on_delete=django.db.models.deletion.SET_NULL,
                        related_name="unidade_chefiada",
                        to=settings.AUTH_USER_MODEL,
                    ),
                ),
            ],
            options={
                "ordering": ["nome"],
                "verbose_name": "Unidade organizacional",
                "verbose_name_plural": "Unidades organizacionais",
            },
        ),
        migrations.AddField(
            model_name="policial",
            name="unidade_organizacional",
            field=models.ForeignKey(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.PROTECT,
                related_name="policiais",
                to="gestao.unidadeorganizacional",
            ),
        ),
        migrations.AddField(
            model_name="solicitacao",
            name="unidade_origem",
            field=models.ForeignKey(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.PROTECT,
                related_name="solicitacoes",
                to="gestao.unidadeorganizacional",
            ),
        ),
        migrations.RunPython(
            criar_estrutura_organizacional,
            migrations.RunPython.noop,
        ),
    ]
