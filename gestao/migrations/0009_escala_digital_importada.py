from django.conf import settings
from django.db import migrations, models
import django.db.models.deletion
import django.utils.timezone

class Migration(migrations.Migration):
    dependencies = [("gestao", "0008_creditos_dispensa_escala"), migrations.swappable_dependency(settings.AUTH_USER_MODEL)]
    operations = [
        migrations.CreateModel(name="ImportacaoEscala", fields=[
            ("id",models.BigAutoField(auto_created=True,primary_key=True,serialize=False,verbose_name="ID")),
            ("titulo",models.CharField(max_length=180)),("arquivo",models.FileField(upload_to="escalas/originais/%Y/%m/")),
            ("periodo_inicio",models.DateField()),("periodo_fim",models.DateField()),("importada_em",models.DateTimeField(default=django.utils.timezone.now)),
            ("ativa",models.BooleanField(default=True)),("total_linhas",models.PositiveIntegerField(default=0)),("vinculados",models.PositiveIntegerField(default=0)),("nao_vinculados",models.PositiveIntegerField(default=0)),
            ("pendencias_vinculo",models.JSONField(blank=True,default=list)),
            ("importada_por",models.ForeignKey(on_delete=django.db.models.deletion.PROTECT,to=settings.AUTH_USER_MODEL)),
        ],options={"ordering":["-importada_em"]}),
        migrations.CreateModel(name="CodigoJornada", fields=[
            ("id",models.BigAutoField(auto_created=True,primary_key=True,serialize=False,verbose_name="ID")),
            ("codigo",models.CharField(max_length=8,unique=True)),("horario",models.CharField(blank=True,max_length=160)),
            ("horas_diurnas",models.DecimalField(decimal_places=2,default=0,max_digits=5)),("horas_noturnas",models.DecimalField(decimal_places=2,default=0,max_digits=5)),("descricao",models.CharField(blank=True,max_length=100)),
        ]),

        migrations.RemoveConstraint(model_name="escalapolicial", name="uniq_escala_policial"),
        migrations.AddField(model_name="escalaservico", name="importacao", field=models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT, related_name="dias", to="gestao.importacaoescala")),
        migrations.AddField(model_name="escalapolicial", name="numero_ordem", field=models.CharField(blank=True, max_length=12)),
        migrations.AddField(model_name="escalapolicial", name="secao", field=models.CharField(blank=True, max_length=180)),
        migrations.AddField(model_name="escalapolicial", name="grupo", field=models.CharField(blank=True, max_length=30)),
        migrations.AddField(model_name="escalapolicial", name="funcao", field=models.CharField(blank=True, max_length=120)),
        migrations.AddField(model_name="escalapolicial", name="codigo_original", field=models.CharField(blank=True, max_length=12)),
        migrations.AddField(model_name="escalapolicial", name="horario_original", field=models.CharField(blank=True, max_length=160)),
        migrations.AddField(model_name="escalapolicial", name="horas_diurnas", field=models.DecimalField(decimal_places=2, default=0, max_digits=5)),
        migrations.AddField(model_name="escalapolicial", name="horas_noturnas", field=models.DecimalField(decimal_places=2, default=0, max_digits=5)),
        migrations.AddField(model_name="escalapolicial", name="horas_total", field=models.DecimalField(decimal_places=2, default=0, max_digits=5)),
        migrations.AddField(model_name="escalapolicial", name="linha_origem", field=models.PositiveIntegerField(default=0)),
        migrations.AddField(model_name="escalapolicial", name="matricula_importada", field=models.CharField(blank=True, max_length=30)),
        migrations.AddField(model_name="escalapolicial", name="nome_importado", field=models.CharField(blank=True, max_length=180)),
        migrations.AlterField(model_name="escalapolicial", name="policial", field=models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT, related_name="itens_escala", to="gestao.policial")),
        migrations.AlterField(model_name="escalapolicial", name="status", field=models.CharField(choices=[("escalado","Escalado"),("dispensado","Dispensado"),("situacao","Outra situação"),("sem_escala","Sem escala publicada")], default="escalado", max_length=20)),
        migrations.AddConstraint(model_name="escalapolicial",constraint=models.UniqueConstraint(fields=("escala","policial","numero_ordem","funcao","grupo"),name="uniq_escala_policial_funcao")),
    ]
