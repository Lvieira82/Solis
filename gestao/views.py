import json
import logging
logger = logging.getLogger(__name__)
import os, re, secrets, hashlib
from datetime import date
from decimal import Decimal
from datetime import timedelta
from django.contrib import messages
from django.contrib.auth.hashers import make_password, check_password
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.db import transaction, models, IntegrityError
from django.db.models import Q
from django.db.models.deletion import ProtectedError, RestrictedError
from django.contrib.auth import authenticate, login, logout, get_user_model
from django.contrib.auth.tokens import default_token_generator
from django.utils.encoding import force_bytes
from django.utils.http import urlsafe_base64_encode
from django.contrib.auth.decorators import login_required
from django.core.mail import send_mail, EmailMessage
from django.http import HttpResponse, HttpResponseForbidden, FileResponse, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils.http import url_has_allowed_host_and_scheme
from django.utils import timezone
from .forms import SolicitacaoForm, AbonoForm
from .models import RegistroExclusao, SolicitacaoCargaFixa, Solicitacao, Abono, Policial, PerfilUsuario, RegistroAuditoria, TipoSolicitacao, CodigoRecuperacaoSenha, AnexoSolicitacao, TramitacaoSolicitacao, CodigoAssinatura, AssinaturaEletronica, HistoricoTramitacao, ConcessaoDispensa, CreditoDispensa, EscalaServico, EscalaPolicial, UtilizacaoDispensa, ImportacaoEscala, CodigoJornada, UnidadeOrganizacional
from .notifications import enviar_whatsapp_modelo

def login_view(request):
    """
    Autentica policiais pela matrícula e permite que superusuários sem
    cadastro na tabela Policial entrem usando o username administrativo.
    """
    if request.user.is_authenticated:
        return redirect("dashboard")

    if request.method == "POST":
        identificador = request.POST.get("matricula", "").strip()
        password = request.POST.get("password", "")
        user = None
        tipo_login = "matrícula"

        # Fluxo normal: matrícula vinculada a um usuário ativo.
        policial = Policial.objects.select_related("user").filter(
            matricula__iexact=identificador,
            user__is_active=True,
        ).first()

        if policial:
            user = authenticate(
                request,
                username=policial.user.get_username(),
                password=password,
            )

        # Acesso administrativo: superusuário pode usar seu username
        # no campo identificado como "Matrícula", mesmo sem vínculo Policial.
        if user is None and identificador:
            usuario_admin = authenticate(
                request,
                username=identificador,
                password=password,
            )
            if usuario_admin and usuario_admin.is_active and usuario_admin.is_superuser:
                user = usuario_admin
                tipo_login = "username administrativo"

        if user:
            login(request, user)
            RegistroAuditoria.objects.create(
                usuario=user,
                acao="Acesso ao SOLIS",
                objeto=f"Login por {tipo_login}: {identificador}",
            )
            destino = request.GET.get("next", "")
            if destino and url_has_allowed_host_and_scheme(
                destino, allowed_hosts={request.get_host()}, require_https=request.is_secure()
            ):
                return redirect(destino)
            return redirect("dashboard")

        messages.error(
            request,
            "Matrícula/usuário ou senha inválida. Policiais devem usar a matrícula; "
            "superusuários podem usar o username administrativo.",
        )

    return render(request, "gestao/login.html")

def recuperar_senha(request):
    """Solicita código temporário de recuperação exclusivamente por e-mail."""
    if request.method == "POST":
        request.session.pop("solis_reset_user_id", None)
        request.session.pop("solis_reset_canal", None)
        email = request.POST.get("email", "").strip()
        User = get_user_model()
        usuario = User.objects.filter(email__iexact=email, is_active=True).first() if "@" in email else None

        # Não revela se o endereço existe no cadastro.
        if usuario and usuario.email:
            limite = timezone.now() - timedelta(minutes=15)
            envios_recent = CodigoRecuperacaoSenha.objects.filter(
                usuario=usuario, criado_em__gte=limite
            ).count()
            if envios_recent < 3:
                CodigoRecuperacaoSenha.objects.filter(
                    usuario=usuario, utilizado=False
                ).update(utilizado=True)
                codigo = f"{secrets.randbelow(1000000):06d}"
                registro = CodigoRecuperacaoSenha.objects.create(
                    usuario=usuario,
                    codigo_hash=make_password(codigo),
                    canal="email",
                    expira_em=timezone.now() + timedelta(minutes=10),
                )
                try:
                    enviado = send_mail(
                        "Código de recuperação de senha – SOLIS",
                        f"Seu código de recuperação é {codigo}. Ele expira em 10 minutos. Não compartilhe este código.",
                        None,
                        [usuario.email],
                        fail_silently=False,
                    ) == 1
                except Exception:
                    logger.exception("Falha no envio Django do código de recuperação por e-mail.")
                    enviado = False
                if not enviado:
                    registro.utilizado = True
                    registro.save(update_fields=["utilizado"])
                else:
                    request.session["solis_reset_user_id"] = usuario.pk
                    request.session["solis_reset_canal"] = "email"
        messages.info(
            request,
            "Se o e-mail corresponder a uma conta ativa, enviaremos as instruções de recuperação para o endereço cadastrado."
        )
        return redirect("password_reset_code")
    return render(request, "gestao/registration/password_reset_form.html")

def verificar_codigo_recuperacao(request):
    user_id = request.session.get("solis_reset_user_id")
    canal = request.session.get("solis_reset_canal")
    if not user_id or canal != "email":
        return redirect("password_reset")
    User = get_user_model()
    usuario = User.objects.filter(pk=user_id, is_active=True).first()
    if not usuario:
        return redirect("password_reset")
    if request.method == "POST":
        codigo = request.POST.get("codigo", "").strip()
        registro = CodigoRecuperacaoSenha.objects.filter(
            usuario=usuario, canal=canal, utilizado=False,
            expira_em__gt=timezone.now(),
        ).first()
        if registro and registro.tentativas < 5 and check_password(codigo, registro.codigo_hash):
            senha = request.POST.get("nova_senha", "")
            confirmacao = request.POST.get("confirmar_senha", "")
            if senha != confirmacao:
                messages.error(request, "As senhas não conferem.")
            else:
                try:
                    validate_password(senha, usuario)
                except ValidationError as exc:
                    for erro in exc.messages:
                        messages.error(request, erro)
                else:
                    with transaction.atomic():
                        usuario.set_password(senha)
                        usuario.save(update_fields=["password"])
                        registro.utilizado = True
                        registro.save(update_fields=["utilizado"])
                        CodigoRecuperacaoSenha.objects.filter(usuario=usuario, utilizado=False).update(utilizado=True)
                        RegistroAuditoria.objects.create(
                            usuario=usuario, acao="Recuperação de senha",
                            objeto=usuario.username, detalhes="Código validado via e-mail",
                        )
                    request.session.pop("solis_reset_user_id", None)
                    request.session.pop("solis_reset_canal", None)
                    messages.success(request, "Senha alterada. Entre com sua matrícula e a nova senha.")
                    return redirect("login")
        else:
            if registro:
                registro.tentativas += 1
                registro.save(update_fields=["tentativas"])
            messages.error(request, "Código inválido, expirado ou limite de tentativas atingido.")
    return render(request, "registration/password_reset_code.html", {"canal": canal})


def logout_view(request):
    if request.user.is_authenticated:
        RegistroAuditoria.objects.create(
            usuario=request.user, acao="Encerramento de sessão",
            objeto=request.user.get_username(), detalhes="Logout realizado."
        )
    logout(request)
    return redirect("login")

@login_required
def perfil(request):
    policial = Policial.objects.filter(user=request.user).first()
    perfil_usuario, _ = PerfilUsuario.objects.get_or_create(usuario=request.user)
    if request.method == "POST":
        email = request.POST.get("email", "").strip()
        senha_atual = request.POST.get("senha_atual", "")
        nova_senha = request.POST.get("nova_senha", "")
        confirmar = request.POST.get("confirmar_senha", "")
        foto = request.FILES.get("foto")
        erros = []
        if email:
            from django.core.validators import validate_email
            try:
                validate_email(email)
            except ValidationError:
                erros.append("Informe um endereço de e-mail válido.")
        if nova_senha or confirmar:
            if not senha_atual or not request.user.check_password(senha_atual):
                erros.append("A senha atual está incorreta.")
            if nova_senha != confirmar:
                erros.append("A nova senha e a confirmação não coincidem.")
            if nova_senha:
                try:
                    validate_password(nova_senha, request.user)
                except ValidationError as exc:
                    erros.extend(exc.messages)
        if foto:
            if not foto.name.lower().endswith((".jpg", ".jpeg", ".png", ".webp")):
                erros.append("Envie uma foto JPG, PNG ou WEBP.")
            if foto.size > 5 * 1024 * 1024:
                erros.append("A foto deve ter no máximo 5 MB.")
        if erros:
            for erro in erros:
                messages.error(request, erro)
        else:
            request.user.email = email
            request.user.save(update_fields=["email"])
            if nova_senha:
                request.user.set_password(nova_senha)
                request.user.save(update_fields=["password"])
                from django.contrib.auth import update_session_auth_hash
                update_session_auth_hash(request, request.user)
            if foto:
                # Salva primeiro o novo arquivo; só remove o anterior depois
                # que o armazenamento confirmou a gravação.
                anterior = perfil_usuario.foto.name if perfil_usuario.foto else ""
                perfil_usuario.foto.save(foto.name, foto, save=False)
                perfil_usuario.save(update_fields=["foto"])
                if policial:
                    policial.foto = perfil_usuario.foto.name
                    policial.save(update_fields=["foto"])
                if anterior and anterior != perfil_usuario.foto.name:
                    try:
                        perfil_usuario.foto.storage.delete(anterior)
                    except Exception:
                        logger.exception("Não foi possível remover a foto antiga do perfil do usuário %s", request.user.pk)
            RegistroAuditoria.objects.create(usuario=request.user, acao="Atualização do próprio perfil", objeto=request.user.username, detalhes="E-mail, senha e/ou foto atualizados pelo próprio usuário.")
            messages.success(request, "Perfil atualizado com sucesso.")
            return redirect("perfil")
    foto_perfil = perfil_usuario.foto if perfil_usuario.foto else (policial.foto if policial and policial.foto else None)
    return render(request, "gestao/perfil.html", {"policial": policial, "perfil_usuario": perfil_usuario, "foto_perfil": foto_perfil})

def _unidade_do_solicitante(usuario):
    policial = Policial.objects.select_related("unidade_organizacional").filter(user=usuario).first()
    return policial.unidade_organizacional if policial else None


def _usuario_pode_analisar_unidade(usuario, unidade):
    if usuario.is_superuser or usuario.groups.filter(name="Administrador").exists():
        return True
    if not unidade:
        return False

    # A lotação funcional do policial é a fonte de vínculo da chefia.
    # O campo UnidadeOrganizacional.responsavel pode não estar preenchido
    # em cadastros anteriores; nesse caso, usa-se a unidade do cadastro Policial.
    policial = Policial.objects.select_related("unidade_organizacional").filter(user=usuario).first()
    unidade_chefiada = policial.unidade_organizacional if policial else None
    if not unidade_chefiada:
        unidade_chefiada = UnidadeOrganizacional.objects.filter(responsavel=usuario, ativa=True).first()
    if not unidade_chefiada:
        return False

    atual = unidade
    while atual:
        if atual.pk == unidade_chefiada.pk:
            return True
        atual = (
            UnidadeOrganizacional.objects.filter(pk=atual.superior_id, ativa=True).first()
            if atual.superior_id else None
        )
    return False

def _usuario_responsavel_spo(usuario):
    """Permite à chefia da SPO consultar detalhes, sem conceder poderes de decisão."""
    grupos = {nome.strip().casefold() for nome in usuario.groups.values_list("name", flat=True)}
    if usuario.is_superuser or usuario.is_staff or "administrador" in grupos:
        return True
    chefe_de_secao = bool({"chefe de seção", "chefe de secao"} & grupos)
    policial = Policial.objects.select_related("unidade_organizacional").filter(user=usuario).first()
    unidade = policial.unidade_organizacional if policial else None
    if not unidade:
        unidade = UnidadeOrganizacional.objects.filter(responsavel=usuario, ativa=True).first()
    if not unidade or not unidade.ativa:
        return False

    sigla = (unidade.sigla or "").strip().casefold().replace(" ", "")
    nome = (unidade.nome or "").strip().casefold()
    eh_spo = sigla == "spo" or "spo" in nome
    return eh_spo and (chefe_de_secao or unidade.responsavel_id == usuario.pk)


def _grupos_etapa(etapa):
    return {
        "spo": {"Chefe de seção", "Chefe de pelotão"},
        "subcomandante": {"Subcomandante"},
        "comandante": {"Comandante"},
    }.get(etapa, set())


def _prazo_spo_expirado(data_aceite):
    return bool(data_aceite and timezone.now() >= data_aceite + timedelta(hours=48))


def _emails_chefia_spo():
    """Obtém somente os e-mails dos responsáveis ativos pela unidade SPO."""
    User = get_user_model()
    unidade_spo = UnidadeOrganizacional.objects.filter(ativa=True).filter(
        Q(sigla__iexact="spo") | Q(nome__icontains="spo")
    ).first()
    if not unidade_spo:
        logger.error("Não foi localizada uma UnidadeOrganizacional ativa da SPO.")
        return []
    usuarios = User.objects.filter(is_active=True).filter(
        Q(pk=unidade_spo.responsavel_id) |
        Q(
            policial__unidade_organizacional=unidade_spo,
            groups__name__in=["Chefe de seção", "Chefe de secao"],
        )
    ).distinct()
    return sorted({u.email.strip() for u in usuarios if u.email and u.email.strip()})


def _notificar_chefia_spo_apos_aceite(tipo, protocolo, link):
    emails = _emails_chefia_spo()
    if not emails:
        logger.error("Aceite %s registrado, mas não há e-mail de responsável ativo da SPO.", protocolo)
        return
    assunto = f"Análise necessária no SOLIS: {tipo} – {protocolo}"
    frase = "Há um abono no SOLIS para sua análise." if tipo == "abono" else "Há uma permuta no SOLIS para sua análise."
    corpo = (
        "Prezado Chefe da SPO,\n\n"
        f"{frase}\n\n"
        f"Protocolo: {protocolo}\n\n"
        "Acesse o processo pelo link abaixo. O sistema solicitará sua matrícula e senha pessoal.\n\n"
        f"{link}\n\n"
        "Atenciosamente,\nSOLIS – 95ª CIPM"
    )
    try:
        enviados = send_mail(assunto, corpo, None, emails, fail_silently=False)
        if enviados != len(emails):
            logger.error("Alerta SPO do protocolo %s enviado para %s de %s destinatários.", protocolo, enviados, len(emails))
    except Exception:
        logger.exception("Falha ao enviar alerta de aceite à SPO para o protocolo %s.", protocolo)


@login_required
@login_required
def nova_carga_fixa(request):
    if request.method == "POST":
        descricao = (request.POST.get("descricao") or "").strip()
        nomes = request.POST.getlist("item_nome[]")
        quantidades = request.POST.getlist("item_quantidade[]")
        itens = []
        for nome, quantidade in zip(nomes, quantidades):
            nome, quantidade = nome.strip(), quantidade.strip()
            if nome or quantidade:
                if not nome or not quantidade.isdigit() or int(quantidade) < 1:
                    messages.error(request, "Informe o material e uma quantidade inteira positiva em cada item.")
                    return render(request, "gestao/carga_fixa_form.html")
                itens.append({"material": nome, "quantidade": int(quantidade)})
        if not itens:
            messages.error(request, "Inclua ao menos um item na solicitação.")
            return render(request, "gestao/carga_fixa_form.html")
        import uuid
        protocolo = f"CFM-{timezone.localtime().strftime('%Y%m%d')}-{uuid.uuid4().hex[:6].upper()}"
        obj = SolicitacaoCargaFixa.objects.create(protocolo=protocolo, solicitante=request.user, descricao=descricao, itens=itens)
        RegistroAuditoria.objects.create(usuario=request.user, acao="Solicitação de carga fixa de material bélico", objeto=obj.protocolo)
        messages.success(request, "Solicitação de carga fixa protocolada e encaminhada à SMP.")
        return redirect("detalhe_carga_fixa", pk=obj.pk)
    return render(request, "gestao/carga_fixa_form.html")


def _usuario_responsavel_carga_fixa(usuario, etapa=None):
    """Autoriza chefias pelo grupo funcional ou pela unidade organizacional vinculada."""
    grupos = {nome.strip().casefold() for nome in usuario.groups.values_list("name", flat=True)}
    if usuario.is_superuser or usuario.is_staff or "administrador" in grupos:
        return True

    atribuicoes = {
        "smp": {"smp", "chefe da smp", "chefe de smp"},
        "corset": {"corset", "chefe da corset", "chefe de corset"},
        "saa": {"sso/rh", "sso", "saa", "chefe do sso/rh", "chefe da sso/rh", "chefe do sso", "chefe da saa"},
        "comandante": {"comandante"},
    }
    etapas = [etapa] if etapa else list(atribuicoes)
    for codigo in etapas:
        papeis = atribuicoes.get(codigo, set())
        if grupos.intersection(papeis):
            return True

    # Compatibilidade com usuários cadastrados como "Chefe de seção":
    # a unidade funcional SMP/CORSET/SSO-RH também identifica a atribuição.
    if "chefe de seção".casefold() in grupos or "chefe de secao" in grupos:
        policial = Policial.objects.select_related("unidade_organizacional").filter(user=usuario).first()
        unidade = policial.unidade_organizacional if policial else None
        if not unidade:
            unidade = UnidadeOrganizacional.objects.filter(responsavel=usuario, ativa=True).first()
        if unidade and unidade.ativa:
            sigla = (unidade.sigla or "").strip().casefold().replace(" ", "")
            nome = (unidade.nome or "").strip().casefold()
            aliases = {
                "smp": {"smp", "seção de material bélico", "secao de material belico"},
                "corset": {"corset"},
                "saa": {"sso", "sso/rh", "ssorh", "saa", "seção de saúde", "secao de saude"},
            }
            for codigo in etapas:
                if codigo == "comandante":
                    continue
                if sigla in aliases.get(codigo, set()) or any(alias in nome for alias in aliases.get(codigo, set())):
                    return True
    return False


@login_required
def minhas_cargas_fixas(request):
    qs = SolicitacaoCargaFixa.objects.select_related("solicitante")
    if not _usuario_responsavel_carga_fixa(request.user):
        qs = qs.filter(solicitante=request.user)
    return render(request, "gestao/carga_fixa_lista.html", {"solicitacoes": qs})


