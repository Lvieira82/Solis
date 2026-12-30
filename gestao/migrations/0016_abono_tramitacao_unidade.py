from django.db import migrations, models
import django.db.models.deletion


def encaminhar_abonos_ja_aceitos(apps, schema_editor):
    Abono = apps.get_model("gestao", "Abono")
    Abono.objects.filter(status="aceito").update(etapa="spo")


class Migration(migrations.Migration):
    dependencies = [("gestao", "0015_estrutura_organizacional")]
    operations = [
        migrations.AddField(
            model_name="abono",
            name="unidade_origem",
            field=models.ForeignKey(
                blank=True, null=True,
                on_delete=django.db.models.deletion.PROTECT,
                related_name="abonos",
                to="gestao.unidadeorganizacional",
            ),
        ),
        migrations.AddField(
            model_name="abono",
            name="etapa",
            field=models.CharField(
                choices=[
                    ("aguardando_aceite", "Aguardando aceite"),
                    ("spo", "Aguardando chefe responsável"),
                    ("subcomandante", "Aguardando Subcomandante"),
                    ("comandante", "Aguardando Comandante"),
                    ("concluida", "Concluída"),
                    ("indeferida", "Indeferida"),
                ],
                default="aguardando_aceite",
                max_length=20,
            ),
        ),
        migrations.AddField(
            model_name="abono",
            name="parecer_chefe",
            field=models.TextField(blank=True),
        ),
        migrations.AddField(
            model_name="abono",
            name="parecer_subcomandante",
            field=models.TextField(blank=True),
        ),
        migrations.AddField(
            model_name="abono",
            name="decisao_comandante",
            field=models.TextField(blank=True),
        ),
        migrations.RunPython(
            encaminhar_abonos_ja_aceitos,
            migrations.RunPython.noop,
        ),
    ]
