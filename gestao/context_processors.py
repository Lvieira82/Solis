def solis_permissions(request):
    user = getattr(request, "user", None)
    can_manage = bool(
        user and user.is_authenticated and (
            user.is_superuser or user.groups.filter(name__in=["Comandante", "Subcomandante"]).exists()
        )
    )
    pendencias = 0
    if user and user.is_authenticated:
        grupos = set(user.groups.values_list("name", flat=True))
        etapas = []
        if grupos.intersection({"Chefe de seção", "Chefe de pelotão"}):
            etapas.append("spo")
        if "Subcomandante" in grupos:
            etapas.append("subcomandante")
        if "Comandante" in grupos:
            etapas.append("comandante")
        if user.is_superuser or user.groups.filter(name="Administrador").exists():
            etapas = ["spo", "subcomandante", "comandante"]
        if etapas:
            from .models import Solicitacao
            pendencias = Solicitacao.objects.filter(etapa__in=etapas).count()
    can_analyze = bool(user and user.is_authenticated and (
        user.is_superuser or user.groups.filter(name__in=[
            "Chefe de seção", "Chefe de pelotão", "Subcomandante", "Comandante", "Administrador"
        ]).exists()
    ))
    return {
        "can_manage_dispensas": can_manage,
        "analise_pendencias": pendencias,
        "can_analyze_solicitacoes": can_analyze,
    }