@login_required
def detalhe_carga_fixa(request, pk):
    obj = get_object_or_404(SolicitacaoCargaFixa.objects.select_related("solicitante"), pk=pk)
    grupos = set(request.user.groups.values_list("name", flat=True))
    admin = request.user.is_superuser or request.user.is_staff or "Administrador" in grupos
    atribuicoes = {"smp": "SMP", "corset": "CORSET", "saa": "SSO/RH", "comandante": "Comandante"}
    pode_ver = admin or obj.solicitante_id == request.user.pk or _usuario_responsavel_carga_fixa(request.user)
    if not pode_ver:
        return HttpResponseForbidden("Acesso não autorizado.")
    if request.method == "POST":
        papel = atribuicoes.get(obj.etapa)
        if not (admin or _usuario_responsavel_carga_fixa(request.user, obj.etapa)):
            return HttpResponseForbidden("Seu perfil não está designado para atuar nesta etapa.");
        with transaction.atomic():
            obj = SolicitacaoCargaFixa.objects.select_for_update().get(pk=pk)
            senha_assinatura = request.POST.get("senha_assinatura", "")
            if not senha_assinatura or not request.user.check_password(senha_assinatura):
                messages.error(request, "Senha incorreta. A assinatura não foi registrada.")
                return redirect("detalhe_carga_fixa", pk=pk)
            parecer = (request.POST.get("parecer") or "").strip()
            decisao = (request.POST.get("decisao") or "").strip()
            if obj.etapa == "smp":
                if decisao not in ("sim", "nao") or not parecer:
                    messages.error(request, "Informe a disponibilidade e a justificativa da SMP.")
                    return redirect("detalhe_carga_fixa", pk=pk)
                obj.disponibilidade_smp, obj.parecer_smp = decisao, parecer
                obj.etapa = "corset" if decisao == "sim" else "encerrada"
            elif obj.etapa in ("corset", "saa"):
                criterios = (
                    [
                        "Responde apuração de roubo, furto ou extravio de arma de fogo?",
                        "Efetuou disparo de arma de fogo por negligência, imprudência ou imperícia nos últimos 12 meses?",
                        "Esteve portando arma de fogo alcoolizado, embriagado ou sob efeito de entorpecente nos últimos 12 meses?",
                        "Foi considerado responsável pela perda de armamento da PMBA?",
                        "Portou arma de fogo da PMBA em atividade extraprofissional?",
                        "Possui outro impedimento legal? Se SIM, especificar.",
                    ] if obj.etapa == "corset" else [
                        "Encontra-se no mau comportamento?",
                        "Encontra-se matriculado em curso de formação?",
                        "Possui recomendação médica de proibição ou restrição ao uso de arma de fogo?",
                        "Possui outro impedimento legal? Se SIM, especificar.",
                    ]
                )
                respostas = {}
                for i, criterio in enumerate(criterios):
                    valor = request.POST.get(f"criterio_{i}")
                    if valor not in ("sim", "nao"):
                        messages.error(request, "Responda SIM ou NÃO a todos os critérios antes de encaminhar.")
                        return redirect("detalhe_carga_fixa", pk=pk)
                    especificacao = (request.POST.get(f"especificacao_{i}") or "").strip()
                    if valor == "sim" and i == len(criterios) - 1 and not especificacao:
                        messages.error(request, "Especifique o impedimento legal informado.")
                        return redirect("detalhe_carga_fixa", pk=pk)
                    respostas[str(i)] = {"resposta": valor, "especificacao": especificacao}
                if not parecer:
                    messages.error(request, "Informe o parecer fundamentado da seção.")
                    return redirect("detalhe_carga_fixa", pk=pk)
                registro = {"criterios": respostas, "texto": parecer, "responsavel": request.user.get_full_name() or request.user.get_username(), "registrado_em": timezone.localtime().isoformat()}
                if any(item["resposta"] == "sim" for item in respostas.values()):
                    if obj.etapa == "corset":
                        obj.parecer_corset = registro
                        obj.assinatura_corset = timezone.now()
                    else:
                        obj.parecer_saa = registro
                        obj.assinatura_saa = timezone.now()
                    obj.etapa = "indeferida"
                elif obj.etapa == "corset":
                    obj.parecer_corset = registro
                    obj.assinatura_corset = timezone.now()
                    obj.etapa = "saa"
                else:
                    obj.parecer_saa = registro
                    obj.assinatura_saa = timezone.now()
                    obj.etapa = "comandante"
            elif obj.etapa == "comandante":
                if decisao not in ("sim", "nao") or not parecer:
                    messages.error(request, "Informe a decisão e sua fundamentação.")
                    return redirect("detalhe_carga_fixa", pk=pk)
                obj.decisao_comandante = ("DEFERIDO: " if decisao == "sim" else "INDEFERIDO: ") + parecer
                obj.etapa = "concluida" if decisao == "sim" else "indeferida"
            else:
                return HttpResponseForbidden("Esta solicitação já foi encerrada.")
            assinado_em = timezone.now()
            documento_base = json.dumps({
                "protocolo": obj.protocolo, "etapa": papel, "parecer": parecer,
                "decisao": decisao, "itens": obj.itens, "descricao": obj.descricao,
            }, ensure_ascii=False, sort_keys=True, default=str)
            documento_hash = hashlib.sha256(documento_base.encode("utf-8")).hexdigest()
            registro_hash = hashlib.sha256(
                f"{obj.pk}|{request.user.pk}|{papel}|{documento_hash}|{assinado_em.isoformat()}".encode("utf-8")
            ).hexdigest()
            obj.save()
            RegistroAuditoria.objects.create(
                usuario=request.user, acao="Assinatura eletrônica de carga fixa",
                objeto=obj.protocolo,
                detalhes=json.dumps({
                    "etapa": papel, "nome": request.user.get_full_name() or request.user.username,
                    "matricula": getattr(Policial.objects.filter(user=request.user).first(), "matricula", ""),
                    "assinado_em": assinado_em.isoformat(), "documento_hash": documento_hash,
                    "registro_hash": registro_hash, "ip": request.META.get("REMOTE_ADDR", ""),
                }, ensure_ascii=False)
            )
            RegistroAuditoria.objects.create(usuario=request.user, acao="Tramitação de carga fixa", objeto=obj.protocolo, detalhes=f"Etapa concluída: {papel or 'Administração'}; próxima etapa: {obj.etapa}.")
        if obj.etapa in ("concluida", "indeferida"):
            try:
                from io import BytesIO
                from reportlab.lib import colors
                from reportlab.lib.enums import TA_CENTER
                from reportlab.lib.pagesizes import A4
                from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
                from reportlab.lib.units import mm
                from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle
                from xml.sax.saxutils import escape

                assinaturas = list(RegistroAuditoria.objects.filter(
                    objeto=obj.protocolo, acao="Assinatura eletrônica de carga fixa"
                ).select_related("usuario").order_by("data_hora"))
                buffer = BytesIO()
                doc = SimpleDocTemplate(buffer, pagesize=A4, rightMargin=18*mm, leftMargin=18*mm, topMargin=16*mm, bottomMargin=16*mm)
                styles = getSampleStyleSheet()
                styles.add(ParagraphStyle(name="CentroSolis", parent=styles["Heading2"], alignment=TA_CENTER))
                story = [
                    Paragraph("POLÍCIA MILITAR DA BAHIA – 95ª CIPM", styles["CentroSolis"]),
                    Paragraph("SOLICITAÇÃO DE CARGA FIXA DE MATERIAL BÉLICO", styles["Heading2"]),
                    Paragraph(f"Protocolo: {escape(obj.protocolo)}", styles["Normal"]),
                    Paragraph(f"Solicitante: {escape(obj.solicitante.get_full_name() or obj.solicitante.username)}", styles["Normal"]),
                    Paragraph(f"Justificativa: {escape(obj.descricao or 'Não informada')}", styles["Normal"]),
                    Spacer(1, 6*mm),
                    Paragraph("Materiais solicitados", styles["Heading3"]),
                ]
                dados = [["Material", "Quantidade"]] + [[str(i.get("material", "")), str(i.get("quantidade", ""))] for i in obj.itens]
                tabela = Table(dados, colWidths=[125*mm, 35*mm])
                tabela.setStyle(TableStyle([("GRID",(0,0),(-1,-1),0.5,colors.grey),("BACKGROUND",(0,0),(-1,0),colors.lightgrey),("PADDING",(0,0),(-1,-1),6)]))
                story += [tabela, Spacer(1, 5*mm), Paragraph("Despachos", styles["Heading3"])]
                for rotulo, texto in [
                    ("SMP", obj.parecer_smp),
                    ("CORSET", obj.parecer_corset.get("texto", "")),
                    ("SSO/RH", obj.parecer_saa.get("texto", "")),
                    ("Comando", obj.decisao_comandante),
                ]:
                    if texto:
                        story.append(Paragraph(f"<b>{rotulo}:</b> {escape(str(texto))}", styles["Normal"]))
                        story.append(Spacer(1, 2*mm))
                story.append(Spacer(1, 5*mm))
                story.append(Paragraph("REGISTROS DE ASSINATURA ELETRÔNICA", styles["Heading3"]))
                for assinatura in assinaturas:
                    try:
                        meta = json.loads(assinatura.detalhes)
                    except (TypeError, ValueError):
                        meta = {}
                    story.append(Paragraph(
                        f"<b>{escape(str(meta.get('etapa','')))}</b> — {escape(str(meta.get('nome','')))} "
                        f"(matrícula {escape(str(meta.get('matricula','')))}), "
                        f"{escape(str(meta.get('assinado_em','')))}<br/>"
                        f"Hash do documento: {escape(str(meta.get('documento_hash','')))}<br/>"
                        f"Hash de autenticação: {escape(str(meta.get('registro_hash','')))}",
                        styles["Normal"]
                    ))
                    story.append(Spacer(1, 3*mm))
                doc.build(story)
                pdf_bytes = buffer.getvalue()
                destinatario = (obj.solicitante.email or "").strip()
                if not destinatario:
                    raise ValueError("O solicitante não possui e-mail cadastrado.")

                chefe_smp = Policial.objects.select_related("user").filter(
                    unidade_organizacional__sigla__iexact="smp",
                    user__is_active=True,
                ).exclude(user__email="").first()
                if chefe_smp and (chefe_smp.user.email or "").strip():
                    email_chefe_smp = chefe_smp.user.email.strip()
                else:
                    unidade_smp = UnidadeOrganizacional.objects.filter(
                        sigla__iexact="smp", ativa=True
                    ).select_related("responsavel").first()
                    email_chefe_smp = (
                        unidade_smp.responsavel.email.strip()
                        if unidade_smp and unidade_smp.responsavel and (unidade_smp.responsavel.email or "").strip()
                        else ""
                    )
                if not email_chefe_smp:
                    raise ValueError("Não foi encontrado e-mail cadastrado para a Chefia da SMP.")

                destinatarios = list(dict.fromkeys([destinatario, email_chefe_smp]))
                corpo = (
                    "Prezado(a) Policial,\\n\\n"
                    "A tramitação da sua solicitação foi concluída. Segue em anexo o PDF com os despachos e os registros de assinatura eletrônica.\\n\\n"
                    "Entre em contato com a Chefe do SMP."
                )
                email = EmailMessage(
                    subject=f"Resultado da solicitação de carga fixa {obj.protocolo} – SOLIS",
                    body=corpo,
                    to=destinatarios,
                )
                email.attach(f"{obj.protocolo}.pdf", pdf_bytes, "application/pdf")
                email.send(fail_silently=False)
                RegistroAuditoria.objects.create(
                    usuario=request.user, acao="Envio de PDF final de carga fixa",
                    objeto=obj.protocolo, detalhes=f"PDF com assinaturas enviado para {destinatarios}."
                )
                messages.success(request, "Etapa registrada. PDF final com assinaturas enviado ao e-mail do solicitante.")
            except Exception:
                logger.exception("Falha ao gerar ou enviar PDF final da carga fixa %s.", obj.protocolo)
                messages.error(request, "A etapa foi registrada, mas houve falha no envio do PDF final. Verifique o e-mail cadastrado e os logs do Render.")
        else:
            messages.success(request, "Assinatura autenticada. Etapa registrada e solicitação encaminhada.")
        return redirect("detalhe_carga_fixa", pk=pk)
    policial_solicitante = Policial.objects.filter(user=obj.solicitante).first()
    corset_perguntas = [
        "Responde apuração de Roubo, Furto ou Extravio de Arma de Fogo?",
        "Efetuou disparo de Arma de Fogo por Negligência, Imprudência ou Imperícia nos últimos 12 (doze) meses?",
        "Esteve portando Arma de Fogo alcoolizado, embriagado ou sob efeito de entorpecente nos últimos 12 (doze) meses?",
        "Foi considerado como responsável pela perda de armamento da PMBA?",
        "Portou arma de fogo da PMBA em atividade extraprofissional?",
        "Possui outro impedimento legal? Se SIM, especificar.",
    ]
    saa_perguntas = [
        'Encontra-se no “MAU” Comportamento?',
        "Encontra-se matriculado em Curso de Formação?",
        "Possui Recomendação Médica de Proibição ou restrição ao uso de Arma de Fogo?",
        "Possui outro impedimento legal (se SIM, especificar)?",
    ]
    return render(request, "gestao/carga_fixa_detalhe.html", {
        "obj": obj,
        "policial_solicitante": policial_solicitante,
        "pode_atuar": admin or _usuario_responsavel_carga_fixa(request.user, obj.etapa),
        "papel": atribuicoes.get(obj.etapa),
        "corset_perguntas": corset_perguntas,
        "saa_perguntas": saa_perguntas,
    })


@login_required
def tramitadas(request):
    grupos = set(request.user.groups.values_list('name', flat=True))
    autorizado = request.user.is_staff or request.user.is_superuser or bool(grupos.intersection({'Administrador', 'Chefe de seção', 'Chefe de pelotão', 'Subcomandante', 'Comandante'})) or _usuario_responsavel_carga_fixa(request.user)
    if not autorizado:
        return HttpResponseForbidden('Área exclusiva às chefias e seções da 95ª CIPM.')
    tipo = request.GET.get('tipo', '').strip()
    secao = request.GET.get('secao', '').strip()
    status = request.GET.get('status', '').strip()
    matricula = request.GET.get('matricula', '').strip()
    registros = []
    if not tipo or tipo == 'solicitacao':
        qs = Solicitacao.objects.select_related('solicitante', 'unidade_origem').all()
        if secao: qs = qs.filter(unidade_origem__sigla=secao)
        for obj in qs:
            policial = Policial.objects.filter(user=obj.solicitante).first()
            mat = policial.matricula if policial else obj.solicitante.username
            if matricula and matricula.casefold() not in str(mat).casefold(): continue
            tr = TramitacaoSolicitacao.objects.filter(solicitacao=obj).first()
            situacao = 'Indeferida' if obj.etapa == 'indeferida' or (tr and tr.status_aceite == 'recusada') else ('Deferida' if obj.etapa == 'concluida' and any(x in (obj.decisao_comandante or '').lower() for x in ('defer', 'autoriz', 'aprov')) else ('Concluída' if obj.etapa == 'concluida' else 'Em análise'))
            registros.append({'tipo': obj.tipo, 'tipo_codigo': 'solicitacao', 'secao': obj.unidade_origem.nome if obj.unidade_origem else 'Não informada', 'secao_codigo': obj.unidade_origem.sigla if obj.unidade_origem else '', 'protocolo': obj.protocolo, 'solicitante': obj.solicitante.get_full_name() or obj.solicitante.username, 'matricula': mat, 'data': obj.data_criacao, 'status': situacao, 'url': reverse('detalhe_solicitacao', args=[obj.pk])})
    if not tipo or tipo == 'abono':
        qs = Abono.objects.select_related('solicitante', 'unidade_origem').all()
        if secao: qs = qs.filter(unidade_origem__sigla=secao)
        for obj in qs:
            policial = Policial.objects.filter(user=obj.solicitante).first()
            mat = policial.matricula if policial else obj.solicitante.username
            if matricula and matricula.casefold() not in str(mat).casefold(): continue
            situacao = 'Indeferida' if obj.etapa == 'indeferida' else ('Deferida' if obj.etapa == 'concluida' else 'Em análise')
            registros.append({'tipo': obj.get_tipo_display(), 'tipo_codigo': 'abono', 'secao': obj.unidade_origem.nome if obj.unidade_origem else 'Não informada', 'secao_codigo': obj.unidade_origem.sigla if obj.unidade_origem else '', 'protocolo': obj.protocolo, 'solicitante': obj.solicitante.get_full_name() or obj.solicitante.username, 'matricula': mat, 'data': obj.data_criacao, 'status': situacao, 'url': reverse('detalhe_abono', args=[obj.pk])})
    if not tipo or tipo == 'carga_fixa':
        qs = SolicitacaoCargaFixa.objects.select_related('solicitante').all()
        etapas_secao = {'smp': 'SMP', 'corset': 'CORSET', 'saa': 'SSO/RH', 'comandante': 'Comando'}
        for obj in qs:
            policial = Policial.objects.filter(user=obj.solicitante).first()
            mat = policial.matricula if policial else obj.solicitante.username
            if matricula and matricula.casefold() not in str(mat).casefold(): continue
            nome_secao = etapas_secao.get(obj.etapa, 'Finalizada')
            if secao and secao != 'carga_fixa' and secao.casefold() not in {'smp': 'smp', 'corset': 'corset', 'saa': 'sso/rh', 'sso': 'sso/rh', 'comando': 'comando'}.get(secao.casefold(), nome_secao.casefold()): continue
            situacao = 'Indeferida' if obj.etapa in ('indeferida', 'encerrada') else ('Deferida' if obj.etapa == 'concluida' and (obj.decisao_comandante or '').upper().startswith('DEFERIDO') else ('Concluída' if obj.etapa == 'concluida' else 'Em análise'))
            registros.append({'tipo': 'Carga fixa de material bélico', 'tipo_codigo': 'carga_fixa', 'secao': nome_secao, 'secao_codigo': nome_secao.casefold(), 'protocolo': obj.protocolo, 'solicitante': obj.solicitante.get_full_name() or obj.solicitante.username, 'matricula': mat, 'data': obj.criada_em, 'status': situacao, 'url': reverse('detalhe_carga_fixa', args=[obj.pk])})
    if status: registros = [r for r in registros if r['status'].casefold() == status.casefold()]
    registros.sort(key=lambda r: r['data'], reverse=True)
    secoes = list(UnidadeOrganizacional.objects.filter(ativa=True).order_by('nome').values_list('sigla', 'nome'))
    return render(request, 'gestao/tramitadas.html', {'registros': registros, 'secoes': secoes, 'f_tipo': tipo, 'f_secao': secao, 'f_status': status, 'f_matricula': matricula})


@login_required
def analisar_solicitacoes(request):
    grupos = set(request.user.groups.values_list("name", flat=True))
    etapas = [etapa for etapa, nomes in [
        ("spo", {"Chefe de seção", "Chefe de pelotão"}),
        ("subcomandante", {"Subcomandante"}),
        ("comandante", {"Comandante"}),
    ] if grupos.intersection(nomes)]
    administrador = request.user.is_superuser or request.user.is_staff or "Administrador" in grupos
    comandante = "Comandante" in grupos
    if administrador:
        etapas = ["spo", "subcomandante", "comandante"]
    elif _usuario_responsavel_spo(request.user) and "spo" not in etapas:
        etapas.append("spo")

    # Carga fixa aparece nesta fila somente para a chefia responsável pela etapa atual.
    carga_fixa_pendente = SolicitacaoCargaFixa.objects.none()
    if administrador:
        carga_fixa_pendente = SolicitacaoCargaFixa.objects.exclude(etapa__in=("concluida", "encerrada", "indeferida"))
    else:
        etapas_carga = [codigo for codigo in ("smp", "corset", "saa", "comandante")
                        if _usuario_responsavel_carga_fixa(request.user, codigo)]
        if etapas_carga:
            carga_fixa_pendente = SolicitacaoCargaFixa.objects.filter(etapa__in=etapas_carga)

    if not etapas and not carga_fixa_pendente.exists():
        return HttpResponseForbidden("Seu perfil não possui atribuição para analisar solicitações.")

    etapas_ativas = ("spo", "subcomandante", "comandante")
    etapas_visiveis = [etapa for etapa in etapas if etapa in etapas_ativas]
    if comandante or administrador:
        etapas_visiveis = list(etapas_ativas)
    pendentes = (
        Solicitacao.objects.filter(etapa__in=etapas_visiveis)
        .select_related("solicitante", "unidade_origem")
        .order_by("data_criacao")
        .exclude(etapa__in=("concluida", "indeferida"))
        .exclude(tramitacao__status_aceite="recusada")
    ) if etapas_visiveis else Solicitacao.objects.none()

    abonos_filtro = {"etapa__in": etapas_visiveis}
    if not (comandante or administrador):
        abonos_filtro["aceito_em__isnull"] = False
    abonos_pendentes = (
        Abono.objects.filter(Q(**abonos_filtro) | Q(etapa="aguardando_aceite")) if comandante else Abono.objects.filter(**abonos_filtro)
    ).exclude(etapa__in=("concluida", "indeferida")).select_related("solicitante", "unidade_origem").order_by("data_criacao") if etapas_visiveis else Abono.objects.none()

    if "spo" in etapas and not administrador and not comandante:
        policial_chefe = Policial.objects.select_related("unidade_organizacional").filter(user=request.user).first()
        unidade_funcional = policial_chefe.unidade_organizacional if policial_chefe else None
        unidades_chefiadas = list(UnidadeOrganizacional.objects.filter(responsavel=request.user, ativa=True).values("id", "tipo"))
        if unidade_funcional and not any(item["id"] == unidade_funcional.pk for item in unidades_chefiadas):
            unidades_chefiadas.append({"id": unidade_funcional.pk, "tipo": unidade_funcional.tipo})
        unidades_ids = {unidade["id"] for unidade in unidades_chefiadas}
        secoes_ids = {unidade["id"] for unidade in unidades_chefiadas if unidade["tipo"] == "secao"}
        if secoes_ids:
            hierarquia = list(UnidadeOrganizacional.objects.filter(ativa=True).values_list("id", "superior_id"))
            alterado = True
            while alterado:
                alterado = False
                for unidade_id, superior_id in hierarquia:
                    if superior_id in unidades_ids and unidade_id not in unidades_ids:
                        unidades_ids.add(unidade_id)
                        alterado = True
        pendentes = pendentes.filter(unidade_origem_id__in=unidades_ids)
        abonos_pendentes = abonos_pendentes.filter(unidade_origem_id__in=unidades_ids)

    # Após 48 horas do aceite, o Subcomandante recebe na fila os processos
    # ainda parados na SPO, podendo atuar em substituição formal.
    if "Subcomandante" in grupos and not administrador:
        limite_spo = timezone.now() - timedelta(hours=48)
        permutas_vencidas = Solicitacao.objects.filter(
            etapa="spo", tipo__icontains="permuta",
            tramitacao__status_aceite="aceita",
            tramitacao__aceite_em__lte=limite_spo,
        ).select_related("solicitante", "unidade_origem")
        abonos_vencidos = Abono.objects.filter(
            etapa="spo", aceito_em__lte=limite_spo,
        ).select_related("solicitante", "unidade_origem")
        pendentes = (pendentes | permutas_vencidas).distinct()
        abonos_pendentes = (abonos_pendentes | abonos_vencidos).distinct()

    total = pendentes.count() + abonos_pendentes.count() + carga_fixa_pendente.count()
    return render(request, "gestao/analisar_solicitacoes.html", {
        "solicitacoes_pendentes": pendentes,
        "abonos_pendentes": abonos_pendentes,
        "cargas_fixas_pendentes": carga_fixa_pendente,
        "total_pendentes": total,
    })


@login_required
def detalhe_abono(request, pk):
    obj = get_object_or_404(Abono.objects.select_related("solicitante", "unidade_origem"), pk=pk)
    unidade = obj.unidade_origem
    etapas_grupos = {"spo": {"Chefe de seção", "Chefe de pelotão"}, "subcomandante": {"Subcomandante"}, "comandante": {"Comandante"}}
    grupos = set(request.user.groups.values_list("name", flat=True))
    substitui_spo = (
        obj.etapa == "spo" and "Subcomandante" in grupos
        and bool(obj.alerta_subcomandante_enviado_em)
        and _prazo_spo_expirado(obj.aceito_em)
    )
    pode = ("Comandante" in grupos and obj.etapa in ("spo", "subcomandante", "comandante") and bool(obj.aceito_em)) or substitui_spo or (obj.etapa in etapas_grupos and (
        bool(grupos.intersection(etapas_grupos[obj.etapa])) if obj.etapa != "spo"
        else _usuario_pode_analisar_unidade(request.user, unidade)
    ))
    pode_ver_comandante = "Comandante" in grupos and obj.etapa in ("aguardando_aceite", "spo", "subcomandante", "comandante")
    if not (pode or pode_ver_comandante or request.user.is_staff or obj.solicitante_id == request.user.pk or _usuario_responsavel_spo(request.user)):
        return HttpResponseForbidden("Acesso não autorizado.")
    return render(request, "gestao/detalhe_abono.html", {
        "obj": obj,
        "pode_analisar": pode,
        "substituicao_disponivel": substitui_spo,
        "prazo_spo_expirado": bool(obj.alerta_subcomandante_enviado_em and _prazo_spo_expirado(obj.aceito_em)),
    })



