from django.urls import path
from . import views
urlpatterns = [
    path("administracao/", views.admin_cadastros, name="admin_cadastros"),
    path("administracao/tipos/novo/", views.cadastrar_tipo_solicitacao, name="cadastrar_tipo_solicitacao"),
    path("administracao/tipos/<int:pk>/excluir/", views.excluir_tipo_solicitacao, name="excluir_tipo_solicitacao"),
    path("administracao/usuarios/<int:pk>/excluir/", views.excluir_usuario, name="excluir_usuario"),
    path("administracao/solicitacoes/<int:pk>/excluir/", views.excluir_solicitacao, name="excluir_solicitacao"),
    path("", views.dashboard, name="dashboard"),
    path("solicitacoes/nova/", views.nova_solicitacao, name="nova_solicitacao"),
    path("solicitacoes/<int:pk>/", views.detalhe_solicitacao, name="detalhe_solicitacao"),
    path("solicitacoes/<int:pk>/pdf/", views.pdf_solicitacao, name="pdf_solicitacao"),
    path("abonos/novo/", views.novo_abono, name="novo_abono"),
    path("abonos/aceite/<uuid:token>/", views.aceitar_abono, name="aceitar_abono"),
]
