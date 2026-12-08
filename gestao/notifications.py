import json
import logging
import os
import re
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

logger = logging.getLogger(__name__)
BREVO_URL = "https://api.brevo.com/v3/whatsapp/sendMessage"


def enviar_whatsapp_modelo(telefone, template_id, parametros=None):
    """
    Envia mensagem transacional por modelo aprovado na Brevo.
    O número deve estar em formato internacional, somente dígitos
    (ex.: 55 + DDD + número). Nunca registra API key ou token em logs.
    """
    api_key = os.getenv("BREVO_API_KEY", "").strip()
    sender = os.getenv("BREVO_WHATSAPP_SENDER", "").strip()
    if not api_key or not sender or not template_id:
        logger.warning("WhatsApp Brevo não configurado: faltam API key, remetente ou modelo.")
        return {"ok": False, "reason": "not_configured"}

    numero = re.sub(r"\D", "", telefone or "")
    if len(numero) in (10, 11):
        numero = "55" + numero
    if not numero.startswith("55") or len(numero) not in (12, 13):
        logger.warning("WhatsApp não enviado: telefone ausente ou fora do padrão internacional.")
        return {"ok": False, "reason": "invalid_phone"}

    payload = {
        "senderNumber": sender,
        "contactNumbers": [numero],
        "templateId": int(template_id),
    }
    if parametros:
        payload["params"] = parametros

    request = Request(
        BREVO_URL,
        data=json.dumps(payload).encode("utf-8"),
        headers={
            "accept": "application/json",
            "content-type": "application/json",
            "api-key": api_key,
        },
        method="POST",
    )
    try:
        with urlopen(request, timeout=15) as response:
            resultado = json.loads(response.read().decode("utf-8") or "{}")
            return {"ok": response.status in (200, 201), "message_id": resultado.get("messageId")}
    except HTTPError as exc:
        logger.error("Brevo recusou mensagem WhatsApp (HTTP %s).", exc.code)
        return {"ok": False, "reason": "provider_error", "status": exc.code}
    except (URLError, TimeoutError, ValueError) as exc:
        logger.error("Falha de comunicação com a API WhatsApp Brevo: %s", type(exc).__name__)
        return {"ok": False, "reason": "connection_error"}


def enviar_email_transacional(destinatario, assunto, texto):
    """Envia e-mail transacional pela API HTTPS da Brevo, sem depender de SMTP."""
    api_key = os.getenv("BREVO_API_KEY", "").strip()
    sender_email = os.getenv("BREVO_SENDER_EMAIL", "").strip()
    sender_name = os.getenv("BREVO_SENDER_NAME", "SOLIS – 95ª CIPM").strip()
    if not api_key or not sender_email:
        logger.warning("E-mail Brevo não configurado: faltam API key ou remetente verificado.")
        return {"ok": False, "reason": "not_configured"}
    payload = {
        "sender": {"name": sender_name, "email": sender_email},
        "to": [{"email": destinatario}],
        "subject": assunto,
        "textContent": texto,
    }
    request = Request(
        "https://api.brevo.com/v3/smtp/email",
        data=json.dumps(payload).encode("utf-8"),
        headers={"accept": "application/json", "content-type": "application/json", "api-key": api_key},
        method="POST",
    )
    try:
        with urlopen(request, timeout=15) as response:
            result = json.loads(response.read().decode("utf-8") or "{}")
            return {"ok": response.status in (200, 201), "message_id": result.get("messageId")}
    except HTTPError as exc:
        logger.error("Brevo recusou e-mail transacional (HTTP %s).", exc.code)
        return {"ok": False, "reason": "provider_error", "status": exc.code}
    except (URLError, TimeoutError, ValueError) as exc:
        logger.error("Falha de comunicação com API de e-mail Brevo: %s", type(exc).__name__)
        return {"ok": False, "reason": "connection_error"}