@login_required
def pdf_abono(request, pk):
    """Gera o documento PDF de abono com dados e histórico de tramitação."""
    obj = get_object_or_404(
        Abono.objects.select_related("solicitante", "unidade_origem"),
        pk=pk,
    )
    participa = HistoricoTramitacao.objects.filter(
        abono=obj, responsavel=request.user
    ).exists()
    if not (request.user.is_staff or obj.solicitante_id == request.user.pk or participa):
        return HttpResponseForbidden("Acesso não autorizado.")

    try:
        from io import BytesIO
        from xml.sax.saxutils import escape
        from django.contrib.staticfiles import finders
        from reportlab.lib.enums import TA_CENTER, TA_JUSTIFY
        from reportlab.lib import colors
        from reportlab.lib.pagesizes import A4
        from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
        from reportlab.lib.units import mm
        from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, HRFlowable, Image, Table, TableStyle
    except ImportError:
        return HttpResponse("Biblioteca de geração de PDF indisponível no servidor.", status=503)

    def safe(value):
        return escape(str(value or "Não informado"))

    try:
        historico = list(
            HistoricoTramitacao.objects.filter(abono=obj)
            .select_related("responsavel", "unidade")
            .order_by("iniciado_em", "id")
        )
        assinaturas_decisao = list(RegistroAuditoria.objects.filter(
            objeto=f"Abono {obj.protocolo}",
            acao="Assinatura eletrônica de decisão de abono",
        ).select_related("usuario").order_by("data_hora"))
        styles = getSampleStyleSheet()
        styles.add(ParagraphStyle(
            name="AbonoCabecalho", parent=styles["Title"],
            fontName="Helvetica-Bold", fontSize=13, leading=16,
            alignment=TA_CENTER, spaceAfter=4,
        ))
        styles.add(ParagraphStyle(
            name="AbonoSub", parent=styles["Normal"],
            fontName="Helvetica-Bold", fontSize=9, leading=12,
            alignment=TA_CENTER, spaceAfter=2,
        ))
        styles.add(ParagraphStyle(
            name="AbonoCorpo", parent=styles["BodyText"],
            fontName="Helvetica", fontSize=9, leading=14,
            alignment=TA_JUSTIFY, spaceAfter=6,
        ))
        styles.add(ParagraphStyle(
            name="AbonoPequeno", parent=styles["Normal"],
            fontName="Helvetica", fontSize=8, leading=11,
        ))

        buffer = BytesIO()
        doc = SimpleDocTemplate(
            buffer, pagesize=A4, rightMargin=20*mm, leftMargin=20*mm,
            topMargin=15*mm, bottomMargin=18*mm,
            title=f"Abono {obj.protocolo}", author="SOLIS - 95ª CIPM",
        )
        story = []
        logo_path = finders.find("logos/brasao_95cipm.webp")
        if logo_path:
            logo = Image(logo_path, width=24*mm, height=24*mm, kind="proportional")
            logo.hAlign = "CENTER"
            story.extend([logo, Spacer(1, 5)])
        story.extend([
            Paragraph("POLÍCIA MILITAR DA BAHIA", styles["AbonoCabecalho"]),
            Paragraph("COMANDO DE POLICIAMENTO DA REGIÃO LITORAL NORTE", styles["AbonoSub"]),
            Paragraph("95ª CIPM / CATU", styles["AbonoSub"]),
            Spacer(1, 9),
            HRFlowable(width="100%", thickness=1, color=colors.HexColor("#907c64")),
            Spacer(1, 12),
            Paragraph("SOLICITAÇÃO DE ABONO DE SERVIÇO", styles["AbonoCabecalho"]),
            Paragraph(f"<b>PROTOCOLO:</b> {safe(obj.protocolo)}", styles["Normal"]),
            Paragraph(f"<b>DATA DO REGISTRO:</b> {timezone.localtime(obj.data_criacao).strftime('%d/%m/%Y %H:%M')}", styles["Normal"]),
            Spacer(1, 9),
            Paragraph("<b>1. IDENTIFICAÇÃO</b>", styles["Heading3"]),
            Paragraph(f"<b>Solicitante:</b> {safe(obj.solicitante.get_full_name() or obj.solicitante.get_username())}", styles["Normal"]),
            Paragraph(f"<b>Matrícula do solicitante:</b> {safe(Policial.objects.filter(user=obj.solicitante).values_list('matricula', flat=True).first() or obj.solicitante.get_username())}", styles["Normal"]),
            Paragraph(f"<b>Policial indicado:</b> {safe(obj.nome_solicitado)}", styles["Normal"]),
            Paragraph(f"<b>Matrícula do indicado:</b> {safe(obj.matricula_solicitado)}", styles["Normal"]),
            Paragraph(f"<b>Unidade de origem:</b> {safe(obj.unidade_origem)}", styles["Normal"]),
            Paragraph(f"<b>Modalidade:</b> {safe(obj.get_tipo_display())}", styles["Normal"]),
            Paragraph(f"<b>Data do serviço:</b> {obj.data_servico.strftime('%d/%m/%Y') if obj.data_servico else 'Não informada'}", styles["Normal"]),
            Spacer(1, 9),
            Paragraph("<b>2. DADOS DO SERVIÇO / MOTIVO</b>", styles["Heading3"]),
            Paragraph(safe(obj.dados_servico).replace("\n", "<br/>"), styles["AbonoCorpo"]),
            Spacer(1, 8),
            Paragraph("<b>3. MANIFESTAÇÕES E DECISÃO</b>", styles["Heading3"]),
        ])

        pareceres = [
            ("Chefe responsável / SPO", obj.parecer_chefe),
            ("Subcomandante", obj.parecer_subcomandante),
            ("Comandante", obj.decisao_comandante),
        ]
        for titulo, parecer in pareceres:
            story.append(Paragraph(f"<b>{titulo}:</b>", styles["Normal"]))
            story.append(Paragraph(safe(parecer).replace("\n", "<br/>"), styles["AbonoCorpo"]))

        story.append(Spacer(1, 5))
        story.append(Paragraph("<b>4. HISTÓRICO DE TRAMITAÇÃO</b>", styles["Heading3"]))
        dados = [["Etapa", "Responsável", "Resultado", "Data"]]
        for item in historico:
            responsavel = (
                item.responsavel.get_full_name() or item.responsavel.get_username()
                if item.responsavel else "Não identificado"
            )
            data_evento = timezone.localtime(item.encerrado_em or item.iniciado_em).strftime("%d/%m/%Y %H:%M")
            dados.append([
                item.get_etapa_display() if hasattr(item, "get_etapa_display") else item.etapa,
                responsavel,
                item.resultado,
                data_evento,
            ])
        tabela = Table(dados, colWidths=[34*mm, 53*mm, 35*mm, 38*mm], repeatRows=1)
        tabela.setStyle(TableStyle([
            ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#e8e3dc")),
            ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
            ("FONTNAME", (0, 1), (-1, -1), "Helvetica"),
            ("FONTSIZE", (0, 0), (-1, -1), 7),
            ("LEADING", (0, 0), (-1, -1), 9),
            ("GRID", (0, 0), (-1, -1), 0.4, colors.grey),
            ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ("LEFTPADDING", (0, 0), (-1, -1), 5),
            ("RIGHTPADDING", (0, 0), (-1, -1), 5),
            ("TOPPADDING", (0, 0), (-1, -1), 5),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
        ]))
        story.extend([tabela, Spacer(1, 12)])
        status = "DEFERIDO" if obj.etapa == "concluida" else ("INDEFERIDO" if obj.etapa == "indeferida" else obj.get_status_display() if hasattr(obj, "get_status_display") else obj.status)
        story.append(Paragraph("<b>5. ASSINATURAS ELETRÔNICAS DOS RESPONSÁVEIS</b>", styles["Heading3"]))
        for assinatura_decisao in assinaturas_decisao:
            detalhes_assinatura = assinatura_decisao.detalhes or ""
            import re as _re
            def _campo_assinatura(chave, detalhes=detalhes_assinatura):
                correspondencia = _re.search(r"(?:^|; )" + _re.escape(chave) + r": ([^;]+)", detalhes)
                return correspondencia.group(1) if correspondencia else "Não informado"
            story.extend([
                Paragraph(f"<b>{safe(assinatura_decisao.usuario.get_full_name() or assinatura_decisao.usuario.get_username())}</b>", styles["AbonoCorpo"]),
                Paragraph(f"Função: {safe(_campo_assinatura('função'))}<br/>Posto/graduação: {safe(_campo_assinatura('posto/graduação'))}<br/>Assinado em: {timezone.localtime(assinatura_decisao.data_hora).strftime('%d/%m/%Y às %H:%M:%S')}<br/>Hash do documento (SHA-256): {safe(_campo_assinatura('documento_sha256'))}<br/>Hash da assinatura (SHA-256): {safe(_campo_assinatura('assinatura_sha256'))}", styles["AbonoPequeno"]),
                Spacer(1, 8),
            ])
        if not assinaturas_decisao:
            story.append(Paragraph("Ainda não há decisão autenticada registrada.", styles["AbonoPequeno"]))
        story.extend([
            Paragraph(f"<b>SITUAÇÃO FINAL:</b> {safe(status)}", styles["Normal"]),
            Spacer(1, 10),
            Paragraph(
                "Documento gerado pelo SOLIS. Quando indicado, a decisão da SPO possui registro eletrônico de autoria, data/hora e integridade.",
                styles["AbonoPequeno"],
            ),
            Paragraph(f"Gerado em {timezone.localtime(timezone.now()).strftime('%d/%m/%Y às %H:%M:%S')}.", styles["AbonoPequeno"]),
        ])
        doc.build(story)
        pdf = buffer.getvalue()
        if not pdf.startswith(b"%PDF-"):
            raise ValueError("O gerador não produziu um PDF válido.")
    except Exception:
        logger.exception("Erro ao gerar PDF do abono %s", obj.pk)
        return HttpResponse("Não foi possível gerar o PDF deste abono. O erro foi registrado.", status=500)

    response = HttpResponse(pdf, content_type="application/pdf")
    response["Content-Disposition"] = f'inline; filename="SOLIS_ABONO_{str(obj.protocolo)}.pdf"'
    return response


def _gerar_pdf_email(obj, tipo_documento):
    """Gera PDF oficial internamente para anexar à comunicação final."""
    from django.test import RequestFactory
    request = RequestFactory().get("/")
    request.user = obj.solicitante
    resposta = pdf_solicitacao(request, obj.pk) if tipo_documento == "solicitacao" else pdf_abono(request, obj.pk)
    if getattr(resposta, "status_code", 500) != 200:
        raise RuntimeError("Falha ao gerar PDF do protocolo " + str(obj.protocolo))
    conteudo = getattr(resposta, "content", b"")
    if not conteudo.startswith(b"%PDF-"):
        raise RuntimeError("PDF inválido para o protocolo " + str(obj.protocolo))
    return conteudo


def _notificar_resultado_com_pdf(destinatarios, assunto, protocolo, tipo, dados_servico, status_final, obj, tipo_documento):
    try:
        pdf = _gerar_pdf_email(obj, tipo_documento)
        _enviar_email_resultado_final(destinatarios, assunto, protocolo, tipo, dados_servico, status_final, pdf)
    except Exception:
        logger.exception("Falha ao gerar/anexar/enviar PDF do resultado final do protocolo %s", protocolo)


def _enviar_email_resultado_final(destinatarios, assunto, protocolo, tipo, dados_servico, status_final, pdf_bytes=None):
    """Notifica as partes envolvidas quando uma solicitação recebe decisão final."""
    emails = sorted({(email or "").strip() for email in destinatarios if (email or "").strip()})
    if not emails:
        logger.warning("Solicitação %s finalizada sem destinatários de e-mail.", protocolo)
        return
    corpo = (
        "Prezado(a),\n\n"
        "A solicitação registrada no SOLIS recebeu decisão final.\n\n"
        f"Protocolo: {protocolo}\n"
        f"Modalidade: {tipo}\n"
        f"Dados do serviço: {dados_servico}\n"
        f"Status final: {status_final}\n\n"
        "Esta mensagem é uma comunicação automática do SOLIS – 95ª CIPM."
    )
    try:
        mensagem = EmailMessage(assunto, corpo, None, emails)
        if pdf_bytes:
            nome_arquivo = "SOLIS_" + str(protocolo).replace(".", "_") + ".pdf"
            mensagem.attach(nome_arquivo, pdf_bytes, "application/pdf")
        enviados = mensagem.send(fail_silently=False)
        if enviados != len(emails):
            logger.warning("Notificação final do protocolo %s: %s de %s destinatários enviados.", protocolo, enviados, len(emails))
    except Exception:
        logger.exception("Falha ao enviar notificação final do protocolo %s.", protocolo)


def decidir_abono(request, pk):
    if request.method != "POST":
        return HttpResponseForbidden("Ação não permitida.")
    senha = request.POST.get("senha", "")
    if not senha or not request.user.check_password(senha):
        messages.error(request, "Senha do sistema incorreta. A decisão não foi registrada.")
        return redirect("detalhe_abono", pk=pk)
    with transaction.atomic():
        obj = get_object_or_404(Abono.objects.select_for_update(of=("self",)).select_related("unidade_origem"), pk=pk)
        etapa = obj.etapa
        grupos = set(request.user.groups.values_list("name", flat=True))
        fluxo_exclusivo_spo = True
        decisor_comandante = "Comandante" in grupos and not fluxo_exclusivo_spo
        if etapa != "spo":
            return HttpResponseForbidden("Abono é decidido exclusivamente pela SPO; não há etapa de Comandante.")
        substitui_spo = (
            etapa == "spo"
            and "Subcomandante" in grupos
            and bool(obj.alerta_subcomandante_enviado_em)
            and _prazo_spo_expirado(obj.aceito_em)
        )
        if etapa not in ("spo", "subcomandante", "comandante"):
            messages.error(request, "Processo encerrado. Nenhuma nova tramitação ou decisão é permitida.")
            return redirect("detalhe_abono", pk=pk)
        if not obj.aceito_em:
            return HttpResponseForbidden("Abono ainda não aceito ou fora de etapa de análise.")
        if decisor_comandante or substitui_spo:
            autorizado = True
        elif etapa == "spo":
            autorizado = _usuario_responsavel_spo(request.user) or _usuario_pode_analisar_unidade(request.user, obj.unidade_origem)
        else:
            autorizado = bool(grupos.intersection(_grupos_etapa(etapa)))
        if not autorizado:
            return HttpResponseForbidden("Você não pode analisar esta etapa.")
        decisao = request.POST.get("decisao", "").strip()
        parecer = request.POST.get("parecer", "").strip()
        if decisao not in ("autorizar", "negar") or not parecer:
            messages.error(request, "Informe a decisão e o parecer.")
            return redirect("detalhe_abono", pk=pk)
        if decisor_comandante:
            obj.decisao_comandante = ("DEFERIDO: " if decisao == "autorizar" else "INDEFERIDO: ") + parecer
            proxima = "concluida"
        elif substitui_spo:
            obj.parecer_subcomandante = (
                "SUBSTITUIÇÃO DA SPO APÓS 48 HORAS: " +
                ("DEFERIDO: " if decisao == "autorizar" else "INDEFERIDO: ") + parecer
            )
            proxima = "concluida"
        elif etapa == "spo":
            obj.parecer_chefe = ("DEFERIDO: " if decisao == "autorizar" else "INDEFERIDO: ") + parecer
            proxima = "concluida"
        elif etapa == "subcomandante":
            obj.parecer_subcomandante = parecer
            proxima = "comandante"
        else:
            obj.decisao_comandante = ("DEFERIDO: " if decisao == "autorizar" else "INDEFERIDO: ") + parecer
            proxima = "concluida"
        obj.etapa = proxima if decisao == "autorizar" else "indeferida"
        obj.status = "concluida" if obj.etapa == "concluida" else ("indeferido" if obj.etapa == "indeferida" else obj.status)
        obj.save()
        HistoricoTramitacao.objects.create(
            abono=obj, etapa=etapa, unidade=obj.unidade_origem,
            responsavel=request.user, resultado=decisao,
            encerrado_em=timezone.now(),
        )
        RegistroAuditoria.objects.create(
            usuario=request.user, acao="Análise de abono",
            objeto=f"Abono {obj.protocolo}",
            detalhes=f"Etapa {etapa}; decisão {decisao}; parecer: {parecer}",
        )
        nome_assinante = request.user.get_full_name() or request.user.get_username()
        policial_assinante = Policial.objects.filter(user=request.user).first()
        posto_assinante = policial_assinante.posto_graduacao if policial_assinante else ""
        papel_assinante = (
            "Comandante" if decisor_comandante or etapa == "comandante"
            else "Subcomandante em substituição à SPO (após 48 horas)" if substitui_spo
            else "Subcomandante" if etapa == "subcomandante"
            else "Chefe da SPO"
        )
        instante_assinatura = timezone.now()
        documento_hash = hashlib.sha256(
            f"{obj.protocolo}|{obj.tipo}|{obj.dados_servico}|{etapa}|{decisao}|{parecer}".encode("utf-8")
        ).hexdigest()
        base_assinatura = (
            f"{obj.pk}|{request.user.pk}|{papel_assinante}|{nome_assinante}|"
            f"{posto_assinante}|{documento_hash}|{instante_assinatura.isoformat()}"
        )
        hash_assinatura = hashlib.sha256(base_assinatura.encode("utf-8")).hexdigest()
        RegistroAuditoria.objects.create(
            usuario=request.user,
            acao="Assinatura eletrônica de decisão de abono",
            objeto=f"Abono {obj.protocolo}",
            detalhes=(
                f"Responsável: {nome_assinante}; função: {papel_assinante}; "
                f"posto/graduação: {posto_assinante or 'Não informado'}; "
                f"decisão: {decisao}; assinado_em: {instante_assinatura.isoformat()}; "
                f"documento_sha256: {documento_hash}; assinatura_sha256: {hash_assinatura}"
            ),
            data_hora=instante_assinatura,
        )
        status_final = "INDEFERIDA" if decisao == "negar" else ("DEFERIDA" if decisor_comandante or etapa in ("spo", "comandante") else None)
        if status_final:
            destinatarios = [obj.solicitante.email, obj.email_solicitado]
            dados_servico = f"Data: {obj.data_servico:%d/%m/%Y}; descrição: {obj.dados_servico}" if obj.data_servico else obj.dados_servico
            abono_id = obj.pk
            protocolo = obj.protocolo
            tipo = obj.get_tipo_display()
            assunto = f"Resultado do abono de serviço – Protocolo {protocolo}"
            transaction.on_commit(lambda: _notificar_resultado_com_pdf(
                destinatarios, assunto, protocolo, tipo, dados_servico, status_final,
                Abono.objects.select_related("solicitante").get(pk=abono_id), "abono",
            ))
    messages.success(
        request,
        "Abono deferido e encerrado pela SPO." if decisao == "autorizar" and etapa == "spo"
        else "Abono deferido e encerrado pelo Subcomandante em substituição à SPO." if decisao == "autorizar" and substitui_spo
        else "Abono deferido pelo Comandante." if decisao == "autorizar"
        else "Abono indeferido."
    )
    return redirect("analisar_solicitacoes")


@login_required
def decidir_solicitacao(request, pk):
    if request.method != "POST":
        return HttpResponseForbidden("Ação não permitida.")

    senha = request.POST.get("senha", "")
    if not senha or not request.user.check_password(senha):
        messages.error(request, "Senha do sistema incorreta. O parecer não foi registrado.")
        return redirect("detalhe_solicitacao", pk=pk)

    decisao = (request.POST.get("decisao") or "").strip().lower()
    parecer = (request.POST.get("parecer") or "").strip()
    if decisao not in ("autorizar", "negar") or not parecer:
        messages.error(request, "Selecione autorizar ou negar e informe o parecer.")
        return redirect("detalhe_solicitacao", pk=pk)

    try:
        with transaction.atomic():
            obj = get_object_or_404(
                Solicitacao.objects.select_for_update(of=("self",)).select_related("solicitante", "unidade_origem"),
                pk=pk,
            )
            etapa = obj.etapa
            grupos = set(request.user.groups.values_list("name", flat=True))
            tipo_normalizado = (obj.tipo or "").strip().casefold()
            eh_permuta = "permuta" in tipo_normalizado
            eh_abono = tipo_normalizado == "abono de serviço"
            encerra_na_spo = tipo_normalizado.startswith("dispensa por apreensão")
            fluxo_exclusivo_spo = eh_permuta or eh_abono or encerra_na_spo
            decisor_comandante = "Comandante" in grupos and not fluxo_exclusivo_spo
            if fluxo_exclusivo_spo and etapa != "spo":
                return HttpResponseForbidden("Esta modalidade é decidida exclusivamente pela SPO; não há etapa de Comandante.")
            if etapa not in ("spo", "subcomandante", "comandante"):
                messages.error(request, "Processo encerrado. Nenhuma nova tramitação ou decisão é permitida.")
                return redirect("detalhe_solicitacao", pk=pk)
            tramitacao_atual = TramitacaoSolicitacao.objects.filter(solicitacao=obj).first()
            substitui_spo = (
                etapa == "spo"
                and "Subcomandante" in grupos
                and bool(obj.alerta_subcomandante_enviado_em)
                and (
                    (tramitacao_atual is not None and tramitacao_atual.status_aceite == "aceita" and _prazo_spo_expirado(tramitacao_atual.aceite_em))
                    or (encerra_na_spo and _prazo_spo_expirado(obj.data_criacao))
                )
            )
            autorizado = decisor_comandante or substitui_spo or (
                (_usuario_responsavel_spo(request.user) or _usuario_pode_analisar_unidade(request.user, obj.unidade_origem))
                if etapa == "spo" else bool(grupos.intersection(_grupos_etapa(etapa)))
            )
            if decisor_comandante and tramitacao_atual and tramitacao_atual.exige_aceite and tramitacao_atual.status_aceite != "aceita":
                return HttpResponseForbidden("A decisão do Comandante ficará disponível após o aceite do policial indicado.")
            if not autorizado:
                return HttpResponseForbidden("Você não pode analisar esta etapa.")

            decisao_final_na_spo = eh_permuta or eh_abono or encerra_na_spo

            if decisao == "autorizar" and (tipo_normalizado == "folga" or tipo_normalizado.startswith("dispensa por apreensão")):
                dia_beneficio = obj.data_servico_solicitante
                escala_beneficio = EscalaServico.objects.filter(
                    data=dia_beneficio, ambiente_teste=False, importacao__isnull=False
                ).first() if dia_beneficio else None
                policial_beneficio = Policial.objects.filter(user=obj.solicitante).first()
                if not dia_beneficio or not escala_beneficio:
                    messages.error(request, "Não foi possível confirmar a escala oficial da data pretendida. A decisão não foi registrada.")
                    return redirect("detalhe_solicitacao", pk=pk)
                motivo_efetivo = _motivo_bloqueio_global_beneficio(dia_beneficio)
                if not motivo_efetivo:
                    motivo_efetivo = _motivo_limite_efetivo_dispensa(escala_beneficio, policial_beneficio) if policial_beneficio else "Cadastro funcional do solicitante não localizado."
                if motivo_efetivo:
                    messages.error(request, motivo_efetivo)
                    return redirect("detalhe_solicitacao", pk=pk)

            if decisor_comandante:
                obj.decisao_comandante = ("DEFERIDO: " if decisao == "autorizar" else "INDEFERIDO: ") + parecer
                proxima = "concluida"
            elif substitui_spo:
                obj.parecer_subcomandante = (
                    "SUBSTITUIÇÃO DA SPO APÓS 48 HORAS: " +
                    ("DEFERIDO: " if decisao == "autorizar" else "INDEFERIDO: ") + parecer
                )
                proxima = "concluida"
            elif etapa == "spo":
                obj.parecer_spo = ("DEFERIDO: " if decisao == "autorizar" else "INDEFERIDO: ") + parecer
                proxima = "concluida" if decisao_final_na_spo else "subcomandante"
            elif etapa == "subcomandante":
                obj.parecer_subcomandante = parecer
                proxima = "comandante"
            elif etapa == "comandante":
                obj.decisao_comandante = ("DEFERIDO: " if decisao == "autorizar" else "INDEFERIDO: ") + parecer
                proxima = "concluida"
            else:
                messages.error(request, "Esta solicitação já foi concluída ou não está em etapa de decisão.")
                return redirect("detalhe_solicitacao", pk=pk)

            obj.etapa = proxima if decisao == "autorizar" else "indeferida"
            campos = ["etapa"]
            if decisor_comandante or etapa == "comandante":
                campos.append("decisao_comandante")
            elif substitui_spo:
                campos.append("parecer_subcomandante")
            elif etapa == "spo":
                campos.append("parecer_spo")
            elif etapa == "subcomandante":
                campos.append("parecer_subcomandante")
            else:
                campos.append("decisao_comandante")
            obj.save(update_fields=campos)

            agora = timezone.now()
            # Toda decisão de autoridade é autenticada pela senha validada no
            # início da operação e vinculada ao PDF por registro imutável.
            policial_assinante = Policial.objects.filter(user=request.user).first()
            nome_assinante = request.user.get_full_name() or request.user.get_username()
            posto_assinante = policial_assinante.posto_graduacao if policial_assinante else ""
            papel_assinante = (
                "Comandante" if decisor_comandante or etapa == "comandante"
                else "Subcomandante em substituição à SPO (após 48 horas)" if substitui_spo
                else "Subcomandante" if etapa == "subcomandante"
                else "Chefe da SPO"
            )
            cargo_assinante = f"{papel_assinante} - 95ª CIPM"
            decisao_documento = "DEFERIDO" if decisao == "autorizar" else "INDEFERIDO"
            documento_hash = hashlib.sha256(
                f"{obj.protocolo}|{obj.tipo}|{obj.descricao}|{etapa}|{decisao_documento}|{parecer}".encode("utf-8")
            ).hexdigest()
            base_assinatura = (
                f"{obj.pk}|{request.user.pk}|{papel_assinante}|{nome_assinante}|"
                f"{posto_assinante}|{cargo_assinante}|{documento_hash}|{agora.isoformat()}"
            )
            registro_hash = hashlib.sha256(base_assinatura.encode("utf-8")).hexdigest()
            AssinaturaEletronica.objects.create(
                solicitacao=obj,
                usuario=request.user,
                papel=papel_assinante,
                nome_completo=nome_assinante,
                posto_graduacao=posto_assinante,
                cargo=cargo_assinante,
                documento_hash=documento_hash,
                registro_hash=registro_hash,
                assinado_em=agora,
                ip_origem=request.META.get("REMOTE_ADDR"),
                user_agent=request.META.get("HTTP_USER_AGENT", "")[:255],
            )

            HistoricoTramitacao.objects.create(
                solicitacao=obj,
                etapa=etapa,
                unidade=obj.unidade_origem,
                responsavel=request.user,
                resultado=decisao,
                encerrado_em=agora,
            )
            RegistroAuditoria.objects.create(
                usuario=request.user,
                acao="Análise de solicitação",
                objeto=str(obj.protocolo),
                detalhes=f"Etapa: {etapa}; decisão: {decisao}; parecer: {parecer}",
            )

            status_final = "INDEFERIDA" if decisao == "negar" else ("DEFERIDA" if decisor_comandante or etapa == "comandante" or (etapa == "spo" and decisao_final_na_spo) else None)
            if status_final:
                tramitacao = TramitacaoSolicitacao.objects.select_related("solicitado").filter(solicitacao=obj).first()
                destinatarios = [obj.solicitante.email if obj.solicitante else None]
                if tramitacao and tramitacao.solicitado:
                    destinatarios.append(tramitacao.solicitado.email)
                dados_servico = obj.descricao or "Dados do serviço não informados."
                if obj.data_servico_solicitante:
                    dados_servico += f" | Serviço do solicitante: {obj.data_servico_solicitante:%d/%m/%Y}"
                if obj.data_servico_solicitado:
                    dados_servico += f" | Serviço do policial indicado: {obj.data_servico_solicitado:%d/%m/%Y}"
                transaction.on_commit(lambda: _notificar_resultado_com_pdf(
                    destinatarios,
                    f"Resultado da solicitação: {obj.tipo} – Protocolo {obj.protocolo}",
                    obj.protocolo, obj.tipo, dados_servico, status_final,
                    Solicitacao.objects.select_related("solicitante").get(pk=obj.pk), "solicitacao",
                ))

        if decisao == "negar":
            messages.success(request, "Solicitação indeferida e decisão registrada.")
        elif etapa == "comandante":
            messages.success(request, "Decisão final do Comandante registrada. Solicitação deferida.")
        elif etapa == "spo" and ("permuta" in (obj.tipo or "").strip().casefold() or (obj.tipo or "").strip().casefold().startswith("dispensa por apreensão")):
            messages.success(request, "Solicitação deferida e encerrada na SPO.")
        else:
            messages.success(request, "Parecer registrado e solicitação encaminhada à próxima autoridade.")
        return redirect("analisar_solicitacoes")
    except Exception:
        logger.exception("Erro ao registrar decisão da solicitação %s pelo usuário %s", pk, request.user.pk)
        messages.error(request, "Não foi possível registrar a decisão. A equipe técnica foi notificada pelo log do sistema.")
        return redirect("detalhe_solicitacao", pk=pk)


