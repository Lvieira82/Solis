from django.urls import path
from . import views
urlpatterns = [
    path("administracao/", views.admin_cadastros, name="admin_cadastros"),
    path("administracao/importar-policiais/", views.importar_policiais_csv, name="importar_policiais_csv"),
    path("administracao/tipos/novo/", views.cadastrar_tipo_solicitacao, name="cadastrar_tipo_solicitacao"),
    path("administracao/tipos/<int:pk>/excluir/", views.excluir_tipo_solicitacao, name="excluir_tipo_solicitacao"),
    path("administracao/usuarios/novo/", views.usuario_novo, name="usuario_novo"),
    path("administracao/usuarios/<int:pk>/editar/", views.usuario_editar, name="usuario_editar"),
    path("administracao/usuarios/<int:pk>/reenviar-convite/", views.reenviar_convite_ativacao, name="reenviar_convite_ativacao"),
    path("administracao/usuarios/<int:pk>/desativar/", views.usuario_excluir, name="usuario_excluir"),
    path("administracao/usuarios/<int:pk>/excluir/", views.excluir_usuario, name="excluir_usuario"),
    path("administracao/solicitacoes/<int:pk>/excluir/", views.excluir_solicitacao, name="excluir_solicitacao"),
    path("perfil/", views.perfil, name="perfil"),
    path("", views.dashboard, name="dashboard"),
    path("solicitacoes/nova/", views.nova_solicitacao, name="nova_solicitacao"),
    path("solicitacoes/<int:pk>/", views.detalhe_solicitacao, name="detalhe_solicitacao"),
    path("solicitacoes/<int:pk>/aceite-permuta/", views.aceitar_permutas, name="aceitar_permutas"),
    path("solicitacoes/<int:pk>/assinar/", views.assinar_solicitacao, name="assinar_solicitacao"),
    path("solicitacoes/<int:pk>/pdf/", views.pdf_solicitacao, name="pdf_solicitacao"),
    path("solicitacoes/<int:pk>/anexos/<int:anexo_id>/", views.baixar_anexo_solicitacao, name="baixar_anexo_solicitacao"),
    path("abonos/novo/", views.novo_abono, name="novo_abono"),
    path("abonos/aceite/<uuid:token>/", views.aceitar_abono, name="aceitar_abono"),
]
