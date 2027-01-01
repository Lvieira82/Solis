from django.contrib import admin
from .models import Policial, Solicitacao, Abono, RegistroAuditoria, TipoSolicitacao, UnidadeOrganizacional, HistoricoTramitacao, RegistroExclusao
@admin.register(Policial)
class PolicialAdmin(admin.ModelAdmin):
    list_display = ("matricula", "nome_completo", "email_usuario", "unidade", "posto_graduacao")
    search_fields = ("matricula", "user__first_name", "user__last_name", "user__email")
    list_filter = ("unidade",)

    @admin.display(description="Nome")
    def nome_completo(self, obj):
        return obj.user.get_full_name() if obj.user else 'Sem usuário vinculado'

    @admin.display(description="E-mail")
    def email_usuario(self, obj):
        return obj.user.email if obj.user else '—'

admin.site.register(Solicitacao)
admin.site.register(Abono)
@admin.register(RegistroAuditoria)
class RegistroAuditoriaAdmin(admin.ModelAdmin):
    list_display = ("data_hora", "usuario", "acao", "objeto")
    list_filter = ("acao", "data_hora")
    search_fields = ("objeto", "detalhes", "usuario__username", "usuario__first_name", "usuario__last_name")
    readonly_fields = ("usuario", "acao", "objeto", "data_hora", "detalhes")

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False

admin.site.register(TipoSolicitacao)


@admin.register(UnidadeOrganizacional)
class UnidadeOrganizacionalAdmin(admin.ModelAdmin):
    list_display = ("nome", "sigla", "tipo", "superior", "responsavel", "ativa")
    list_filter = ("tipo", "ativa")
    search_fields = ("nome", "sigla")


@admin.register(HistoricoTramitacao)
class HistoricoTramitacaoAdmin(admin.ModelAdmin):
    list_display = ("etapa", "unidade", "responsavel", "iniciado_em", "encerrado_em", "resultado")
    list_filter = ("etapa", "unidade")
    readonly_fields = ("etapa", "unidade", "responsavel", "iniciado_em", "encerrado_em", "resultado", "abono", "solicitacao")


@admin.register(RegistroExclusao)
class RegistroExclusaoAdmin(admin.ModelAdmin):
    list_display = ("tipo_registro", "identificador", "usuario", "criado_em")
    search_fields = ("tipo_registro", "identificador")
    readonly_fields = ("tipo_registro", "identificador", "resumo", "motivo", "criado_em", "usuario")