@login_required
@login_required
def consultar_auditoria(request):
    if not request.user.is_staff:
        return HttpResponseForbidden("Acesso restrito à administração.")
    registros = RegistroAuditoria.objects.select_related("usuario").order_by("-data_hora")
    termo = (request.GET.get("q") or "").strip()
    acao = (request.GET.get("acao") or "").strip()
    if termo:
        registros = registros.filter(
            Q(objeto__icontains=termo) | Q(detalhes__icontains=termo)
            | Q(usuario__username__icontains=termo)
            | Q(usuario__first_name__icontains=termo)
            | Q(usuario__last_name__icontains=termo)
        )
    if acao:
        registros = registros.filter(acao__icontains=acao)
    exclusoes = RegistroExclusao.objects.select_related("usuario").order_by("-criado_em")[:200]
    return render(request, "gestao/auditoria.html", {
        "registros": registros[:500], "exclusoes": exclusoes,
        "busca": termo, "filtro_acao": acao,
    })



@login_required
def indicadores_tramitacao(request):
    grupos = set(request.user.groups.values_list("name", flat=True))
    if not (request.user.is_staff or request.user.is_superuser or grupos.intersection({"Administrador", "Comandante", "Subcomandante"})):
        return HttpResponseForbidden("Acesso restrito ao Comando e aos gestores autorizados.")
    from datetime import datetime
    from collections import Counter
    from django.db.models import F
    inicio_txt = (request.GET.get("inicio") or "").strip()
    fim_txt = (request.GET.get("fim") or "").strip()
    inicio = datetime.strptime(inicio_txt, "%Y-%m-%d").date() if inicio_txt else None
    fim = datetime.strptime(fim_txt, "%Y-%m-%d").date() if fim_txt else None
    qs = Solicitacao.objects.select_related("solicitante").prefetch_related("tramitacao", "historico_etapas")
    qa = Abono.objects.select_related("solicitante").prefetch_related("historico_etapas")
    if inicio:
        qs = qs.filter(data_criacao__date__gte=inicio)
        qa = qa.filter(data_criacao__date__gte=inicio)
    if fim:
        qs = qs.filter(data_criacao__date__lte=fim)
        qa = qa.filter(data_criacao__date__lte=fim)
    itens = []
    for obj in qs:
        tr = getattr(obj, "tramitacao", None)
        final = obj.etapa in ("concluida", "indeferida") or bool(tr and tr.status_aceite == "recusada")
        hist = list(obj.historico_etapas.all())
        fim_em = next((h.encerrado_em for h in reversed(hist) if h.encerrado_em), None)
        itens.append({"solicitante": obj.solicitante, "indicado": tr.solicitado if tr else None, "criada": obj.data_criacao, "final": final, "fim": fim_em})
    for obj in qa:
        final = obj.etapa in ("concluida", "indeferida")
        hist = list(obj.historico_etapas.all())
        fim_em = next((h.encerrado_em for h in reversed(hist) if h.encerrado_em), None)
        itens.append({"solicitante": obj.solicitante, "indicado": obj.nome_solicitado, "criada": obj.data_criacao, "final": final, "fim": fim_em})
    fechados = [x for x in itens if x["final"] and x["fim"] and x["fim"] >= x["criada"]]
    tempos = [(x["fim"] - x["criada"]).total_seconds()/3600 for x in fechados]
    abertos = [x for x in itens if not x["final"]]
    idades = [(timezone.now() - x["criada"]).total_seconds()/3600 for x in abertos]
    solicitantes = Counter((x["solicitante"].pk, x["solicitante"].get_full_name() or x["solicitante"].get_username()) for x in itens)
    indicados = Counter()
    for x in itens:
        if x["indicado"]:
            indicado = x["indicado"]
            chave = (indicado.pk, indicado.get_full_name() or indicado.get_username()) if hasattr(indicado, "get_username") else (None, str(indicado))
            indicados[chave] += 1
    histqs = HistoricoTramitacao.objects.filter(encerrado_em__isnull=False, encerrado_em__gte=F("iniciado_em"))
    if inicio:
        histqs = histqs.filter(iniciado_em__date__gte=inicio)
    if fim:
        histqs = histqs.filter(iniciado_em__date__lte=fim)
    agrupado = {}
    for h in histqs:
        agrupado.setdefault(h.etapa, []).append((h.encerrado_em-h.iniciado_em).total_seconds()/3600)
    etapas = [{"etapa": k, "quantidade": len(v), "media": sum(v)/len(v), "maximo": max(v)} for k,v in agrupado.items()]
    etapas.sort(key=lambda x: x["media"], reverse=True)
    def formatar_duracao_horas(valor):
        if valor is None:
            return "—"
        total_minutos = max(0, int(round(valor * 60)))
        horas, minutos = divmod(total_minutos, 60)
        if horas and minutos:
            return f"{horas}h e {minutos}min"
        if horas:
            return f"{horas}h"
        return f"{minutos}min"

    tempo_medio = sum(tempos)/len(tempos) if tempos else None
    tempo_maximo = max(idades) if idades else None

    return render(request, "gestao/indicadores_tramitacao.html", {
        "total": len(itens), "pendentes": len(abertos), "concluidos": len(fechados),
        "tempo_medio_formatado": formatar_duracao_horas(tempo_medio),
        "tempo_maximo_formatado": formatar_duracao_horas(tempo_maximo),
        "ranking_solicitantes": solicitantes.most_common(10),
        "ranking_indicados": indicados.most_common(10),
        "tempos_etapas": etapas, "etapa_mais_dem_dem": etapas[0] if etapas else None,
        "etapa_mais_rapida": etapas[-1] if etapas else None,
        "inicio": inicio_txt, "fim": fim_txt, "cobertura_etapas": histqs.count(),
    })

@login_required
def dashboard(request):
    minhas = Solicitacao.objects.filter(solicitante=request.user).order_by("-data_criacao")
    abonos = Abono.objects.filter(solicitante=request.user).order_by("-data_criacao")
    policial = Policial.objects.filter(user=request.user).first()
    creditos_dispensa = CreditoDispensa.objects.select_related("concessao").filter(policial=policial).order_by("-criado_em") if policial else CreditoDispensa.objects.none()
    saldo_dispensas = sum(c.saldo for c in creditos_dispensa)
    permutas_responder = Solicitacao.objects.filter(tramitacao__solicitado=request.user, tramitacao__status_aceite="aguardando").select_related("solicitante").order_by("-data_criacao")
    return render(request, "gestao/dashboard.html", {
        "solicitacoes": minhas[:8], "abonos": abonos[:8],
        "historico": sorted(
            [
                {"tipo": s.tipo, "data": s.data_criacao, "status": (
                    "Indeferida" if s.etapa == "indeferida" or (getattr(s, "tramitacao", None) and s.tramitacao.status_aceite == "recusada")
                    else "Finalizada" if s.etapa == "concluida" and not (s.decisao_comandante or "").strip()
                    else "Deferida" if s.etapa == "concluida" and any(p in (s.decisao_comandante or "").lower() for p in ["defer", "autoriz", "aprov"])
                    else "Finalizada" if s.etapa == "concluida"
                    else "Aguardando aceite" if getattr(s, "tramitacao", None) and s.tramitacao.exige_aceite and s.tramitacao.status_aceite == "aguardando"
                    else "Aguardando assinatura do chefe imediato" if s.etapa == "spo"
                    else "Aguardando assinatura do comandante" if s.etapa in ("subcomandante", "comandante")
                    else s.get_etapa_display()
                ), "url_name": "detalhe_solicitacao", "pk": s.pk}
                for s in minhas
            ] + [
                {"tipo": a.get_tipo_display(), "data": a.data_criacao, "status": a.get_status_display() if hasattr(a, "get_status_display") else a.status, "url_name": "aceite_abono", "pk": a.pk}
                for a in abonos
            ],
            key=lambda item: item["data"], reverse=True
        )[:12],
        "total_solicitacoes": minhas.count(),
        "pendentes": minhas.exclude(etapa__in=["concluida", "indeferida"]).count(),
        "abonos_pendentes": abonos.filter(status="aguardando_aceite").count(),
        "policial": policial,
        "perfil_usuario": PerfilUsuario.objects.filter(usuario=request.user).first(),
        "foto_perfil": (
            PerfilUsuario.objects.filter(usuario=request.user).exclude(foto="").first().foto
            if PerfilUsuario.objects.filter(usuario=request.user).exclude(foto="").exists()
            else (policial.foto if policial and policial.foto else None)
        ),
        "creditos_dispensa": creditos_dispensa,
        "saldo_dispensas": saldo_dispensas,
        "permutas_responder": permutas_responder,
    })

@login_required
@login_required
def nova_solicitacao(request):
    form = SolicitacaoForm(request.POST or None)
    if request.method == "POST":
        arquivos = request.FILES.getlist("comprovantes")
        erros_arquivo = []
        for arquivo in arquivos:
            if not arquivo.name.lower().endswith(".pdf"):
                erros_arquivo.append(f"{arquivo.name}: somente arquivos PDF são aceitos.")
            elif arquivo.size > 10 * 1024 * 1024:
                erros_arquivo.append(f"{arquivo.name}: o limite por arquivo é 10 MB.")
            else:
                cabecalho = arquivo.read(5)
                arquivo.seek(0)
                if cabecalho != b"%PDF-":
                    erros_arquivo.append(f"{arquivo.name}: o conteúdo não parece ser um PDF válido.")
        if len(arquivos) > 5:
            erros_arquivo.append("É permitido anexar no máximo 5 comprovantes por solicitação.")
        if erros_arquivo:
            for erro in erros_arquivo:
                messages.error(request, erro)
        elif form.is_valid():
            tipo_formulario = (form.cleaned_data.get("tipo") or "").strip().casefold()
            if tipo_formulario.startswith("dispensa por apreensão") and not arquivos:
                messages.error(request, "Para solicitar dispensa por apreensão de arma, é obrigatório anexar o PDF da ocorrência policial.")
                return render(request, "gestao/solicitacao_form.html", {
                    "form": form,
                    "policiais_disponiveis": Policial.objects.select_related("user").exclude(user=request.user).order_by("user__first_name"),
                })
            if form.cleaned_data.get("tipo") == "Abono de serviço":
                matricula_abono = (request.POST.get("matricula_abono") or "").strip()
                modalidade_abono = request.POST.get("modalidade_abono", "").strip()
                dados_abono = (request.POST.get("dados_servico_abono") or "").strip()
                data_servico_abono_raw = (request.POST.get("data_servico_abono") or "").strip()
                try:
                    data_servico_abono = date.fromisoformat(data_servico_abono_raw)
                except (TypeError, ValueError):
                    data_servico_abono = None
                policial_abono = Policial.objects.select_related("user").filter(
                    matricula__iexact=matricula_abono, user__is_active=True
                ).first()
                erro_abono = None
                if modalidade_abono not in ("ordinario", "extraordinario"):
                    erro_abono = "Selecione a modalidade do abono."
                elif not policial_abono or policial_abono.user_id == request.user.pk:
                    erro_abono = "Informe a matrícula de outro policial ativo e cadastrado."
                elif not policial_abono.user.email:
                    erro_abono = "O policial indicado não possui e-mail cadastrado."
                elif not data_servico_abono:
                    erro_abono = "Informe a data do serviço do abono."
                elif not dados_abono:
                    erro_abono = "Informe os dados do serviço para o qual solicita o abono."
                if erro_abono:
                    messages.error(request, erro_abono)
                    return render(request, "gestao/solicitacao_form.html", {
                        "form": form,
                        "policiais_disponiveis": Policial.objects.select_related("user").exclude(user=request.user).order_by("user__first_name"),
                    })
                unidade_origem_abono = _unidade_do_solicitante(request.user)
                if not unidade_origem_abono:
                    messages.error(request, "Seu cadastro não possui seção ou pelotão organizacional vinculado. A Administração deve corrigir o vínculo antes do protocolo.")
                    return render(request, "gestao/solicitacao_form.html", {
                        "form": form,
                        "policiais_disponiveis": Policial.objects.select_related("user").exclude(user=request.user).order_by("user__first_name"),
                    })
                abono = Abono.objects.create(
                    tipo=modalidade_abono, solicitante=request.user,
                    unidade_origem=unidade_origem_abono, etapa="aguardando_aceite",
                    nome_solicitado=policial_abono.user.get_full_name() or policial_abono.user.get_username(),
                    email_solicitado=policial_abono.user.email,
                    matricula_solicitado=policial_abono.matricula,
                    dados_servico=dados_abono,
                    data_servico=data_servico_abono,
                )
                caminho_aceite = reverse("aceitar_abono", kwargs={"token": str(abono.token_aceite)})
                link_abono = request.build_absolute_uri(caminho_aceite)
                corpo_abono = (
                    f"Prezado(a) {abono.nome_solicitado},\n\n"
                    "Você foi indicado(a) em uma solicitação de abono de serviço.\n\n"
                    f"Data do serviço: {abono.data_servico:%d/%m/%Y}.\n\n"
                    "Para consultar a solicitação e registrar seu aceite, acesse o link individual abaixo:\n\n"
                    f"{link_abono}\n\n"
                    "Atenciosamente,\n"
                    "SOLIS – 95ª CIPM"
                )
                try:
                    enviado_abono = send_mail(
                        "Confirmação de participação em solicitação de abono – 95ª CIPM",
                        corpo_abono, None, [abono.email_solicitado], fail_silently=False
                    )
                except Exception:
                    logger.exception("Falha ao enviar convite de abono %s", abono.protocolo)
                    enviado_abono = 0
                RegistroAuditoria.objects.create(
                    usuario=request.user,
                    acao="Criação de solicitação de abono",
                    objeto=f"Abono {abono.protocolo}",
                    detalhes=(
                        f"Policial indicado: {abono.matricula_solicitado}; "
                        f"data do serviço: {abono.data_servico:%d/%m/%Y}; "
                        "sem exigência de escala ou reposição."
                    )
                )
                if enviado_abono == 1:
                    messages.success(
                        request,
                        "Solicitação de abono registrada. O convite foi enviado ao policial indicado."
                    )
                else:
                    logger.error(
                        "Abono %s registrado, mas o convite não foi enviado ao e-mail %s.",
                        abono.protocolo, abono.email_solicitado
                    )
                    messages.warning(
                        request,
                        "Solicitação de abono registrada, mas o e-mail de convite não foi enviado. "
                        "A solicitação foi preservada; a Administração deverá encaminhar o convite ao policial indicado."
                    )
                return redirect("dashboard")
            policial = Policial.objects.filter(user=request.user).first()
            tipo_solicitado = (form.cleaned_data.get("tipo") or "").strip().casefold()
            if tipo_solicitado == "folga" or tipo_solicitado.startswith("dispensa por apreensão"):
                data_beneficio = form.cleaned_data.get("data_servico_solicitante")
                escala_beneficio = EscalaServico.objects.filter(
                    data=data_beneficio, ambiente_teste=False, importacao__isnull=False
                ).first() if data_beneficio else None
                if not escala_beneficio:
                    messages.error(request, "Não existe escala oficial importada para a data pretendida. Escolha outra data ou procure a SPO.")
                    return render(request, "gestao/solicitacao_form.html", {
                        "form": form,
                        "policiais_disponiveis": Policial.objects.select_related("user").exclude(user=request.user).order_by("user__first_name"),
                    })
                motivo_bloqueio = _motivo_bloqueio_global_beneficio(data_beneficio)
                if motivo_bloqueio:
                    messages.error(request, motivo_bloqueio)
                    return render(request, "gestao/solicitacao_form.html", {
                        "form": form,
                        "policiais_disponiveis": Policial.objects.select_related("user").exclude(user=request.user).order_by("user__first_name"),
                    })
                if policial:
                    motivo_efetivo = _motivo_limite_efetivo_dispensa(escala_beneficio, policial)
                    if motivo_efetivo:
                        messages.error(request, motivo_efetivo)
                        return render(request, "gestao/solicitacao_form.html", {
                            "form": form,
                            "policiais_disponiveis": Policial.objects.select_related("user").exclude(user=request.user).order_by("user__first_name"),
                        })
            if not policial:
                messages.error(request, "Seu usuário ainda não possui cadastro funcional vinculado. Procure a Administração.")
                return render(request, "gestao/solicitacao_form.html", {"form": form, "policiais_disponiveis": Policial.objects.select_related("user").exclude(user=request.user).order_by("user__first_name")})
            if not policial.matricula.isdigit() or len(policial.matricula) != 8:
                messages.error(request, "A matrícula do cadastro deve conter exatamente 8 dígitos. Procure a Administração.")
                return render(request, "gestao/solicitacao_form.html", {"form": form, "policiais_disponiveis": Policial.objects.select_related("user").exclude(user=request.user).order_by("user__first_name")})
            if not policial.pelotao.isdigit() or not 1 <= len(policial.pelotao) <= 2:
                messages.error(request, "O pelotão precisa estar cadastrado com 1 ou 2 dígitos. Procure a Administração.")
                return render(request, "gestao/solicitacao_form.html", {"form": form})

            with transaction.atomic():
                get_user_model().objects.select_for_update().get(pk=request.user.pk)
                quantidade = Solicitacao.objects.filter(solicitante=request.user).count()
                sequencial = quantidade + 1
                agora = timezone.localtime()
                matricula = policial.matricula
                pelotao = policial.pelotao.zfill(2)
                protocolo = f"{agora:%Y.%m}.{pelotao}.{sequencial:03d}.{matricula}"
                while Solicitacao.objects.filter(protocolo=protocolo).exists():
                    sequencial += 1
                    protocolo = f"{agora:%Y.%m}.{pelotao}.{sequencial:03d}.{matricula}"

                obj = form.save(commit=False)
                obj.solicitante = request.user
                obj.protocolo = protocolo
                obj.unidade_origem = policial.unidade_organizacional
                obj.save()
                solicitado_id = request.POST.get("solicitado_id", "").strip()
                eh_permuta = "permuta" in obj.tipo.lower()
                if eh_permuta:
                    solicitado = Policial.objects.select_related("user").filter(user_id=solicitado_id).first() if solicitado_id else None
                    matricula_confirmada = request.POST.get("solicitado_matricula", "").strip()
                    if not solicitado or solicitado.user_id == request.user.pk or solicitado.matricula != matricula_confirmada:
                        transaction.set_rollback(True)
                        messages.error(request, "Para permuta, selecione outro policial cadastrado.")
                        return render(request, "gestao/solicitacao_form.html", {"form": form, "policiais_disponiveis": Policial.objects.select_related("user").exclude(user=request.user).order_by("user__first_name")})
                    escala_solicitante = EscalaServico.objects.filter(
                        data=obj.data_servico_solicitante, ambiente_teste=False, importacao__isnull=False
                    ).first()
                    escala_solicitado = EscalaServico.objects.filter(
                        data=obj.data_servico_solicitado, ambiente_teste=False, importacao__isnull=False
                    ).first()
                    jornada_solicitante = bool(escala_solicitante and EscalaPolicial.objects.filter(
                        escala=escala_solicitante, policial=policial, status="escalado"
                    ).exclude(codigo_original="").exists())
                    jornada_solicitado = bool(escala_solicitado and EscalaPolicial.objects.filter(
                        escala=escala_solicitado, policial=solicitado, status="escalado"
                    ).exclude(codigo_original="").exists())
                    if not jornada_solicitante or not jornada_solicitado:
                        transaction.set_rollback(True)
                        messages.error(request, "A permuta exige escala oficial e jornada registrada para os dois policiais nas respectivas datas. Confira as datas e a escala antes de protocolar.")
                        return render(request, "gestao/solicitacao_form.html", {"form": form, "policiais_disponiveis": Policial.objects.select_related("user").exclude(user=request.user).order_by("user__first_name")})
                    TramitacaoSolicitacao.objects.create(solicitacao=obj, solicitado=solicitado.user, status_aceite="aguardando")
                    if solicitado.user.email:
                        try:
                            send_mail(
                                f"Ação necessária: responda à permuta {obj.protocolo} – SOLIS 95ª CIPM",
                                f"Olá, {solicitado.user.get_full_name() or solicitado.user.get_username()}.\n\nVocê foi indicado(a) para uma permuta de serviço.\n\nData do serviço do solicitante: {obj.data_servico_solicitante:%d/%m/%Y}\nData do serviço que você realizará em troca: {obj.data_servico_solicitado:%d/%m/%Y}\n\nPara aceitar ou recusar, acesse o SOLIS com sua própria matrícula e senha pelo link abaixo. Após entrar, abra a solicitação e use os botões Aceitar permuta ou Recusar.\n\nACESSAR E RESPONDER À PERMUTA:\n{request.build_absolute_uri(reverse('detalhe_solicitacao', args=[obj.pk]))}\n\nDepois de fazer login no SOLIS, clique em Aceitar permuta. Não será solicitada sua senha novamente. Um código de seis dígitos será enviado ao seu e-mail para confirmar o aceite e registrar sua assinatura digital com hash.\n\nSOLIS – 95ª CIPM",
                                None, [solicitado.user.email], fail_silently=False
                            )
                        except Exception:
                            logger.exception("Falha ao notificar policial solicitado na permuta %s", obj.protocolo)
                else:
                    TramitacaoSolicitacao.objects.create(solicitacao=obj, status_aceite="nao_aplicavel")
                for arquivo in arquivos:
                    AnexoSolicitacao.objects.create(
                        solicitacao=obj, arquivo=arquivo,
                        nome_original=arquivo.name, enviado_por=request.user,
                    )
                RegistroAuditoria.objects.create(
                    usuario=request.user, acao="Criação",
                    objeto=f"Solicitação {obj.protocolo}",
                    detalhes=f"Protocolo sequencial individual: {sequencial}; anexos PDF: {len(arquivos)}",
                )
            messages.success(request, f"Solicitação protocolada: {obj.protocolo}")
            return redirect("dashboard")
        if not form.is_valid():
            logger.warning(
                "Falha de validação ao protocolar solicitação. Usuário=%s; erros=%s; POST=%s",
                request.user.pk, form.errors.as_json(),
                {key: value for key, value in request.POST.items() if key not in ("csrfmiddlewaretoken",)}
            )
            for campo, erros in form.errors.items():
                for erro in erros:
                    messages.error(request, f"{campo}: {erro}")
    return render(request, "gestao/solicitacao_form.html", {
        "form": form,
        "policiais_disponiveis": Policial.objects.select_related("user").exclude(user=request.user).order_by("user__first_name"),
    })


