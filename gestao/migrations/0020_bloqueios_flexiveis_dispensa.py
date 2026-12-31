from django.db import migrations, models


def migrar_bloqueio_existente(apps, schema_editor):
    ConcessaoDispensa = apps.get_model("gestao", "ConcessaoDispensa")
    for concessao in ConcessaoDispensa.objects.all().iterator():
        if concessao.bloqueio_inicio and concessao.bloqueio_fim:
            concessao.periodos_bloqueados = [{
                "inicio": concessao.bloqueio_inicio.isoformat(),
                "fim": concessao.bloqueio_fim.isoformat(),
            }]
            concessao.save(update_fields=["periodos_bloqueados"])


class Migration(migrations.Migration):
    dependencies = [
        ("gestao", "0019_alter_solicitacaocargafixa_etapa"),
    ]

    operations = [
        migrations.AddField(
            model_name="concessaodispensa",
            name="periodos_bloqueados",
            field=models.JSONField(blank=True, default=list),
        ),
        migrations.AddField(
            model_name="concessaodispensa",
            name="bloquear_fins_semana",
            field=models.BooleanField(default=False),
        ),
        migrations.AddField(
            model_name="concessaodispensa",
            name="bloquear_feriados",
            field=models.BooleanField(default=False),
        ),
        migrations.RunPython(migrar_bloqueio_existente, migrations.RunPython.noop),
    ]
