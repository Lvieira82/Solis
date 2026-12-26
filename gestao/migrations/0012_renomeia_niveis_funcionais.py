from django.db import migrations

def renomear_grupos(apps, schema_editor):
    Group = apps.get_model("auth", "Group")
    User = apps.get_model("auth", "User")
    aliases = {
        "Gestor": "Chefe de seção",
        "Gestor Master": "Chefe de pelotão",
    }
    for antigo, novo in aliases.items():
        origem = Group.objects.filter(name=antigo).first()
        if not origem:
            continue
        destino, _ = Group.objects.get_or_create(name=novo)
        for user in User.objects.filter(groups__id=origem.id).distinct():
            user.groups.add(destino)
            user.groups.remove(origem)
        if not origem.user_set.exists():
            origem.delete()

def reverter_grupos(apps, schema_editor):
    Group = apps.get_model("auth", "Group")
    User = apps.get_model("auth", "User")
    aliases = {
        "Chefe de seção": "Gestor",
        "Chefe de pelotão": "Gestor Master",
    }
    for novo, antigo in aliases.items():
        origem = Group.objects.filter(name=novo).first()
        if not origem:
            continue
        destino, _ = Group.objects.get_or_create(name=antigo)
        for user in User.objects.filter(groups__id=origem.id).distinct():
            user.groups.add(destino)
            user.groups.remove(origem)
        if not origem.user_set.exists():
            origem.delete()

class Migration(migrations.Migration):
    dependencies = [
        ("gestao", "0011_amplia_numero_ordem_escala"),
        ("auth", "0012_alter_user_first_name_max_length"),
    ]
    operations = [migrations.RunPython(renomear_grupos, reverter_grupos)]