@login_required
def baixar_anexo_solicitacao(request, pk, anexo_id):
    anexo = get_object_or_404(AnexoSolicitacao.objects.select_related("solicitacao"), pk=anexo_id, solicitacao_id=pk)
    solicitacao = anexo.solicitacao
    tramitacao = TramitacaoSolicitacao.objects.filter(solicitacao=solicitacao).first()
    grupos = set(request.user.groups.values_list("name", flat=True))
    etapas = {
        "spo": {"Chefe de seção", "Chefe de pelotão"},
        "subcomandante": {"Subcomandante"},
        "comandante": {"Comandante"},
    }
    pode_analisar = solicitacao.etapa in etapas and (
        _usuario_pode_analisar_unidade(request.user, solicitacao.unidade_origem)
        if solicitacao.etapa == "spo"
        else bool(grupos.intersection(etapas[solicitacao.etapa]))
    )
    participa = (
        solicitacao.solicitante_id == request.user.pk
        or request.user.is_staff
        or (tramitacao and tramitacao.solicitado_id == request.user.pk)
        or pode_analisar
        or _usuario_responsavel_spo(request.user)
    )
    if not participa:
        return HttpResponseForbidden("Acesso não autorizado.")
    try:
        arquivo = anexo.arquivo.open("rb")
    except (FileNotFoundError, OSError):
        return HttpResponse("Arquivo não encontrado no armazenamento. Verifique o armazenamento persistente do serviço.", status=404)
    return FileResponse(arquivo, as_attachment=False, filename=anexo.nome_original, content_type="application/pdf")

@login_required
def novo_abono(request):
    """Compatibilidade com links antigos: o cadastro único é Nova solicitação."""
    return redirect("nova_solicitacao")

@login_required
def aceitar_abono(request, token):
    obj = get_object_or_404(Abono.objects.select_related("solicitante"), token_aceite=token)
    policial = Policial.objects.filter(user=request.user, matricula=obj.matricula_solicitado).first()
    if not policial or (request.user.email or "").strip().lower() != obj.email_solicitado.strip().lower():
        return HttpResponseForbidden("Somente o policial indicado, autenticado com sua própria conta e e-mail cadastrado, pode confirmar este abono.")
    if request.method == "POST":
        senha = request.POST.get("senha", "")
        if not senha or not request.user.check_password(senha):
            messages.error(request, "Senha incorreta. A identidade não foi confirmada.")
            return render(request, "gestao/aceite_abono.html", {"abono": obj})
        codigo = request.POST.get("codigo", "").strip()
        if not codigo:
            codigo = f"{secrets.randbelow(1000000):06d}"
            obj.codigo_aceite_hash = make_password(codigo)
            obj.codigo_aceite_expira_em = timezone.now() + timedelta(minutes=10)
            obj.codigo_aceite_tentativas = 0
            obj.save(update_fields=["codigo_aceite_hash", "codigo_aceite_expira_em", "codigo_aceite_tentativas"])
            try:
                enviado = send_mail(
                    "Código de confirmação do abono – SOLIS",
                    f"Seu código de confirmação é {codigo}. Expira em 10 minutos. Não compartilhe.",
                    None, [obj.email_solicitado], fail_silently=False,
                )
            except Exception:
                logger.exception("Falha no envio do código de aceite do abono %s", obj.protocolo)
                enviado = 0
            if enviado != 1:
                obj.codigo_aceite_hash = ""
                obj.codigo_aceite_expira_em = None
                obj.save(update_fields=["codigo_aceite_hash", "codigo_aceite_expira_em"])
                messages.error(request, "Não foi possível enviar o código. O aceite não foi registrado.")
            else:
                messages.info(request, "Código enviado ao e-mail institucional cadastrado. Informe-o para concluir o aceite.")
            return render(request, "gestao/aceite_abono.html", {"abono": obj, "codigo_enviado": enviado == 1})
        if obj.aceito_em:
            messages.info(request, "Este aceite já foi registrado.")
        elif not obj.codigo_aceite_hash or not obj.codigo_aceite_expira_em or obj.codigo_aceite_expira_em <= timezone.now() or obj.codigo_aceite_tentativas >= 5 or not check_password(codigo, obj.codigo_aceite_hash):
            obj.codigo_aceite_tentativas = min(5, obj.codigo_aceite_tentativas + 1)
            obj.save(update_fields=["codigo_aceite_tentativas"])
            messages.error(request, "Código inválido, expirado ou limite de tentativas atingido.")
            return render(request, "gestao/aceite_abono.html", {"abono": obj, "codigo_enviado": True})
        else:
            with transaction.atomic():
                abono = Abono.objects.select_for_update().get(pk=obj.pk)
                if abono.aceito_em:
                    messages.info(request, "Este aceite já foi registrado.")
                    return render(request, "gestao/aceite_abono.html", {"abono": abono})
                abono.aceito_em = timezone.now()
                abono.aceito_por = request.user.email
                abono.status = "aceito"
                abono.etapa = "spo"
                abono.codigo_aceite_hash = ""
                abono.codigo_aceite_expira_em = None
                abono.save(update_fields=["aceito_em", "aceito_por", "status", "etapa", "codigo_aceite_hash", "codigo_aceite_expira_em"])
                HistoricoTramitacao.objects.create(
                    abono=abono, etapa="spo", unidade=abono.unidade_origem,
                    responsavel=request.user, resultado="aceite_autenticado_por_senha_e_codigo",
                    encerrado_em=abono.aceito_em,
                )
                RegistroAuditoria.objects.create(
                    usuario=request.user, acao="Aceite autenticado de abono",
                    objeto=f"Abono {abono.protocolo}",
                    detalhes="Identidade confirmada por senha da conta e código OTP enviado ao e-mail cadastrado.",
                )
                protocolo_alerta = str(abono.protocolo)
                link_alerta = request.build_absolute_uri(reverse("detalhe_abono", args=[abono.pk]))
                transaction.on_commit(lambda: _notificar_chefia_spo_apos_aceite("abono", protocolo_alerta, link_alerta))
            return render(request, "gestao/aceite_concluido.html", {"abono": obj})
    return render(request, "gestao/aceite_abono.html", {"abono": obj})

def detalhe_solicitacao(request, pk):
    obj = get_object_or_404(Solicitacao.objects.select_related("solicitante"), pk=pk)
    tramitacao = TramitacaoSolicitacao.objects.filter(solicitacao=obj).first()
    grupos = set(request.user.groups.values_list("name", flat=True))
    etapa_grupos = {
        "spo": {"Chefe de seção", "Chefe de pelotão"},
        "subcomandante": {"Subcomandante"},
        "comandante": {"Comandante"},
    }
    aceite_ok = not (tramitacao and tramitacao.exige_aceite) or tramitacao.status_aceite == "aceita"
    substitui_spo = (
        obj.etapa == "spo" and "Subcomandante" in grupos
        and bool(obj.alerta_subcomandante_enviado_em)
        and (
            (tramitacao is not None and tramitacao.status_aceite == "aceita" and _prazo_spo_expirado(tramitacao.aceite_em))
            or ((obj.tipo or "").strip().casefold().startswith("dispensa por apreensão") and _prazo_spo_expirado(obj.data_criacao))
        )
    )
    pode_analisar = ("Comandante" in grupos and obj.etapa in ("spo", "subcomandante", "comandante") and aceite_ok) or substitui_spo or (obj.etapa in etapa_grupos and (
        _usuario_pode_analisar_unidade(request.user, obj.unidade_origem)
        if obj.etapa == "spo" else bool(grupos.intersection(etapa_grupos[obj.etapa]))
    ))
    pode_ver_comandante = "Comandante" in grupos and obj.etapa in ("spo", "subcomandante", "comandante")
    # A chefia da SPO pode consultar qualquer solicitação tramitada, mas
    # essa permissão é somente de leitura: não altera pode_analisar nem assinatura.
    participa = obj.solicitante_id == request.user.pk or request.user.is_staff or (tramitacao and tramitacao.solicitado_id == request.user.pk) or pode_analisar or pode_ver_comandante or _usuario_responsavel_spo(request.user)
    if not participa:
        return HttpResponseForbidden("Acesso não autorizado.")
    return render(request, "gestao/detalhe_solicitacao.html", {
        "obj": obj,
        "tramitacao": tramitacao,
        "pode_analisar": pode_analisar,
        "substituicao_disponivel": substitui_spo,
        "prazo_spo_expirado": bool(obj.alerta_subcomandante_enviado_em and _prazo_spo_expirado(tramitacao.aceite_em if tramitacao else obj.data_criacao)),
        "etapa_atual": obj.etapa,
        "codigo_pendente": request.session.get("solis_assinatura_pendente", {}).get("solicitacao_id") == obj.pk and request.session.get("solis_assinatura_pendente", {}).get("usuario_id") == request.user.pk,
        "codigo_aceite_pendente": request.session.get("solis_aceite_permuta_pendente", {}).get("solicitacao_id") == obj.pk and request.session.get("solis_aceite_permuta_pendente", {}).get("usuario_id") == request.user.pk,
    })

@login_required
@login_required
def pdf_solicitacao(request, pk):
    """Gera o PDF protocolado com brasão, data real e assinaturas eletrônicas registradas."""
    obj = get_object_or_404(
        Solicitacao.objects.select_related("solicitante").prefetch_related("anexos", "assinaturas__usuario"),
        pk=pk,
    )
    if obj.solicitante_id != request.user.pk and not request.user.is_staff and not _usuario_responsavel_spo(request.user):
        return HttpResponseForbidden("Acesso não autorizado.")

    try:
        from io import BytesIO
        from xml.sax.saxutils import escape
        from django.contrib.staticfiles import finders
        from reportlab.lib.enums import TA_CENTER, TA_JUSTIFY
        from reportlab.lib import colors
        from reportlab.lib.pagesizes import A4
        from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
        from reportlab.lib.units import mm
        from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, HRFlowable, Image, Table, TableStyle
    except ImportError:
        return HttpResponse("Biblioteca de geração de PDF indisponível no servidor.", status=503)

    def texto_pdf(valor):
        return str(valor or "").encode("cp1252", errors="replace").decode("cp1252")

    try:
        policial = Policial.objects.filter(user=obj.solicitante).first()
        matricula = texto_pdf(policial.matricula if policial else "Não cadastrada")
        protocolo = texto_pdf(obj.protocolo)
        nome = texto_pdf(obj.solicitante.get_full_name() or obj.solicitante.get_username())
        tipo = texto_pdf(obj.tipo or "Não informado")
        if obj.etapa == "indeferida":
            etapa = "INDEFERIDA"
        elif obj.etapa == "concluida":
            etapa = "DEFERIDA" if (obj.decisao_comandante or "").upper().startswith(("DEFERIDO", "DEFERIDA")) else "DEFERIDA"
        else:
            etapa = texto_pdf(obj.get_etapa_display())
        descricao_original = texto_pdf(obj.descricao or "")
        descricao = escape(descricao_original).replace("\\r\n", "\n").replace("\\r", "\n").replace("\n", "<br/>")
        anexos = ", ".join(texto_pdf(a.nome_original) for a in obj.anexos.all())
        anexos = escape(anexos or "Nenhum documento anexado.")
        data_solicitacao = timezone.localtime(obj.data_criacao).strftime("%d/%m/%Y")
        assinaturas = list(obj.assinaturas.select_related("usuario").order_by("assinado_em"))

        styles = getSampleStyleSheet()
        styles.add(ParagraphStyle(name="SOLISCabecalho", parent=styles["Title"], fontName="Helvetica-Bold", fontSize=13, leading=16, alignment=TA_CENTER, spaceAfter=4))
        styles.add(ParagraphStyle(name="SOLISSub", parent=styles["Normal"], fontName="Helvetica-Bold", fontSize=9, leading=12, alignment=TA_CENTER, spaceAfter=2))
        styles.add(ParagraphStyle(name="SOLISCorpo", parent=styles["BodyText"], fontName="Helvetica", fontSize=10, leading=16, alignment=TA_JUSTIFY, spaceAfter=8))
        styles.add(ParagraphStyle(name="SOLISProtocolo", parent=styles["Normal"], fontName="Helvetica-Bold", fontSize=11, leading=16, spaceAfter=8))
        styles.add(ParagraphStyle(name="SOLISAssinatura", parent=styles["Normal"], fontName="Helvetica", fontSize=8, leading=11, spaceAfter=7))

        buffer = BytesIO()
        doc = SimpleDocTemplate(
            buffer, pagesize=A4, rightMargin=22*mm, leftMargin=22*mm,
            topMargin=15*mm, bottomMargin=18*mm,
            title=f"Solicitação {protocolo}", author="SOLIS - 95ª CIPM"
        )
        story = []
        caminho_logo = finders.find("logos/brasao_95cipm.webp")
        if caminho_logo:
            logo = Image(caminho_logo, width=25*mm, height=25*mm, kind="proportional")
            logo.hAlign = "CENTER"
            story.extend([logo, Spacer(1, 5)])
        story.extend([
            Paragraph("POLÍCIA MILITAR DA BAHIA", styles["SOLISCabecalho"]),
            Paragraph("COMANDO DE POLICIAMENTO DA REGIÃO LITORAL NORTE", styles["SOLISSub"]),
            Paragraph("95ª CIPM / CATU", styles["SOLISSub"]),
            Spacer(1, 10),
            HRFlowable(width="100%", thickness=1, color=colors.HexColor("#907c64")),
            Spacer(1, 14),
            Paragraph(f"PROTOCOLO: {escape(protocolo)}", styles["SOLISProtocolo"]),
            Paragraph(f"<b>DATA DA SOLICITAÇÃO:</b> {data_solicitacao}", styles["Normal"]),
            Paragraph(f"<b>DE:</b> {escape(nome)}", styles["Normal"]),
            Paragraph(f"<b>MATRÍCULA:</b> {escape(matricula)}", styles["Normal"]),
            Paragraph("<b>AO:</b> Maj PM Cmt da 95ª CIPM", styles["Normal"]),
            Paragraph(f"<b>ASSUNTO:</b> {escape(tipo)}", styles["Normal"]),
            Spacer(1, 18),
            Paragraph("Senhor Comandante,", styles["Normal"]),
            Spacer(1, 10),
            Paragraph(descricao, styles["SOLISCorpo"]),
            Spacer(1, 20),
            Paragraph(f"Catu, {data_solicitacao}.", styles["Normal"]),
            Spacer(1, 20),
            Paragraph("Respeitosamente,", styles["Normal"]),
            Spacer(1, 18),
        ])

        if assinaturas:
            story.append(Paragraph("<b>ASSINATURA(S) ELETRÔNICA(S) REGISTRADA(S)</b>", styles["Normal"]))
            story.append(Spacer(1, 7))
            for assinatura in assinaturas:
                policial_assinante = Policial.objects.filter(user_id=assinatura.usuario_id).first()
                matricula_assinante = policial_assinante.matricula if policial_assinante else assinatura.usuario.get_username()
                nome_assinante = assinatura.nome_completo or assinatura.usuario.get_full_name() or assinatura.usuario.get_username()
                data_assinatura = timezone.localtime(assinatura.assinado_em).strftime("%d/%m/%Y às %H:%M:%S")
                story.append(Paragraph(
                    f"<b>{escape(texto_pdf(nome_assinante))}</b><br/>"
                    f"Matrícula: {escape(texto_pdf(matricula_assinante))}<br/>"
                    f"Posto/graduação: {escape(texto_pdf(assinatura.posto_graduacao or 'Não informado'))}<br/>"
                    f"Qualificação: {escape(texto_pdf(assinatura.cargo or assinatura.papel))}<br/>"
                    f"Assinado eletronicamente em: {data_assinatura}<br/>"
                    f"Registro de integridade (SHA-256): {escape(assinatura.registro_hash)}",
                    styles["SOLISAssinatura"],
                ))
                story.append(HRFlowable(width="100%", thickness=0.5, color=colors.lightgrey))
                story.append(Spacer(1, 5))
        else:
            story.append(Paragraph(
                "<b>ASSINATURA ELETRÔNICA:</b> ainda não há assinatura autenticada registrada para esta solicitação.",
                styles["SOLISAssinatura"],
            ))

        story.extend([
            Spacer(1, 12),
            Paragraph(f"<b>Situação:</b> {escape(etapa)}", styles["Normal"]),
            Spacer(1, 10),
            Paragraph("<b>Comprovantes anexados:</b>", styles["Normal"]),
            Paragraph(anexos, styles["Normal"]),
        ])
        doc.build(story)
        pdf = buffer.getvalue()
        if not pdf.startswith(b"%PDF-"):
            raise ValueError("O gerador não produziu um arquivo PDF válido.")
    except Exception:
        logger.exception("Erro ao gerar PDF da solicitação %s", obj.pk)
        return HttpResponse(
            "Não foi possível gerar o PDF desta solicitação. O erro foi registrado para análise.",
            status=500,
        )

    response = HttpResponse(pdf, content_type="application/pdf")
    response["Content-Disposition"] = f'attachment; filename="SOLIS_{str(obj.protocolo).replace(".", "_")}.pdf"'
    return response


from functools import wraps
from django.contrib.auth import get_user_model
from django.views.decorators.http import require_POST

def gestao_admin_required(view_func):
    @wraps(view_func)
    @login_required
    def _wrapped(request, *args, **kwargs):
        if not request.user.is_staff:
            return HttpResponseForbidden("Acesso restrito à administração.")
        return view_func(request, *args, **kwargs)
    return _wrapped

ROLE_CHOICES = [
    ("Policial", "Policial"),
    ("Chefe de seção", "Chefe de seção"),
    ("Chefe de pelotão", "Chefe de pelotão"),
    ("Comandante", "Comandante"),
    ("Subcomandante", "Subcomandante"),
    # Perfis técnicos preservados para manutenção administrativa do sistema.
    ("Administrador", "Administrador do sistema"),
    ("Desenvolvedor", "Desenvolvedor"),
]

def _usuario_nivel(usuario):
    if usuario.is_superuser: return 'Superusuário'
    return usuario.groups.order_by('name').values_list('name', flat=True).first() or 'Sem nível'

@gestao_admin_required
def usuario_novo(request): return _salvar_usuario(request)

@gestao_admin_required
def usuario_editar(request, pk):
    User = get_user_model()
    return _salvar_usuario(request, get_object_or_404(User, pk=pk))

