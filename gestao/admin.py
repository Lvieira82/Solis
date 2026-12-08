from django.contrib import admin
from .models import Policial, Solicitacao, Abono, RegistroAuditoria, TipoSolicitacao
@admin.register(Policial)
class PolicialAdmin(admin.ModelAdmin):
    list_display = ("matricula", "nome_completo", "email_usuario", "unidade", "posto_graduacao")
    search_fields = ("matricula", "user__first_name", "user__last_name", "user__email")
    list_filter = ("unidade",)

    @admin.display(description="Nome")
    def nome_completo(self, obj):
        return obj.user.get_full_name()

    @admin.display(description="E-mail")
    def email_usuario(self, obj):
        return obj.user.email

admin.site.register(Solicitacao)
admin.site.register(Abono)
admin.site.register(RegistroAuditoria)

admin.site.register(TipoSolicitacao)
