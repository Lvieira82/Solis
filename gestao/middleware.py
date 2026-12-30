import json
import logging
from django.utils.deprecation import MiddlewareMixin

logger = logging.getLogger(__name__)

class AuditoriaAcoesMiddleware(MiddlewareMixin):
    """Registra operações mutáveis sem armazenar senhas, tokens ou conteúdo de formulários."""
    METODOS = {"POST", "PUT", "PATCH", "DELETE"}

    def process_response(self, request, response):
        if request.path.startswith(("/static/", "/media/")) or request.path == "/favicon.ico":
            return response
        autenticado = bool(getattr(request, "user", None) and request.user.is_authenticated)
        if request.method not in self.METODOS and not autenticado:
            return response
        try:
            from .models import RegistroAuditoria
            usuario = request.user if autenticado else None
            ip = request.META.get("HTTP_X_FORWARDED_FOR", "").split(",")[0].strip() or request.META.get("REMOTE_ADDR", "")
            detalhes = {
                "metodo": request.method,
                "caminho": request.path,
                "status_http": response.status_code,
                "ip": ip[:64],
                "user_agent": request.META.get("HTTP_USER_AGENT", "")[:255],
                "resultado": "sucesso" if response.status_code < 400 else "falha",
            }
            acao = "Ação de alteração" if request.method in self.METODOS else "Acesso à funcionalidade"
            RegistroAuditoria.objects.create(usuario=usuario, acao=acao,
                objeto=request.path[:120], detalhes=json.dumps(detalhes, ensure_ascii=False))
        except Exception:
            logger.exception("Falha ao persistir auditoria da requisição.")
        return response