def _salvar_usuario(request, usuario=None):
    from django.contrib.auth.models import Group

    User = get_user_model()
    editando = usuario is not None
    estado_anterior = None
    if editando:
        policial_anterior = Policial.objects.filter(user=usuario).select_related("unidade_organizacional").first()
        estado_anterior = {
            "username": usuario.username, "nome": usuario.get_full_name(),
            "email": usuario.email, "ativo": usuario.is_active,
            "nivel": _usuario_nivel(usuario),
            "matricula": policial_anterior.matricula if policial_anterior else None,
            "pelotao": policial_anterior.pelotao if policial_anterior else None,
            "posto_graduacao": policial_anterior.posto_graduacao if policial_anterior else None,
            "unidade_organizacional": str(policial_anterior.unidade_organizacional) if policial_anterior and policial_anterior.unidade_organizacional else None,
        }

    if request.method == "POST":
        nivel = request.POST.get("nivel", "").strip()
        matricula = request.POST.get("matricula", "").strip()
        pelotao = request.POST.get("pelotao", "").strip()
        email = request.POST.get("email", "").strip()
        nome_completo = " ".join(request.POST.get("nome_completo", "").split())
        posto = request.POST.get("posto_graduacao", "").strip()
        unidade = request.POST.get("unidade", "95ª CIPM").strip() or "95ª CIPM"
        telefone = request.POST.get("telefone", "").strip()
        unidade_organizacional_id = request.POST.get("unidade_organizacional", "").strip()
        unidade_organizacional = None
        if unidade_organizacional_id:
            unidade_organizacional = UnidadeOrganizacional.objects.filter(pk=unidade_organizacional_id, ativa=True).first()

        erros = []
        if not matricula.isdigit() or len(matricula) != 8:
            erros.append("A matrícula deve conter exatamente 8 dígitos.")
        if not pelotao.isdigit() or not 1 <= len(pelotao) <= 2:
            erros.append("Informe o pelotão com 1 ou 2 dígitos.")
        if not nome_completo:
            erros.append("O nome completo do policial é obrigatório.")
        if not email:
            erros.append("O e-mail institucional é obrigatório.")
        postos = ["AL SD", "SD", "CB", "SGT", "SUBTEN", "AL OF", "ASP", "TEN", "CAP", "MAJ", "TEN CEL", "CEL"]
        if posto not in postos:
            erros.append("Selecione um posto ou graduação válido.")
        if nivel not in [item[0] for item in ROLE_CHOICES]:
            erros.append("Selecione um nível de acesso válido.")
        if unidade_organizacional_id and unidade_organizacional is None:
            erros.append("A unidade organizacional selecionada não existe ou está inativa.")

        # A matrícula passa a ser o próprio username de autenticação.
        usuario_com_username = User.objects.filter(username__iexact=matricula)
        if usuario is not None:
            usuario_com_username = usuario_com_username.exclude(pk=usuario.pk)
        if matricula and usuario_com_username.exists():
            erros.append("Esta matrícula já está sendo utilizada como usuário de acesso.")
        policial_existente = Policial.objects.filter(matricula__iexact=matricula)
        if usuario is not None:
            policial_existente = policial_existente.exclude(user=usuario)
        if matricula and policial_existente.exists():
            erros.append("Esta matrícula já está vinculada a outro policial.")

        for erro in erros:
            messages.error(request, erro)

        if not erros:
            if usuario is None:
                # A matrícula 92112935 possui conta histórica protegida por
                # concessões de teste. Reutiliza a conta sem apagar seus vínculos.
                if matricula == "92112935":
                    usuario = User.objects.filter(username__iexact=matricula, is_superuser=False).first()
                if usuario is None:
                    usuario = User(username=matricula)

            partes_nome = nome_completo.split()
            usuario.first_name = partes_nome[0]
            usuario.last_name = " ".join(partes_nome[1:]) if len(partes_nome) > 1 else ""
            usuario.username = matricula
            usuario.email = email
            usuario.is_active = True
            if not usuario.is_superuser:
                usuario.is_staff = nivel in ("Administrador", "Desenvolvedor")
            if not editando:
                usuario.set_unusable_password()
            usuario.save()

            if not usuario.is_superuser:
                grupo, _ = Group.objects.get_or_create(name=nivel)
                usuario.groups.clear()
                usuario.groups.add(grupo)

            Policial.objects.update_or_create(
                user=usuario,
                defaults={
                    "matricula": matricula,
                    "pelotao": pelotao.zfill(2),
                    "posto_graduacao": posto,
                    "unidade": unidade,
                    "telefone": telefone,
                    "unidade_organizacional": unidade_organizacional,
                },
            )

            RegistroAuditoria.objects.create(
                usuario=request.user,
                acao="Cadastro/edição de usuário",
                objeto=matricula,
                detalhes=json.dumps({
                    "antes": estado_anterior,
                    "depois": {
                        "username": usuario.username, "email": usuario.email,
                        "ativo": usuario.is_active, "nivel": nivel,
                        "matricula": matricula, "pelotao": pelotao.zfill(2),
                        "posto_graduacao": posto,
                        "unidade_organizacional": str(unidade_organizacional) if unidade_organizacional else None,
                    },
                }, ensure_ascii=False),
            )

            if not editando:
                uid = urlsafe_base64_encode(force_bytes(usuario.pk))
                token = default_token_generator.make_token(usuario)
                link = request.build_absolute_uri(
                    reverse("password_reset_confirm", kwargs={"uidb64": uid, "token": token})
                )
                assunto = "Ative seu acesso ao SOLIS – 95ª CIPM"
                corpo = (
                    f"Prezado(a),\n\n"
                    "Seu cadastro no SOLIS foi realizado. Para definir sua senha pessoal e ativar o acesso, "
                    "acesse o link individual abaixo.\n\n"
                    f"{link}\n\n"
                    "Por segurança, sua senha não é enviada por e-mail. O link é individual e temporário. "
                    "Se não solicitou este cadastro, entre em contato com a Administração da 95ª CIPM.\n\n"
                    "SOLIS – 95ª CIPM"
                )
                try:
                    enviado = send_mail(
                        assunto,
                        corpo,
                        None,
                        [usuario.email],
                        fail_silently=False,
                    )
                    if enviado == 1:
                        messages.success(
                            request,
                            f"Cadastro realizado. A matrícula {matricula} será o login. O Django confirmou o envio do convite para {usuario.email}.",
                        )
                    else:
                        messages.warning(
                            request,
                            "Cadastro realizado, mas o servidor de e-mail não confirmou o envio. O acesso ainda não foi ativado.",
                        )
                except Exception:
                    logger.exception(
                        "Falha no envio Django do convite de ativação para matrícula %s",
                        matricula,
                    )
                    messages.warning(
                        request,
                        "Cadastro realizado, mas o convite por e-mail falhou. Verifique as configurações SMTP do Django no Render.",
                    )
            else:
                messages.success(request, "Dados do policial atualizados. O login agora utiliza a matrícula informada.")

            return redirect("admin_cadastros")


    policial = getattr(usuario, "policial", None) if usuario else None
    dados = {
        "nome_completo": usuario.get_full_name() if usuario else "",
        "email": getattr(usuario, "email", ""),
        "matricula": getattr(policial, "matricula", getattr(usuario, "username", "") if usuario else ""),
        "pelotao": getattr(policial, "pelotao", ""),
        "posto_graduacao": getattr(policial, "posto_graduacao", ""),
        "unidade": getattr(policial, "unidade", "95ª CIPM"),
        "telefone": getattr(policial, "telefone", ""),
        "unidade_organizacional": getattr(policial, "unidade_organizacional_id", "") or "",
    }
    return render(
        request,
        "gestao/usuario_form.html",
        {
            "dados": dados,
            "niveis": ROLE_CHOICES,
            "postos": ["AL SD", "SD", "CB", "SGT", "SUBTEN", "AL OF", "ASP", "TEN", "CAP", "MAJ", "TEN CEL", "CEL"],
            "nivel_atual": _usuario_nivel(usuario) if usuario else "Policial",
            "editando": editando,
            "unidades_organizacionais": UnidadeOrganizacional.objects.filter(ativa=True).select_related("superior").order_by("superior__nome", "nome"),
        },
    )


@gestao_admin_required
def reenviar_convite_ativacao(request, pk):
    """Reenvia o link individual para criação da senha usando a API Brevo."""
    if request.method != "POST":
        return HttpResponseForbidden("Ação não permitida.")

    User = get_user_model()
    usuario = get_object_or_404(User, pk=pk)

    if not usuario.is_active:
        messages.error(request, "Este acesso está desativado. Ative a conta antes de reenviar o convite.")
        return redirect("admin_cadastros")

    if not usuario.email:
        messages.error(request, "Não é possível enviar o convite: o cadastro não possui e-mail.")
        return redirect("admin_cadastros")

    uid = urlsafe_base64_encode(force_bytes(usuario.pk))
    token = default_token_generator.make_token(usuario)
    link = request.build_absolute_uri(
        reverse("password_reset_confirm", kwargs={"uidb64": uid, "token": token})
    )
    corpo = (
        "Você recebeu uma solicitação para ativar seu acesso ou redefinir sua senha do SOLIS – 95ª CIPM.\n\n"
        f"Seu login é a matrícula: {getattr(getattr(usuario, 'policial', None), 'matricula', usuario.username)}.\n\n"
        "Para definir ou redefinir sua senha pessoal, acesse o link individual abaixo:\n"
        f"{link}\n\n"
        "Por segurança, não compartilhe este link.\n\nSOLIS – 95ª CIPM"
    )
    try:
        enviado = send_mail(
            "Acesso ao SOLIS – ativação ou redefinição de senha",
            corpo,
            None,
            [usuario.email],
            fail_silently=False,
        )
        if enviado == 1:
            messages.success(request, f"O link de ativação ou redefinição de senha foi enviado para {usuario.email}.")
        else:
            messages.error(request, "O servidor de e-mail não confirmou o envio do convite.")
    except Exception:
        logger.exception("Falha no reenvio Django do convite para usuário %s", usuario.pk)
        messages.error(request, "O convite não foi enviado. Verifique as configurações SMTP do Django no Render.")
    return redirect("admin_cadastros")


@gestao_admin_required
def usuario_excluir(request, pk):
    if request.method!='POST': return HttpResponseForbidden('Ação não permitida.')
    User=get_user_model(); usuario=get_object_or_404(User,pk=pk)
    if usuario.pk==request.user.pk or usuario.is_superuser: messages.error(request,'Não é permitido desativar sua própria conta ou um superusuário.')
    else:
        policial = Policial.objects.filter(user=usuario).first()
        resumo = {
            "username": usuario.username, "nome": usuario.get_full_name(),
            "email": usuario.email, "ativo_antes": usuario.is_active,
            "matricula": policial.matricula if policial else None,
            "posto_graduacao": policial.posto_graduacao if policial else None,
            "pelotao": policial.pelotao if policial else None,
        }
        usuario.is_active = False
        usuario.save(update_fields=["is_active"])
        RegistroAuditoria.objects.create(
            usuario=request.user, acao="Desativação de usuário", objeto=usuario.username,
            detalhes=json.dumps(resumo, ensure_ascii=False),
        )
        messages.success(request, "Acesso desativado; histórico preservado.")
    return redirect('admin_cadastros')

@gestao_admin_required
def usuario_ativar(request, pk):
    if request.method != "POST":
        return HttpResponseForbidden("Ação não permitida.")
    User = get_user_model()
    usuario = get_object_or_404(User, pk=pk)
    if usuario.pk == request.user.pk or usuario.is_superuser:
        messages.error(request, "Não é permitido alterar a situação da própria conta ou de um superusuário.")
        return redirect("admin_cadastros")
    if usuario.is_active:
        messages.info(request, "Este usuário já está ativo.")
    else:
        usuario.is_active = True
        usuario.save(update_fields=["is_active"])
        policial = Policial.objects.filter(user=usuario).first()
        RegistroAuditoria.objects.create(
            usuario=request.user,
            acao="Ativação de usuário",
            objeto=usuario.username,
            detalhes=json.dumps({
                "matricula": policial.matricula if policial else None,
                "nome": usuario.get_full_name(),
                "email": usuario.email,
                "situacao_anterior": "Inativo",
                "situacao_nova": "Ativo",
            }, ensure_ascii=False),
        )
        messages.success(request, f"Acesso de {usuario.username} ativado.")
    return redirect("admin_cadastros")


@gestao_admin_required
def admin_cadastros(request):
    User = get_user_model()
    iniciais = [
        "Autorização para viajar",
        "Autorização para tirar serviço em outra unidade",
        "Dispensa por apreensão",
        "Folga",
        "Licença-prêmio",
        "Outras",
        "Permuta de serviço",
        "Solicitação de Carga Fixa de Material Bélico",
    ]
    for nome in iniciais:
        TipoSolicitacao.objects.get_or_create(nome=nome)
    busca_usuarios = (request.GET.get("q") or "").strip()
    # Oculta somente as cinco contas de teste autorizadas, preservando seus vínculos históricos no banco.
    matriculas_teste_ocultas = ["22222222", "11111111", "87654321", "12345678"]
    consulta_usuarios = User.objects.exclude(username__in=matriculas_teste_ocultas).select_related("policial").prefetch_related("groups")
    if busca_usuarios:
        termos = busca_usuarios.split()
        filtro = (
            Q(username__icontains=busca_usuarios)
            | Q(email__icontains=busca_usuarios)
            | Q(policial__matricula__icontains=busca_usuarios)
            | Q(first_name__icontains=busca_usuarios)
            | Q(last_name__icontains=busca_usuarios)
        )
        if len(termos) > 1:
            filtro |= Q(first_name__icontains=termos[0]) & Q(last_name__icontains=" ".join(termos[1:]))
        usuarios = list(consulta_usuarios.filter(filtro).distinct().order_by("first_name", "last_name", "username"))
    else:
        usuarios = list(consulta_usuarios.order_by("first_name", "last_name", "username"))
    for item in usuarios:
        item.nivel_solis = _usuario_nivel(item)
        item.matricula_solis = getattr(getattr(item, "policial", None), "matricula", "—")
        item.pelotao_solis = getattr(getattr(item, "policial", None), "pelotao", "—")
        item.posto_solis = getattr(getattr(item, "policial", None), "posto_graduacao", "—")
        item.secao_solis = getattr(getattr(item, "policial", None), "unidade_organizacional", None) or "Não vinculada"
        item.aguardando_ativacao = not item.has_usable_password()
    return render(request, "gestao/admin_cadastros.html", {
        "usuarios": usuarios,
        "busca_usuarios": busca_usuarios,
        "tipos": TipoSolicitacao.objects.all(),
        "solicitacoes": Solicitacao.objects.select_related("solicitante").order_by("-data_criacao"),
    })

@gestao_admin_required
def cadastrar_tipo_solicitacao(request):
    if request.method == "POST":
        nome = request.POST.get("nome", "").strip()
        descricao = request.POST.get("descricao", "").strip()
        if not nome:
            messages.error(request, "Informe o nome da nova solicitação.")
        elif TipoSolicitacao.objects.filter(nome__iexact=nome).exists():
            messages.error(request, "Já existe um tipo de solicitação com esse nome.")
        else:
            tipo = TipoSolicitacao.objects.create(nome=nome, descricao=descricao)
            RegistroAuditoria.objects.create(usuario=request.user, acao="Cadastro de tipo de solicitação", objeto=tipo.nome)
            messages.success(request, "Novo tipo de solicitação cadastrado.")
            return redirect("admin_cadastros")
    return render(request, "gestao/tipo_solicitacao_form.html")

@gestao_admin_required
def excluir_tipo_solicitacao(request, pk):
    if request.method != "POST":
        return HttpResponseForbidden("Ação não permitida.")
    tipo = get_object_or_404(TipoSolicitacao, pk=pk)
    # Inativa em vez de apagar para manter a referência nos protocolos antigos.
    tipo.ativo = False
    tipo.save(update_fields=["ativo"])
    RegistroAuditoria.objects.create(usuario=request.user, acao="Desativação de tipo de solicitação", objeto=tipo.nome)
    messages.success(request, "Tipo de solicitação desativado. Os protocolos antigos foram preservados.")
    return redirect("admin_cadastros")

@gestao_admin_required
def excluir_usuario(request, pk):
    if request.method != "POST":
        return HttpResponseForbidden("Ação não permitida.")
    User = get_user_model()
    usuario = get_object_or_404(User, pk=pk)
    if usuario.pk == request.user.pk:
        messages.error(request, "Você não pode excluir seu próprio acesso.")
        return redirect("admin_cadastros")
    usuario.is_active = False
    usuario.save(update_fields=["is_active"])
    RegistroAuditoria.objects.create(usuario=request.user, acao="Desativação de usuário", objeto=usuario.username)
    messages.success(request, f"Acesso de {usuario.username} desativado. Histórico preservado.")
    return redirect("admin_cadastros")

@gestao_admin_required
def excluir_cadastro_policial(request, pk):
    """Remove o acesso do usuário e preserva o cadastro funcional e seus históricos."""
    if request.method != "POST":
        return HttpResponseForbidden("Ação não permitida.")
    User = get_user_model()
    usuario = get_object_or_404(User, pk=pk)
    if usuario.pk == request.user.pk or usuario.is_superuser:
        messages.error(request, "Não é permitido excluir seu próprio cadastro ou uma conta de superusuário.")
        return redirect("admin_cadastros")

    policial = Policial.objects.select_related("unidade_organizacional").filter(user=usuario).first()
    if not policial:
        messages.error(request, "Este usuário não possui cadastro policial vinculado.")
        return redirect("admin_cadastros")

    matricula = policial.matricula
    nome = usuario.get_full_name() or usuario.get_username()
    resumo = {
        "username": usuario.username, "nome": usuario.get_full_name(),
        "email": usuario.email, "ativo": usuario.is_active,
        "matricula": matricula, "posto_graduacao": policial.posto_graduacao,
        "pelotao": policial.pelotao, "unidade": policial.unidade,
        "unidade_organizacional": str(policial.unidade_organizacional) if policial.unidade_organizacional else None,
        "preservado_cadastro_policial_id": policial.pk,
        "creditos_dispensa_preservados": CreditoDispensa.objects.filter(policial=policial).count(),
    }
    try:
        with transaction.atomic():
            # user=SET_NULL preserva Policial e todos os vínculos PROTECT (créditos,
            # escalas e utilizações), removendo somente a conta de autenticação.
            usuario.delete()
            RegistroExclusao.objects.create(
                tipo_registro="Usuario/Policial",
                identificador=f"{matricula} - {nome}",
                resumo=resumo,
                motivo=(request.POST.get("motivo") or "").strip(),
                usuario=request.user,
            )
            RegistroAuditoria.objects.create(
                usuario=request.user,
                acao="Exclusão de acesso de policial",
                objeto=f"{matricula} - {nome}",
                detalhes="Conta de acesso excluída; cadastro funcional e históricos preservados.",
            )
    except Exception:
        logger.exception("Falha ao excluir acesso do policial %s", matricula)
        messages.error(request, "Não foi possível excluir o acesso. A operação foi revertida; os registros foram preservados.")
        return redirect("admin_cadastros")

    messages.success(request, f"Acesso de {nome} (matrícula {matricula}) excluído. Cadastro funcional e históricos preservados.")
    return redirect("admin_cadastros")


@gestao_admin_required
def excluir_solicitacao(request, pk):
    if request.method != "POST":
        return HttpResponseForbidden("Ação não permitida.")
    obj = get_object_or_404(Solicitacao, pk=pk)
    protocolo = str(obj.protocolo)
    resumo = {
        "protocolo": protocolo,
        "tipo": obj.tipo,
        "solicitante": obj.solicitante.get_full_name() or obj.solicitante.get_username(),
        "solicitante_id": obj.solicitante_id,
        "descricao": obj.descricao,
        "etapa": obj.get_etapa_display(),
        "data_criacao": obj.data_criacao.isoformat() if obj.data_criacao else None,
        "parecer_spo": obj.parecer_spo,
        "parecer_subcomandante": obj.parecer_subcomandante,
        "decisao_comandante": obj.decisao_comandante,
    }
    motivo = (request.POST.get("motivo") or "").strip()
    try:
        obj.delete()
    except ProtectedError:
        logger.exception("Exclusão bloqueada por registros protegidos da solicitação %s", protocolo)
        messages.error(
            request,
            f"A solicitação {protocolo} não pode ser excluída porque possui registros vinculados "
            "que precisam ser preservados, como assinaturas eletrônicas."
        )
        return redirect("admin_cadastros")
    RegistroExclusao.objects.create(
        tipo_registro="Solicitacao",
        identificador=protocolo,
        resumo=resumo,
        motivo=motivo,
        usuario=request.user,
    )
    RegistroAuditoria.objects.create(
        usuario=request.user, acao="Exclusão de solicitação", objeto=protocolo,
        detalhes=f"Exclusão autorizada. Motivo: {motivo or 'Não informado'}. Snapshot preservado em RegistroExclusao."
    )
    messages.success(request, f"Solicitação {protocolo} excluída.")
    return redirect("admin_cadastros")


@gestao_admin_required
def importar_policiais_csv(request):
    """Importação inicial de policiais sem envio de convites ou mensagens."""
    import csv
    import io
    from django.contrib.auth import get_user_model
    from django.contrib.auth.models import Group

    resultado = None
    if request.method == "POST":
        arquivo = request.FILES.get("arquivo")
        confirmar = request.POST.get("confirmar") == "sim"
        if not arquivo:
            messages.error(request, "Selecione o arquivo CSV.")
        elif arquivo.size > 2 * 1024 * 1024:
            messages.error(request, "O arquivo deve ter no máximo 2 MB.")
        elif not confirmar:
            messages.error(request, "Marque a confirmação para executar a importação.")
        else:
            try:
                conteudo = arquivo.read().decode("utf-8-sig")
                amostra = conteudo[:4096]
                try:
                    dialect = csv.Sniffer().sniff(amostra, delimiters=",;")
                except csv.Error:
                    dialect = csv.excel
                leitor = csv.DictReader(io.StringIO(conteudo), dialect=dialect)
                if not leitor.fieldnames or not {"Nome", "matricula", "email"}.issubset(set(leitor.fieldnames)):
                    raise ValueError("O CSV precisa conter as colunas Nome, matricula e email.")
                linhas = []
                for numero, linha in enumerate(leitor, start=2):
                    nome = (linha.get("Nome") or "").strip()
                    matricula = (linha.get("matricula") or "").strip()
                    email = (linha.get("email") or "").strip().lower()
                    if not nome or not matricula.isdigit() or len(matricula) != 8:
                        raise ValueError(f"Linha {numero}: nome ou matrícula inválida.")
                    if not email:
                        email = "lvieiraoficial@gmail.com"
                    from django.core.validators import validate_email
                    try:
                        validate_email(email)
                    except ValidationError:
                        raise ValueError(f"Linha {numero}: e-mail inválido.")
                    linhas.append({"nome": nome, "matricula": matricula, "email": email})
                if len(linhas) != 85:
                    raise ValueError(f"Esperados 85 registros; o arquivo contém {len(linhas)}.")
                matriculas = [item["matricula"] for item in linhas]
                if len(set(matriculas)) != len(matriculas):
                    raise ValueError("O arquivo contém matrículas duplicadas.")
                User = get_user_model()
                grupo, _ = Group.objects.get_or_create(name="Policial")
                criados = 0
                ignorados = []
                with transaction.atomic():
                    for item in linhas:
                        matricula = item["matricula"]
                        if User.objects.filter(username__iexact=matricula).exists() or Policial.objects.filter(matricula__iexact=matricula).exists():
                            ignorados.append(matricula)
                            continue
                        partes = item["nome"].split()
                        usuario = User(
                            username=matricula,
                            email=item["email"],
                            first_name=partes[0][:150],
                            last_name=" ".join(partes[1:])[:150],
                            is_active=True,
                            is_staff=False,
                        )
                        usuario.set_unusable_password()
                        usuario.save()
                        usuario.groups.add(grupo)
                        Policial.objects.create(
                            user=usuario,
                            matricula=matricula,
                            pelotao="00",
                            posto_graduacao="",
                            unidade="95ª CIPM",
                            telefone="",
                        )
                        criados += 1
                    RegistroAuditoria.objects.create(
                        usuario=request.user,
                        acao="Importação inicial de policiais",
                        objeto="CSV - 95ª CIPM",
                        detalhes=f"Novos cadastros: {criados}; matrículas já existentes ignoradas: {len(ignorados)}. Nenhum convite ou e-mail enviado.",
                    )
                resultado = {"criados": criados, "ignorados": ignorados, "total": len(linhas)}
                messages.success(request, f"Importação concluída: {criados} novos policiais. {len(ignorados)} matrículas já existentes foram preservadas.")
            except (UnicodeDecodeError, ValueError) as exc:
                messages.error(request, str(exc))
            except Exception:
                logger.exception("Falha na importação CSV de policiais.")
                messages.error(request, "Não foi possível concluir a importação. Nenhum convite foi enviado; consulte os logs.")
    return render(request, "gestao/importar_policiais.html", {"resultado": resultado})


