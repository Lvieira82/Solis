import json
import logging

from django.core.management import call_command
from django.core.cache import cache
from django.utils.deprecation import MiddlewareMixin

logger = logging.getLogger(__name__)


class AuditoriaAcoesMiddleware(MiddlewareMixin):
    """Audita requisições e executa verificações automáticas sem serviço externo."""

    METODOS = {"POST", "PUT", "PATCH", "DELETE"}
    INTERVALO_VERIFICACAO_ALERTAS = 300  # segundos

    def process_request(self, request):
        # O próprio Web Service verifica os prazos periodicamente durante o uso.
        # O cache evita executar a rotina em todas as requisições.
        if request.path.startswith(("/static/", "/media/")) or request.path == "/favicon.ico":
            return None
        try:
            chave = "solis:ultima_verificacao_alertas_subcomandante"
            if cache.add(chave, "executando", timeout=self.INTERVALO_VERIFICACAO_ALERTAS):
                try:
                    call_command("alertar_subcomandante_spo")
                except Exception:
                    cache.delete(chave)
                    logger.exception("Falha na verificação automática dos alertas de 48 horas.")
        except Exception:
            # A falha da rotina de e-mail nunca deve impedir o acesso ao SOLIS.
            logger.exception("Não foi possível iniciar a verificação automática de alertas.")
        return None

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
            RegistroAuditoria.objects.create(
                usuario=usuario,
                acao=acao,
                objeto=request.path[:120],
                detalhes=json.dumps(detalhes, ensure_ascii=False),
            )
        except Exception:
            logger.exception("Falha ao persistir auditoria da requisição.")
        return response
