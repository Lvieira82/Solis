def solis_permissions(request):
    user = getattr(request, "user", None)
    can_manage = False
    if user and user.is_authenticated:
        grupos_gestao = set(user.groups.values_list("name", flat=True))
        can_manage = user.is_superuser or bool(grupos_gestao.intersection({"Comandante", "Subcomandante"}))
        if not can_manage and "Chefe de seção" in grupos_gestao:
            from .models import Policial, UnidadeOrganizacional
            policial_gestao = Policial.objects.select_related("unidade_organizacional").filter(user=user).first()
            unidade_gestao = policial_gestao.unidade_organizacional if policial_gestao else None
            if not unidade_gestao:
                unidade_gestao = UnidadeOrganizacional.objects.filter(responsavel=user, ativa=True).first()
            if unidade_gestao and unidade_gestao.ativa:
                sigla_gestao = (unidade_gestao.sigla or "").strip().casefold().replace(" ", "")
                nome_gestao = (unidade_gestao.nome or "").strip().casefold()
                can_manage = sigla_gestao == "spo" or "spo" in nome_gestao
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
        from .models import Abono, Solicitacao, SolicitacaoCargaFixa
        if etapas:
            pendencias += Solicitacao.objects.filter(etapa__in=etapas).exclude(etapa__in=("concluida", "indeferida")).count()
            filtro_abonos = {"etapa__in": etapas, "aceito_em__isnull": False}
            if "Comandante" in grupos or user.is_superuser or "Administrador" in grupos:
                filtro_abonos.pop("aceito_em__isnull", None)
            pendencias += Abono.objects.filter(**filtro_abonos).exclude(etapa__in=("concluida", "indeferida")).count()

        if user.is_superuser or user.is_staff or "Administrador" in grupos:
            pendencias += SolicitacaoCargaFixa.objects.exclude(etapa__in=("concluida", "encerrada", "indeferida")).count()
        else:
            from .views import _usuario_responsavel_carga_fixa
            etapas_carga = [
                codigo for codigo in ("smp", "corset", "saa", "comandante")
                if _usuario_responsavel_carga_fixa(user, codigo)
            ]
            if etapas_carga:
                pendencias += SolicitacaoCargaFixa.objects.filter(etapa__in=etapas_carga).count()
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