@login_required
@login_required
def aceitar_permutas(request, pk):
    if request.method != "POST":
        return HttpResponseForbidden("Ação não permitida.")

    obj = get_object_or_404(Solicitacao.objects.select_related("solicitante"), pk=pk)
    tramitacao = get_object_or_404(
        TramitacaoSolicitacao, solicitacao=obj, solicitado=request.user
    )

    if tramitacao.status_aceite != "aguardando":
        messages.info(request, "Esta permuta já recebeu uma resposta.")
        return redirect("detalhe_solicitacao", pk=pk)

    decisao = request.POST.get("decisao")
    if decisao not in ("aceita", "recusada"):
        messages.error(request, "Decisão inválida.")
        return redirect("detalhe_solicitacao", pk=pk)

    senha = request.POST.get("senha", "")
    if not senha or not request.user.check_password(senha):
        messages.error(request, "Senha incorreta. A resposta não foi registrada.")
        return redirect("detalhe_solicitacao", pk=pk)

    if decisao == "recusada":
        tramitacao.status_aceite = "recusada"
        tramitacao.aceite_em = timezone.now()
        tramitacao.save(update_fields=["status_aceite", "aceite_em"])
        obj.etapa = "indeferida"
        obj.save(update_fields=["etapa"])
        RegistroAuditoria.objects.create(
            usuario=request.user, acao="Resposta à permuta",
            objeto=obj.protocolo, detalhes="Permuta recusada pelo policial indicado."
        )
        destinatarios = [obj.solicitante.email] if obj.solicitante.email else []
        if destinatarios:
            transaction.on_commit(lambda: _notificar_resultado_com_pdf(
                destinatarios, f"Permuta recusada – Protocolo {obj.protocolo}",
                obj.protocolo, obj.tipo, obj.descricao or "Permuta recusada pelo policial indicado.",
                "INDEFERIDA", Solicitacao.objects.select_related("solicitante").get(pk=obj.pk), "solicitacao",
            ))
        messages.success(request, "Recusa registrada. A permuta foi encerrada e o solicitante será comunicado por e-mail.")
        return redirect("detalhe_solicitacao", pk=pk)

    # O policial já se autenticou no login. Para o aceite, basta validar
    # o código enviado ao e-mail; não solicitamos a senha novamente.
    pendente = request.session.get("solis_aceite_permuta_pendente")
    if pendente and pendente.get("solicitacao_id") == pk and pendente.get("usuario_id") == request.user.pk:
        codigo = request.POST.get("codigo", "").strip()
        registro = CodigoAssinatura.objects.filter(
            usuario=request.user, solicitacao=obj, utilizado=False,
            expira_em__gt=timezone.now()
        ).order_by("-criado_em").first()

        if not registro or registro.tentativas >= 5 or not check_password(codigo, registro.codigo_hash):
            if registro:
                registro.tentativas += 1
                registro.save(update_fields=["tentativas"])
            messages.error(request, "Código inválido, expirado ou limite de tentativas atingido.")
            return redirect("detalhe_solicitacao", pk=pk)

        policial = Policial.objects.filter(user=request.user).first()
        nome = request.user.get_full_name() or request.user.get_username()
        posto = policial.posto_graduacao if policial else ""
        papel = "Solicitado"
        cargo = "Policial indicado para permuta"
        doc_hash = hashlib.sha256(
            f"{obj.protocolo}|{obj.tipo}|{obj.descricao}|{obj.data_servico_solicitante}|{obj.data_servico_solicitado}".encode("utf-8")
        ).hexdigest()
        assinado_em = timezone.now()
        base = f"{obj.pk}|{request.user.pk}|{papel}|{nome}|{posto}|{cargo}|{doc_hash}|{assinado_em.isoformat()}"
        registro_hash = hashlib.sha256(base.encode("utf-8")).hexdigest()

        with transaction.atomic():
            tramitacao = TramitacaoSolicitacao.objects.select_for_update().get(pk=tramitacao.pk)
            if tramitacao.status_aceite != "aguardando":
                messages.error(request, "A permuta já recebeu uma resposta.")
                return redirect("detalhe_solicitacao", pk=pk)
            AssinaturaEletronica.objects.create(
                solicitacao=obj, usuario=request.user, papel=papel,
                nome_completo=nome, posto_graduacao=posto, cargo=cargo,
                documento_hash=doc_hash, registro_hash=registro_hash,
                ip_origem=request.META.get("REMOTE_ADDR"),
                user_agent=request.META.get("HTTP_USER_AGENT", "")[:255],
            )
            registro.utilizado = True
            registro.save(update_fields=["utilizado"])
            tramitacao.status_aceite = "aceita"
            tramitacao.aceite_em = assinado_em
            tramitacao.save(update_fields=["status_aceite", "aceite_em"])
            obj.etapa = "spo"
            obj.save(update_fields=["etapa"])
            RegistroAuditoria.objects.create(
                usuario=request.user, acao="Aceite e assinatura eletrônica da permuta",
                objeto=obj.protocolo, detalhes=f"Código validado; hash {registro_hash}"
            )
            protocolo_alerta = str(obj.protocolo)
            link_alerta = request.build_absolute_uri(reverse("detalhe_solicitacao", args=[obj.pk]))
            transaction.on_commit(lambda: _notificar_chefia_spo_apos_aceite(
                "permuta de serviço extra", protocolo_alerta, link_alerta
            ))

        request.session.pop("solis_aceite_permuta_pendente", None)
        messages.success(request, "Aceite confirmado. Assinatura digital registrada com hash.")
        return redirect("detalhe_solicitacao", pk=pk)

    email = (request.user.email or "").strip()
    if not email:
        messages.error(request, "Cadastre um e-mail válido no perfil antes de confirmar o aceite.")
        return redirect("perfil")

    codigo = f"{secrets.randbelow(1000000):06d}"
    CodigoAssinatura.objects.filter(
        usuario=request.user, solicitacao=obj, utilizado=False
    ).update(utilizado=True)
    CodigoAssinatura.objects.create(
        usuario=request.user, solicitacao=obj,
        codigo_hash=make_password(codigo),
        expira_em=timezone.now() + timedelta(minutes=10),
    )
    try:
        enviado = send_mail(
            "Código de confirmação do aceite da permuta – SOLIS",
            f"Seu código de confirmação é {codigo}. Ele expira em 10 minutos. Não compartilhe.",
            None, [email], fail_silently=False,
        )
    except Exception:
        logger.exception("Falha no envio do código de aceite da permuta.")
        enviado = 0

    if enviado != 1:
        CodigoAssinatura.objects.filter(
            usuario=request.user, solicitacao=obj, utilizado=False
        ).update(utilizado=True)
        messages.error(request, "Não foi possível enviar o código. O aceite não foi registrado.")
        return redirect("detalhe_solicitacao", pk=pk)

    request.session["solis_aceite_permuta_pendente"] = {
        "solicitacao_id": pk, "usuario_id": request.user.pk
    }
    messages.info(request, "Código enviado ao seu e-mail. Informe-o para concluir o aceite e registrar a assinatura digital.")
    return redirect("detalhe_solicitacao", pk=pk)


@login_required
def assinar_solicitacao(request, pk):
    if request.method != "POST":
        return HttpResponseForbidden("Ação não permitida.")
    obj = get_object_or_404(Solicitacao, pk=pk)
    tramitacao = getattr(obj, "tramitacao", None)
    if tramitacao and tramitacao.exige_aceite and obj.solicitante_id == request.user.pk:
        messages.info(request, "Como solicitante da permuta, não é necessária nenhuma assinatura adicional. Aguarde a decisão do Comandante.")
        return redirect("detalhe_solicitacao", pk=pk)
    permitido = obj.solicitante_id == request.user.pk or request.user.is_staff or (tramitacao and tramitacao.solicitado_id == request.user.pk)
    if not permitido:
        return HttpResponseForbidden("Você não participa desta solicitação.")
    if tramitacao and tramitacao.exige_aceite and tramitacao.status_aceite != "aceita" and obj.solicitante_id == request.user.pk:
        messages.error(request, "A assinatura do solicitante depende do aceite do policial indicado.")
        return redirect("detalhe_solicitacao", pk=pk)
    senha = request.POST.get("senha", "")
    if not request.user.check_password(senha):
        messages.error(request, "Senha incorreta.")
        return redirect("detalhe_solicitacao", pk=pk)
    pendente = request.session.get("solis_assinatura_pendente")
    if pendente and pendente.get("solicitacao_id") == pk and pendente.get("usuario_id") == request.user.pk:
        codigo = request.POST.get("codigo", "").strip()
        registro = CodigoAssinatura.objects.filter(usuario=request.user, solicitacao=obj, utilizado=False, expira_em__gt=timezone.now()).order_by("-criado_em").first()
        if not registro or registro.tentativas >= 5 or not check_password(codigo, registro.codigo_hash):
            if registro:
                registro.tentativas += 1
                registro.save(update_fields=["tentativas"])
            messages.error(request, "Código inválido, expirado ou limite de tentativas atingido.")
            return redirect("detalhe_solicitacao", pk=pk)
        policial = Policial.objects.filter(user=request.user).first()
        nome = request.user.get_full_name() or request.user.get_username()
        posto = policial.posto_graduacao if policial else ""
        papel = "Solicitante" if obj.solicitante_id == request.user.pk else ("Solicitado" if tramitacao and tramitacao.solicitado_id == request.user.pk else "Autoridade")
        cargo = papel
        doc_hash = hashlib.sha256(f"{obj.protocolo}|{obj.tipo}|{obj.descricao}".encode("utf-8")).hexdigest()
        assinado_em = timezone.now()
        base = f"{obj.pk}|{request.user.pk}|{papel}|{nome}|{posto}|{cargo}|{doc_hash}|{assinado_em.isoformat()}"
        registro_hash = hashlib.sha256(base.encode("utf-8")).hexdigest()
        AssinaturaEletronica.objects.create(solicitacao=obj, usuario=request.user, papel=papel, nome_completo=nome, posto_graduacao=posto, cargo=cargo, documento_hash=doc_hash, registro_hash=registro_hash, ip_origem=request.META.get("REMOTE_ADDR"), user_agent=request.META.get("HTTP_USER_AGENT", "")[:255])
        registro.utilizado = True
        registro.save(update_fields=["utilizado"])
        request.session.pop("solis_assinatura_pendente", None)
        RegistroAuditoria.objects.create(usuario=request.user, acao="Assinatura eletrônica", objeto=obj.protocolo, detalhes=f"{papel}; hash {registro_hash}")
        messages.success(request, "Assinatura autenticada e registrada.")
        return redirect("detalhe_solicitacao", pk=pk)
    email = (request.user.email or "").strip()
    if not email:
        messages.error(request, "Cadastre um e-mail válido no seu perfil antes de assinar.")
        return redirect("perfil")
    codigo = f"{secrets.randbelow(1000000):06d}"
    CodigoAssinatura.objects.filter(usuario=request.user, solicitacao=obj, utilizado=False).update(utilizado=True)
    CodigoAssinatura.objects.create(usuario=request.user, solicitacao=obj, codigo_hash=make_password(codigo), expira_em=timezone.now()+timedelta(minutes=10))
    try:
        enviado = send_mail("Código de confirmação de assinatura – SOLIS", f"Seu código é {codigo}. Validade de 10 minutos. Não compartilhe.", None, [email], fail_silently=False)
    except Exception:
        logger.exception("Falha no envio do código de assinatura.")
        enviado = 0
    if enviado != 1:
        CodigoAssinatura.objects.filter(usuario=request.user, solicitacao=obj, utilizado=False).update(utilizado=True)
        messages.error(request, "Não foi possível enviar o código. A assinatura não foi registrada.")
        return redirect("detalhe_solicitacao", pk=pk)
    request.session["solis_assinatura_pendente"] = {"solicitacao_id": pk, "usuario_id": request.user.pk}
    messages.info(request, "Código enviado. Informe-o no campo de confirmação para concluir a assinatura.")
    return redirect("detalhe_solicitacao", pk=pk)


def comandante_required(view):
    from functools import wraps
    @wraps(view)
    @login_required
    def _wrapped(request, *args, **kwargs):
        autorizado = request.user.is_superuser or request.user.groups.filter(name__in=["Comandante", "Subcomandante"]).exists()
        if not autorizado:
            return HttpResponseForbidden("Acesso exclusivo ao Comandante.")
        return view(request, *args, **kwargs)
    return _wrapped


def gestor_dispensas_required(view):
    """Permite concessão de dispensas ao Comando e ao Chefe da SPO."""
    from functools import wraps

    @wraps(view)
    @login_required
    def _wrapped(request, *args, **kwargs):
        user = request.user
        grupos = set(user.groups.values_list("name", flat=True))
        autorizado = user.is_superuser or bool(grupos.intersection({"Comandante", "Subcomandante"}))

        # O Chefe da SPO é identificado pelo grupo de chefia e pela
        # unidade organizacional SPO vinculada ao cadastro funcional.
        if not autorizado and "Chefe de seção" in grupos:
            policial = Policial.objects.select_related("unidade_organizacional").filter(user=user).first()
            unidade = policial.unidade_organizacional if policial else None
            if not unidade:
                unidade = UnidadeOrganizacional.objects.filter(responsavel=user, ativa=True).first()
            if unidade and unidade.ativa:
                sigla = (unidade.sigla or "").strip().casefold().replace(" ", "")
                nome = (unidade.nome or "").strip().casefold()
                autorizado = sigla == "spo" or "spo" in nome

        if not autorizado:
            return HttpResponseForbidden("Acesso restrito ao Comando e ao Chefe da SPO.")
        return view(request, *args, **kwargs)

    return _wrapped


@gestor_dispensas_required
def conceder_dispensas(request):
    policiais = Policial.objects.select_related("user").order_by("user__first_name", "matricula")
    if request.method == "POST" and request.POST.get("acao") == "revogar":
        ids = request.POST.getlist("creditos")
        todos = request.POST.get("revogar_todos") == "1"
        # Não usar select_related aqui: policial__user pode gerar LEFT OUTER JOIN
        # (user é anulável) e PostgreSQL não permite FOR UPDATE sobre o lado
        # nullable desse JOIN. O bloqueio deve atingir somente CreditoDispensa.
        qs = CreditoDispensa.objects.filter(
            quantidade_concedida__gt=models.F("quantidade_utilizada")
        )
        if not todos:
            if not ids:
                messages.error(request, "Selecione ao menos um crédito para revogar ou escolha TODOS.")
                return redirect("conceder_dispensas")
            qs = qs.filter(pk__in=ids)
        try:
            with transaction.atomic():
                revogados = 0
                for credito in qs.select_for_update():
                    saldo_anterior = credito.saldo
                    if saldo_anterior <= 0:
                        continue
                    credito.quantidade_concedida = credito.quantidade_utilizada
                    credito.save(update_fields=["quantidade_concedida"])
                    RegistroAuditoria.objects.create(
                        usuario=request.user,
                        acao="Revogação de créditos de dispensa",
                        objeto=str(credito.policial.matricula),
                        detalhes=(
                            f"Créditos revogados: {saldo_anterior}; "
                            f"utilizados preservados: {credito.quantidade_utilizada}; "
                            f"concessão: {credito.concessao_id}."
                        ),
                    )
                    revogados += 1
        except Exception:
            logger.exception(
                "Falha ao revogar créditos de dispensa. Usuário=%s; "
                "todos=%s; ids=%s",
                request.user.pk, todos, ids,
            )
            messages.error(
                request,
                "Não foi possível concluir a revogação. Nenhum crédito foi alterado; "
                "a operação foi revertida. Consulte os logs do serviço SOLIS no Render.",
            )
            return redirect("conceder_dispensas")

        messages.success(
            request,
            f"Revogação concluída: {revogados} registro(s) de crédito atualizado(s). "
            "As dispensas já utilizadas foram preservadas.",
        )
        return redirect("conceder_dispensas")

    if request.method == "POST":
        matricula = request.POST.get("matricula", "").strip()
        motivo = request.POST.get("motivo", "").strip()
        quantidade = request.POST.get("quantidade", "").strip()
        modalidade = request.POST.get("modalidade", "indeterminado")
        inicio = request.POST.get("prazo_inicio") or None
        fim = request.POST.get("prazo_fim") or None
        bloqueio_inicio = request.POST.get("bloqueio_inicio") or None
        bloqueio_fim = request.POST.get("bloqueio_fim") or None
        bloqueios_inicio = request.POST.getlist("bloqueio_inicio_lista")
        bloqueios_fim = request.POST.getlist("bloqueio_fim_lista")
        periodos_bloqueados = []
        if not bloqueios_inicio and bloqueio_inicio and bloqueio_fim:
            bloqueios_inicio, bloqueios_fim = [bloqueio_inicio], [bloqueio_fim]
        erros_bloqueios = len(bloqueios_inicio) != len(bloqueios_fim)
        if not erros_bloqueios:
            for ini, fim_data in zip(bloqueios_inicio, bloqueios_fim):
                if not ini and not fim_data:
                    continue
                try:
                    data_ini = date.fromisoformat(ini)
                    data_fim = date.fromisoformat(fim_data)
                    if data_ini > data_fim:
                        raise ValueError
                    periodos_bloqueados.append({"inicio": data_ini.isoformat(), "fim": data_fim.isoformat()})
                except (TypeError, ValueError):
                    erros_bloqueios = True
                    break
        bloquear_fins_semana = request.POST.get("bloquear_fins_semana") == "on"
        bloquear_feriados = request.POST.get("bloquear_feriados") == "on"
        todos = matricula == "__TODOS__"
        policial = policiais.filter(matricula=matricula).first() if not todos else None
        erros = []
        try:
            quantidade = int(quantidade)
            if quantidade < 1:
                raise ValueError
        except (TypeError, ValueError):
            quantidade = 0
            erros.append("Informe uma quantidade de dispensas maior que zero.")
        if not todos and not policial:
            erros.append("Matrícula não encontrada.")
        if todos and not policiais.exists():
            erros.append("Não há policiais cadastrados para receber a concessão.")
        if not motivo:
            erros.append("Informe o motivo da concessão.")
        if modalidade == "periodo" and (not inicio or not fim or inicio > fim):
            erros.append("Informe um período válido para utilização.")
        if modalidade not in ("indeterminado", "periodo"):
            erros.append("Modalidade de prazo inválida.")
        if erros_bloqueios:
            erros.append("Informe corretamente todos os períodos bloqueados. Cada início deve ter um fim posterior ou igual.")
        if erros:
            for erro in erros:
                messages.error(request, erro)
        else:
            with transaction.atomic():
                concessao = ConcessaoDispensa.objects.create(
                    comandante=request.user, motivo=motivo,
                    prazo_inicio=inicio if modalidade == "periodo" else None,
                    prazo_fim=fim if modalidade == "periodo" else None,
                    bloqueio_inicio=bloqueio_inicio, bloqueio_fim=bloqueio_fim,
                    periodos_bloqueados=periodos_bloqueados,
                    bloquear_fins_semana=bloquear_fins_semana,
                    bloquear_feriados=bloquear_feriados,
                )
                destinatarios = list(policiais) if todos else [policial]
                for destinatario in destinatarios:
                    CreditoDispensa.objects.create(concessao=concessao, policial=destinatario, quantidade_concedida=quantidade)
                    RegistroAuditoria.objects.create(
                        usuario=request.user, acao="Concessão de dispensas",
                        objeto=destinatario.matricula,
                        detalhes=f"{quantidade} crédito(s); motivo: {motivo}; concessão em lote: {'sim' if todos else 'não'}",
                    )
            if todos:
                messages.success(request, f"{quantidade} dispensa(s) concedida(s) individualmente a {len(destinatarios)} policiais.")
            else:
                messages.success(request, f"{quantidade} dispensa(s) concedida(s) a {policial.user.get_full_name() or policial.matricula}.")
            return redirect("conceder_dispensas")
    creditos = CreditoDispensa.objects.select_related("policial__user", "concessao").order_by("-criado_em")
    return render(request, "gestao/conceder_dispensas.html", {"policiais": policiais, "creditos": creditos})


@login_required
def seus_creditos(request):
    policial = Policial.objects.filter(user=request.user).first()
    creditos = CreditoDispensa.objects.select_related("concessao").filter(policial=policial) if policial else CreditoDispensa.objects.none()
    creditos = creditos.order_by("-criado_em")
    saldo = sum(c.saldo for c in creditos)
    return render(request, "gestao/seus_creditos.html", {"creditos": creditos, "saldo": saldo, "policial_vinculado": bool(policial)})


@comandante_required
def escala_teste(request):
    policiais = Policial.objects.select_related("user").order_by("user__first_name", "matricula")
    if request.method == "POST":
        acao = request.POST.get("acao")
        data = request.POST.get("data", "")
        try:
            from datetime import date
            dia = date.fromisoformat(data)
        except (TypeError, ValueError):
            messages.error(request, "Informe uma data válida.")
            return redirect("escala_teste")
        if acao == "criar":
            titulo = request.POST.get("titulo", "").strip() or "Escala de teste"
            EscalaServico.objects.get_or_create(data=dia, defaults={"titulo": titulo, "criada_por": request.user, "ambiente_teste": True})
            messages.success(request, "Dia incluído na escala de teste.")
        elif acao == "adicionar":
            escala = get_object_or_404(EscalaServico, data=dia, ambiente_teste=True)
            policial = policiais.filter(matricula=request.POST.get("matricula", "").strip()).first()
            if not policial:
                messages.error(request, "Matrícula não encontrada.")
            else:
                EscalaPolicial.objects.get_or_create(escala=escala, policial=policial, defaults={"status": "escalado"})
                messages.success(request, "Policial incluído na escala de teste.")
        return redirect("escala_teste")
    escalas = EscalaServico.objects.filter(ambiente_teste=True).prefetch_related("integrantes__policial__user", "dispensas").order_by("-data")[:30]
    return render(request, "gestao/escala_teste.html", {"escalas": escalas, "policiais": policiais})



def _motivo_bloqueio_dispensa(dia, concessao):
    """Retorna o motivo pelo qual a data não pode ser escolhida nesta concessão."""
    periodos = list(concessao.periodos_bloqueados or [])
    if concessao.bloqueio_inicio and concessao.bloqueio_fim:
        periodos.append({"inicio": concessao.bloqueio_inicio.isoformat(), "fim": concessao.bloqueio_fim.isoformat()})
    for periodo in periodos:
        try:
            inicio = date.fromisoformat(periodo.get("inicio", ""))
            fim = date.fromisoformat(periodo.get("fim", ""))
            if inicio <= dia <= fim:
                return "Período bloqueado, escolha outra data."
        except (TypeError, ValueError, AttributeError):
            continue
    if concessao.bloquear_fins_semana and dia.weekday() >= 5:
        return "Período bloqueado, escolha outra data. Sábados e domingos não estão disponíveis."
    if concessao.bloquear_feriados:
        import holidays
        feriados_ba = holidays.country_holidays("BR", subdiv="BA", years=[dia.year])
        nome_feriado = feriados_ba.get(dia)
        if nome_feriado:
            return f"Período bloqueado, escolha outra data. {nome_feriado}."
    return ""


