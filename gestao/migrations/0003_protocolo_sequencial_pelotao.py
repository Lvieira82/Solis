# Generated for SOLIS institutional request protocol.
from django.db import migrations, models


def converter_protocolos(apps, schema_editor):
    Policial = apps.get_model("gestao", "Policial")
    Solicitacao = apps.get_model("gestao", "Solicitacao")
    db = schema_editor.connection.alias
    contadores = {}
    policiais = {
        item.user_id: item
        for item in Policial.objects.using(db).all()
    }
    registros = Solicitacao.objects.using(db).order_by("solicitante_id", "data_criacao", "id")
    for item in registros.iterator():
        policial = policiais.get(item.solicitante_id)
        matricula = (policial.matricula if policial else "00000000")
        matricula = "".join(ch for ch in matricula if ch.isdigit()).zfill(8)[-8:]
        pelotao = (policial.pelotao if policial else "00") or "00"
        pelotao = "".join(ch for ch in pelotao if ch.isdigit()).zfill(2)[-2:]
        contadores[item.solicitante_id] = contadores.get(item.solicitante_id, 0) + 1
        numero = contadores[item.solicitante_id]
        data = item.data_criacao
        item.protocolo = f"{data:%Y.%m}.{pelotao}.{numero:03d}.{matricula}"
        item.save(update_fields=["protocolo"], using=db)


class Migration(migrations.Migration):
    dependencies = [
        ("gestao", "0002_codigorecuperacaosenha"),
        ("gestao", "0002_tipo_solicitacao_dinamico"),
    ]

    operations = [
        migrations.AddField(
            model_name="policial",
            name="pelotao",
            field=models.CharField(default="00", max_length=2),
        ),
        migrations.AlterField(
            model_name="solicitacao",
            name="protocolo",
            field=models.CharField(editable=False, max_length=40, unique=True),
        ),
        migrations.RunPython(converter_protocolos, migrations.RunPython.noop),
    ]
