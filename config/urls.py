from django.contrib import admin
from django.urls import path, include, re_path
from django.conf import settings
from django.views.static import serve
from django.contrib.auth import views as auth_views
from gestao import views
urlpatterns = [
    path("admin/", admin.site.urls),
    path("accounts/login/", views.login_view, name="login"),
    path("accounts/logout/", views.logout_view, name="logout"),
    path("accounts/password-reset/", views.recuperar_senha, name="password_reset"),
    path("accounts/password-reset/codigo/", views.verificar_codigo_recuperacao, name="password_reset_code"),
    path(
        "accounts/password-reset/enviado/",
        auth_views.PasswordResetDoneView.as_view(
            template_name="registration/password_reset_done.html"
        ),
        name="password_reset_done",
    ),
    path(
        "accounts/password-reset/confirmar/<uidb64>/<token>/",
        auth_views.PasswordResetConfirmView.as_view(
            template_name="gestao/registration/password_reset_confirm.html",
            success_url="/accounts/password-reset/concluido/",
        ),
        name="password_reset_confirm",
    ),
    path(
        "accounts/password-reset/concluido/",
        auth_views.PasswordResetCompleteView.as_view(
            template_name="gestao/registration/password_reset_complete.html"
        ),
        name="password_reset_complete",
    ),
    path("", include("gestao.urls")),
    re_path(r"^media/(?P<path>.*)$", serve, {"document_root": settings.MEDIA_ROOT}),
]