def _motivo_bloqueio_global_beneficio(dia):
    """Aplica períodos bloqueados pelo Comandante a qualquer folga/dispensa."""
    concessoes = ConcessaoDispensa.objects.all().only(
        "bloqueio_inicio", "bloqueio_fim", "periodos_bloqueados",
        "bloquear_fins_semana", "bloquear_feriados"
    )
    for concessao in concessoes.iterator():
        motivo = _motivo_bloqueio_dispensa(dia, concessao)
        if motivo:
            return motivo
    return ""


def _secao_operacional_abrangida(secao):
    """Identifica as seções operacionais do 2º ao 5º PEL."""
    import re
    valor = (secao or "").upper().replace("º", "O").replace("°", "O")
    valor = re.sub(r"\s+", " ", valor).strip()
    return bool(re.search(r"\b[2-5]O\s*PEL\b", valor))


def _efetivo_operacional_disponivel(escala):
    """Conta matrículas distintas escaladas nos PEL 2º a 5º, incluindo Motociclista e PETO."""
    registros = EscalaPolicial.objects.filter(escala=escala, status="escalado").exclude(
        codigo_original=""
    ).only("matricula_importada", "policial_id", "secao", "codigo_original")
    matriculas = set()
    for item in registros.iterator():
        if not _secao_operacional_abrangida(item.secao):
            continue
        horario, _, _ = _codigo_legendado(item.codigo_original)
        if not horario:
            continue
        chave = (item.matricula_importada or "").strip()
        if not chave and item.policial_id:
            chave = f"policial:{item.policial_id}"
        if chave:
            matriculas.add(chave)
    return len(matriculas)


def _motivo_limite_efetivo_dispensa(escala, policial):
    efetivo = _efetivo_operacional_disponivel(escala)
    possui_registro_operacional = False
    registros = EscalaPolicial.objects.filter(
        escala=escala, policial=policial, status="escalado"
    ).exclude(codigo_original="").only("secao", "codigo_original")
    for item in registros:
        horario, _, _ = _codigo_legendado(item.codigo_original)
        if horario and _secao_operacional_abrangida(item.secao):
            possui_registro_operacional = True
            break
    if not possui_registro_operacional:
        return ""
    efetivo_apos_dispensa = efetivo - 1
    if efetivo_apos_dispensa < 7:
        return (f"Dispensa não permitida: o efetivo operacional ficaria com "
                f"{efetivo_apos_dispensa} policial(is), abaixo do mínimo de 7.")
    return ""


@login_required
def verificar_data_beneficio(request):
    """Verifica escala oficial e efetivo mínimo antes do protocolo de folga/dispensa."""
    from datetime import date
    try:
        dia = date.fromisoformat(request.GET.get("data", ""))
    except (TypeError, ValueError):
        return JsonResponse({"permitida": False, "mensagem": "Informe uma data válida."}, status=400)
    policial = Policial.objects.filter(user=request.user).first()
    if not policial:
        return JsonResponse({"permitida": False, "mensagem": "Cadastro funcional não localizado."}, status=403)
    escala = EscalaServico.objects.filter(
        data=dia, ambiente_teste=False, importacao__isnull=False
    ).first()
    if not escala:
        return JsonResponse({
            "permitida": False,
            "mensagem": "Não existe escala oficial importada para a data pretendida.",
        })
    motivo = _motivo_bloqueio_global_beneficio(dia)
    if not motivo:
        motivo = _motivo_limite_efetivo_dispensa(escala, policial)
    return JsonResponse({
        "permitida": not bool(motivo),
        "mensagem": motivo or "Data disponível. Os períodos bloqueados e o efetivo mínimo foram respeitados.",
    })


@login_required
def verificar_data_dispensa(request):
    from datetime import date
    try:
        dia = date.fromisoformat(request.GET.get("data", ""))
        credito_id = int(request.GET.get("credito_id", ""))
    except (TypeError, ValueError):
        return JsonResponse({"permitida": False, "mensagem": "Informe uma data válida."}, status=400)
    policial = Policial.objects.filter(user=request.user).first()
    credito = CreditoDispensa.objects.select_related("concessao").filter(pk=credito_id, policial=policial).first()
    if not credito or credito.saldo < 1:
        return JsonResponse({"permitida": False, "mensagem": "Crédito indisponível."}, status=403)
    motivo = _motivo_bloqueio_global_beneficio(dia)
    if not motivo:
        motivo = _motivo_bloqueio_dispensa(dia, credito.concessao)
    if not motivo:
        escala = EscalaServico.objects.filter(data=dia, ambiente_teste=False, importacao__isnull=False).first()
        if not escala:
            motivo = "Não existe escala oficial importada para essa data."
        else:
            motivo = _motivo_limite_efetivo_dispensa(escala, policial)
    return JsonResponse({"permitida": not bool(motivo), "mensagem": motivo or "Data disponível para solicitação."})


@login_required
def solicitar_dispensa_autorizada(request):
    if request.method != "POST":
        return redirect("seus_creditos")
    policial = get_object_or_404(Policial, user=request.user)
    try:
        from datetime import date
        dia = date.fromisoformat(request.POST.get("data_utilizacao", ""))
        credito_id = int(request.POST.get("credito_id", ""))
    except (TypeError, ValueError):
        messages.error(request, "Informe uma data válida.")
        return redirect("seus_creditos")
    with transaction.atomic():
        escala = EscalaServico.objects.select_for_update().filter(data=dia, ambiente_teste=False, importacao__isnull=False).first()
        if not escala:
            messages.error(request, "Não existe escala oficial importada para essa data.")
            return redirect("seus_creditos")
        credito = CreditoDispensa.objects.select_for_update().select_related("concessao").filter(pk=credito_id, policial=policial).first()
        if not credito or credito.saldo < 1:
            messages.error(request, "Você não possui saldo disponível neste crédito.")
            return redirect("seus_creditos")
        concessao = credito.concessao
        motivo_bloqueio_global = _motivo_bloqueio_global_beneficio(dia)
        if motivo_bloqueio_global:
            messages.error(request, motivo_bloqueio_global)
            return redirect("seus_creditos")
        if concessao.prazo_inicio and dia < concessao.prazo_inicio or concessao.prazo_fim and dia > concessao.prazo_fim:
            messages.error(request, "A data está fora do prazo de utilização concedido.")
            return redirect("seus_creditos")
        motivo_bloqueio = _motivo_bloqueio_dispensa(dia, concessao)
        if motivo_bloqueio:
            messages.error(request, motivo_bloqueio)
            return redirect("seus_creditos")
        integrantes = list(EscalaPolicial.objects.select_for_update().filter(escala=escala, policial=policial, status="escalado").exclude(codigo_original=""))
        if not integrantes:
            messages.error(request, "Você não possui jornada de serviço registrada nesta data na escala oficial. A dispensa não foi registrada.")
            return redirect("seus_creditos")
        motivo_efetivo = _motivo_limite_efetivo_dispensa(escala, policial)
        if motivo_efetivo:
            messages.error(request, motivo_efetivo)
            return redirect("seus_creditos")
        if UtilizacaoDispensa.objects.filter(policial=policial, data_utilizacao=dia, status="autorizada").exists():
            messages.error(request, "Você já possui dispensa registrada nessa data.")
            return redirect("seus_creditos")
        total_dia = UtilizacaoDispensa.objects.filter(data_utilizacao=dia, status="autorizada").count()
        if total_dia >= 2:
            messages.error(request, "Limite diário atingido: já existem dois policiais dispensados nesta data.")
            return redirect("seus_creditos")
        UtilizacaoDispensa.objects.create(credito=credito, policial=policial, escala=escala, data_utilizacao=dia)
        credito.quantidade_utilizada += 1
        credito.save(update_fields=["quantidade_utilizada"])
        for integrante in integrantes:
            integrante.status = "dispensado"
            integrante.observacao = "Dispensa concedida pelo Comandante; utilização registrada automaticamente."
            integrante.save(update_fields=["status", "observacao"])
        RegistroAuditoria.objects.create(usuario=request.user, acao="Utilização de dispensa autorizada", objeto=policial.matricula, detalhes=f"Data: {dia:%d/%m/%Y}; escala oficial importada; ciência registrada sem nova assinatura.")
    messages.success(request, "Dispensa registrada. A escala oficial foi atualizada e a chefia possui o registro de ciência no histórico.")
    return redirect("seus_creditos")


@login_required
def consultar_policial_matricula(request):
    """Retorna os dados funcionais para preenchimento automático de abono/permuta."""
    matricula = (request.GET.get("matricula") or "").strip()
    if not matricula:
        return JsonResponse({"encontrado": False, "mensagem": "Informe a matrícula."}, status=400)
    policial = Policial.objects.select_related("user").filter(matricula__iexact=matricula, user__is_active=True).first()
    if not policial:
        return JsonResponse({"encontrado": False, "mensagem": "Matrícula não localizada ou usuário inativo."}, status=404)
    return JsonResponse({
        "encontrado": True,
        "id": policial.user_id,
        "matricula": policial.matricula,
        "nome": policial.user.get_full_name() or policial.user.get_username(),
        "email": policial.user.email or "",
        "posto_graduacao": policial.posto_graduacao or "",
        "unidade": policial.unidade or "",
        "pelotao": policial.pelotao or "",
        "telefone": policial.telefone or "",
    })


def _codigo_legendado(codigo):
    legenda = {
        "A1":("08:00-12:00 / 14:00-18:00",8,0),"A2":("12:00-20:00",8,0),"A3":("07:00-12:00 / 13:00-16:00",8,0),
        "A4":("08:00-12:00 / 13:00-17:00",8,0),"A5":("11:00-19:00",8,0),"A6":("07:00-15:00",8,0),
        "A7":("06:00-14:00",8,0),"A8":("10:00-18:00",8,0),"A9":("08:00-16:00",8,0),
        "A10":("14:00-22:00",8,0),"A11":("07:00-11:00 / 15:00-19:00",8,0),"A12":("09:00-17:00",8,0),
        "A13":("15:00-23:00",7,1),"A14":("23:00-07:00",2,0),
        "B1":("07:00-13:00",6,0),"B2":("13:00-19:00",6,0),"B3":("12:00-18:00",6,0),"B4":("16:00-22:00",6,0),
        "B5":("11:00-17:00",6,0),"B6":("08:00-14:00",6,0),"B7":("15:00-21:00",6,0),"B8":("14:00-20:00",6,0),
        "C1":("07:00-19:00",12,0),"C2":("19:00-07:00",5,7),"C3":("08:00-20:00",12,0),"C4":("20:00-08:00",5,7),
        "C5":("07:00-12:00 / 13:00-20:00",12,0),"C6":("06:00-12:00 / 13:00-19:00",12,0),
        "C7":("06:00-12:00 / 14:00-20:00",12,0),"C8":("06:30-18:30",12,0),"C9":("18:30-06:30",5,7),
        "D1":("06:00-12:00 / 13:00-20:00",13,0),"D2":("07:00-20:00",13,0),"D3":("18:00-07:00",6,0),"D4":("18:30-07:30",6,0),
        "E1":("08:00-12:00 / 13:00-16:00",7,0),"E2":("07:00-14:00",7,0),"E3":("13:00-20:00",0,7),
        "E4":("14:00-21:00",0,7),"E5":("17:00-00:00",6,1),
        "F1":("08:00-08:00 (24h)",17,7),"F2":("09:00-09:00 (24h)",17,7),
        "G1":("16:00-08:00",9,7),"G2":("15:00-07:00",9,7),"G3":("07:00-23:00",15,1),"G4":("08:00-00:00",14,2),
        "H1":("08:00-13:00",5,0),"H2":("13:00-18:00",5,0),"I1":("08:00-18:00",10,0),"I2":("09:00-19:00",10,0),
        "J1":("11:00-07:00",13,7),"L1":("07:00-18:00",11,0),"L2":("07:30-18:30",11,0),
        "M1":("08:00-12:00",4,0),"M2":("14:00-18:00",4,0),
    }
    return legenda.get((codigo or "").strip().upper(), ("",0,0))


def _parse_data_intervalo(texto, ano):
    import re
    m = re.search(r"(\d{1,2})/(\d{1,2})\s*a\s*(\d{1,2})/(\d{1,2})(?:/(\d{4}))?", texto or "", re.I)
    if not m:
        return None, None
    d1,m1,d2,m2,ano_fim=m.groups()
    try:
        inicio=date(int(ano),int(m1),int(d1))
        fim=date(int(ano_fim or ano),int(m2),int(d2))
        return inicio,fim
    except ValueError:
        return None,None


@transaction.atomic
@login_required
def importar_escala_oficial(request):
    if not (request.user.is_staff or request.user.is_superuser):
        return HttpResponseForbidden("Acesso exclusivo à gestão.")
    if request.method == "POST":
        arquivo=request.FILES.get("arquivo")
        if not arquivo or not arquivo.name.lower().endswith(".pdf"):
            messages.error(request,"Selecione o PDF oficial da escala.")
            return redirect("importar_escala_oficial")
        try:
            import pdfplumber
            from datetime import date, timedelta
            with pdfplumber.open(arquivo) as pdf:
                texto="\n".join(p.extract_text() or "" for p in pdf.pages)
                periodo=re.search(r"DE\s*(\d{2}/\d{2}/\d{4})\s*A\s*(\d{2}/\d{2}/\d{4})",texto,re.I)
                if not periodo:
                    raise ValueError("Não foi possível identificar o período no cabeçalho do PDF.")
                inicio=date.fromisoformat("-".join(reversed(periodo.group(1).split("/"))))
                fim=date.fromisoformat("-".join(reversed(periodo.group(2).split("/"))))
                if (fim-inicio).days>62:
                    raise ValueError("O período informado é maior que 62 dias.")
                titulo=f"Escala oficial {inicio:%m/%Y} - 95ª CIPM"
                importacoes_anteriores = ImportacaoEscala.objects.filter(
                    ativa=True, periodo_inicio__lte=fim, periodo_fim__gte=inicio
                )
                escalas_existentes = EscalaServico.objects.filter(
                    data__range=(inicio, fim), importacao__isnull=False
                )
                if (importacoes_anteriores.exists() or escalas_existentes.exists()) and request.POST.get("confirmar_substituicao") != "1":
                    raise ValueError(
                        "Já existe escala oficial para parte desse período. "
                        "Marque a confirmação de substituição e envie novamente o PDF para substituir a escala anterior."
                    )
                if request.POST.get("confirmar_substituicao") == "1":
                    # Preserva os registros de utilização de dispensa (que apontam para EscalaServico),
                    # mas substitui as linhas importadas da escala no intervalo confirmado.
                    EscalaPolicial.objects.filter(escala__data__range=(inicio, fim), escala__importacao__isnull=False).delete()
                    importacoes_anteriores.update(ativa=False)
                imp=ImportacaoEscala.objects.create(titulo=titulo,arquivo=arquivo,periodo_inicio=inicio,periodo_fim=fim,importada_por=request.user)
                for codigo in ["A1","A2","A3","A4","A5","A6","A7","A8","A9","A10","A11","A12","A13","A14","B1","B2","B3","B4","B5","B6","B7","B8","C1","C2","C3","C4","C5","C6","C7","C8","C9","D1","D2","D3","D4","E1","E2","E3","E4","E5","F1","F2","G1","G2","G3","G4","H1","H2","I1","I2","J1","L1","L2","M1","M2"]:
                    horario,hd,hn=_codigo_legendado(codigo)
                    CodigoJornada.objects.update_or_create(codigo=codigo,defaults={"horario":horario,"horas_diurnas":hd,"horas_noturnas":hn})
                pendencias=[]
                total=0
                for page_index in range(min(3,len(pdf.pages))):
                    tables=pdf.pages[page_index].extract_tables()
                    if not tables: continue
                    table=tables[0]
                    secao=""
                    for row_index,row in enumerate(table):
                        vals=[(x or "").replace("\n"," ").strip() for x in row]
                        mat_idx=next((i for i,x in enumerate(vals) if re.fullmatch(r"\d{7,9}",x)),None)
                        if mat_idx is None: continue
                        nome_idx=mat_idx+1
                        matricula=vals[mat_idx]
                        nome=vals[nome_idx] if nome_idx<len(vals) else ""
                        if not nome: continue
                        if vals[0] and not re.fullmatch(r"\d{7,9}",vals[0]): secao=vals[0]
                        if page_index==0:
                            grupo=""
                            funcao=vals[1] if len(vals)>1 else ""
                            numero=vals[2] if len(vals)>2 else ""
                        else:
                            grupo=vals[1] if len(vals)>1 else ""
                            funcao=vals[2] if len(vals)>2 else ""
                            numero=vals[3] if len(vals)>3 else ""
                        day_start=mat_idx+2
                        policial=Policial.objects.filter(matricula=matricula).first()
                        if not policial:
                            pendencias.append({"matricula":matricula,"nome":nome,"secao":secao,"pagina":page_index+1})
                        for offset in range((fim-inicio).days+1):
                            dia=inicio+timedelta(days=offset)
                            codigo=vals[day_start+offset].strip().upper() if day_start+offset<len(vals) else ""
                            if any("VIDE ESCALA INTERNA DA SOINT" in (x or "").upper() for x in vals[day_start:day_start+(fim-inicio).days+1]):
                                codigo="VIDE ESCALA INTERNA DA SOINT"
                            horario,hd,hn=_codigo_legendado(codigo)
                            escala,_=EscalaServico.objects.get_or_create(data=dia,defaults={"titulo":titulo,"criada_por":request.user,"ambiente_teste":False,"importacao":imp})
                            if escala.importacao_id!=imp.pk:
                                escala.importacao=imp; escala.titulo=titulo; escala.ambiente_teste=False; escala.save(update_fields=["importacao","titulo","ambiente_teste"])
                            EscalaPolicial.objects.create(
                                escala=escala,policial=policial,matricula_importada=matricula,nome_importado=nome,
                                numero_ordem=numero,secao=secao,grupo=grupo,funcao=funcao,
                                codigo_original=codigo,horario_original=horario,horas_diurnas=hd,horas_noturnas=hn,
                                horas_total=hd+hn,linha_origem=row_index+1,
                                status="escalado" if codigo and horario else ("situacao" if codigo else "sem_escala"),
                                observacao="Escala interna não detalhada neste documento." if "VIDE ESCALA" in codigo else "",
                            )
                        total+=1
                # Registra afastamentos e demais situações funcionais constantes da página 4.
                if len(pdf.pages)>3 and pdf.pages[3].extract_tables():
                    for row in pdf.pages[3].extract_tables()[0]:
                        vals=[(x or "").replace("\n"," ").strip() for x in row]
                        if len(vals)<7 or not re.fullmatch(r"\d{7,9}",vals[4] or ""): continue
                        cod,situacao,numero,matricula,nome,especificacao=vals[1:7]
                        policial=Policial.objects.filter(matricula=matricula).first()
                        ini,ter=_parse_data_intervalo(especificacao,inicio.year)
                        if not ini:
                            pendencias.append({"matricula":matricula,"nome":nome,"situacao":situacao,"observacao":"Período não indicado no PDF; requer conferência da gestão."})
                            continue
                        cursor=max(ini,inicio); limite=min(ter,fim)
                        while cursor<=limite:
                            escala,_=EscalaServico.objects.get_or_create(data=cursor,defaults={"titulo":titulo,"criada_por":request.user,"ambiente_teste":False,"importacao":imp})
                            if escala.importacao_id!=imp.pk:
                                escala.importacao=imp; escala.titulo=titulo; escala.ambiente_teste=False; escala.save(update_fields=["importacao","titulo","ambiente_teste"])
                            EscalaPolicial.objects.create(escala=escala,policial=policial,matricula_importada=matricula,nome_importado=nome,numero_ordem=numero,secao="OUTRAS SITUAÇÕES",funcao=situacao,codigo_original=cod,status="situacao",observacao=especificacao,linha_origem=4)
                            cursor+=timedelta(days=1)
                        total+=1
                imp.total_linhas=total
                imp.vinculados=total-len(pendencias)
                imp.nao_vinculados=len(pendencias)
                imp.pendencias_vinculo=pendencias
                imp.save(update_fields=["total_linhas","vinculados","nao_vinculados","pendencias_vinculo"])
            messages.success(request,f"Escala importada: {total} registros de efetivo; {len(pendencias)} matrícula(s) precisam de vínculo no cadastro.")
            return redirect("escala_digital_importacao", importacao_id=imp.pk)
        except Exception as exc:
            logger.exception("Falha na importação da escala oficial")
            messages.error(request,f"Falha na importação: {exc}")
            return redirect("importar_escala_oficial")
    return render(request,"gestao/importar_escala.html")


@login_required
def escala_digital(request, importacao_id=None):
    if not (request.user.is_staff or request.user.is_superuser):
        return HttpResponseForbidden("Acesso exclusivo à gestão.")
    importacoes=ImportacaoEscala.objects.all()
    imp=get_object_or_404(ImportacaoEscala,pk=importacao_id) if importacao_id else importacoes.first()
    if not imp: return render(request,"gestao/escala_digital.html",{"importacoes":importacoes,"imp":None})
    if request.method=="POST":
        item=get_object_or_404(EscalaPolicial,pk=request.POST.get("item_id"),escala__importacao=imp)
        if item.status=="dispensado":
            messages.error(request,"Registro de dispensa autorizada não pode ser editado manualmente.")
        else:
            item.codigo_original=request.POST.get("codigo","").strip().upper()
            codigos_validos=[f"{p}{n}" for p,limite in [("A",14),("B",8),("C",9),("D",4),("E",5),("F",2),("G",4),("H",2),("I",2),("J",1),("L",2),("M",2)] for n in range(1,limite+1)]
            if item.codigo_original and item.codigo_original not in codigos_validos and item.codigo_original not in ["F","LE","CA","JMS","T","AP","FE","TAP","AG","EC","AO","I","TR","LM","CR","DE"]:
                messages.error(request,"Código não consta na legenda oficial. Nenhuma alteração foi salva.")
                return redirect("escala_digital_importacao",importacao_id=imp.pk)
            item.funcao=request.POST.get("funcao","").strip()
            item.grupo=request.POST.get("grupo","").strip()
            item.observacao=request.POST.get("observacao","").strip()
            horario,hd,hn=_codigo_legendado(item.codigo_original)
            item.horario_original=horario
            item.horas_diurnas=hd; item.horas_noturnas=hn; item.horas_total=hd+hn
            item.status="escalado" if item.codigo_original and horario else ("situacao" if item.codigo_original else "sem_escala")
            item.save()
            RegistroAuditoria.objects.create(usuario=request.user,acao="Edição da escala digital",objeto=f"{item.matricula_importada} - {item.escala.data}",detalhes=f"Código {item.codigo_original}; função {item.funcao}")
            messages.success(request,"Escala atualizada e alteração registrada no histórico.")
        return redirect("escala_digital_importacao",importacao_id=imp.pk)
    dias=imp.dias.prefetch_related("integrantes").order_by("data")
    dia_selecionado=request.GET.get("dia")
    dia_obj=dias.filter(data=dia_selecionado).first() if dia_selecionado else dias.first()
    itens=dia_obj.integrantes.filter(status="escalado").exclude(nome_importado="").order_by("nome_importado").distinct() if dia_obj else []
    return render(request,"gestao/escala_digital.html",{"importacoes":importacoes,"imp":imp,"dias":dias,"dia_obj":dia_obj,"itens":itens})
