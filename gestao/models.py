import uuid
from django.conf import settings
from django.db import models
from django.utils import timezone

TIPOS_SOLICITACAO = [
    ("viagem", "Autorização para viajar"),
    ("outra_unidade", "Autorização para tirar serviço em outra unidade"),
    ("apreensao", "Dispensa por apreensão"),
    ("folga", "Folga"),
    ("licenca_premio", "Licença-prêmio"),
    ("outras", "Outras"),
]
TIPOS_ABONO = [("ordinario", "Abono de serviço ordinário"), ("extraordinario", "Abono de serviço extraordinário")]
ETAPAS = [
    ("spo", "Aguardando parecer da SPO"),
    ("subcomandante", "Aguardando parecer do Subcomandante"),
    ("comandante", "Aguardando decisão do Comandante"),
    ("concluida", "Concluída"),
    ("indeferida", "Indeferida"),
]

class Policial(models.Model):
    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True)
    matricula = models.CharField(max_length=30, unique=True)
    pelotao = models.CharField(max_length=2, default="00")
    posto_graduacao = models.CharField(max_length=80, blank=True)
    unidade = models.CharField(max_length=120, default="95ª CIPM")
    telefone = models.CharField(max_length=30, blank=True)
    foto = models.FileField(upload_to="policiais/perfil/", blank=True, null=True)
    unidade_organizacional = models.ForeignKey("UnidadeOrganizacional", null=True, blank=True, on_delete=models.PROTECT, related_name="policiais")
    def __str__(self):
        nome = self.user.get_full_name() if self.user else "Sem usuário vinculado"
        return f"{nome} ({self.matricula})"

class Solicitacao(models.Model):
    protocolo = models.CharField(max_length=40, unique=True, editable=False)
    solicitante = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    # O tipo é dinâmico: seu nome vem do cadastro TipoSolicitacao.
    # Não usar choices fixas aqui, pois isso rejeita modalidades cadastradas no sistema.
    tipo = models.CharField(max_length=120)
    descricao = models.TextField()
    # Datas dos dois serviços envolvidos na permuta; preenchidas obrigatoriamente nesse tipo.
    data_servico_solicitante = models.DateField(null=True, blank=True)
    data_servico_solicitado = models.DateField(null=True, blank=True)
    data_criacao = models.DateTimeField(default=timezone.now)
    etapa = models.CharField(max_length=20, choices=ETAPAS, default="spo")
    parecer_spo = models.TextField(blank=True)
    parecer_subcomandante = models.TextField(blank=True)
    decisao_comandante = models.TextField(blank=True)
    alerta_subcomandante_enviado_em = models.DateTimeField(null=True, blank=True)
    unidade_origem = models.ForeignKey("UnidadeOrganizacional", null=True, blank=True, on_delete=models.PROTECT, related_name="solicitacoes")
    def __str__(self):
        return f"{self.tipo} - {self.protocolo}"

class Abono(models.Model):
    protocolo = models.UUIDField(default=uuid.uuid4, editable=False, unique=True)
    tipo = models.CharField(max_length=20, choices=TIPOS_ABONO)
    solicitante = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="abonos_criados")
    email_solicitado = models.EmailField()
    nome_solicitado = models.CharField(max_length=160)
    matricula_solicitado = models.CharField(max_length=30)
    dados_servico = models.TextField()
    data_servico = models.DateField(null=True, blank=True)
    token_aceite = models.UUIDField(default=uuid.uuid4, editable=False, unique=True)
    aceito_em = models.DateTimeField(null=True, blank=True)
    aceito_por = models.EmailField(blank=True)
    codigo_aceite_hash = models.CharField(max_length=128, blank=True)
    codigo_aceite_expira_em = models.DateTimeField(null=True, blank=True)
    codigo_aceite_tentativas = models.PositiveSmallIntegerField(default=0)
    status = models.CharField(max_length=30, default="aguardando_aceite")
    unidade_origem = models.ForeignKey("UnidadeOrganizacional", null=True, blank=True, on_delete=models.PROTECT, related_name="abonos")
    etapa = models.CharField(max_length=20, choices=[("aguardando_aceite", "Aguardando aceite"), ("spo", "Aguardando chefe responsável"), ("subcomandante", "Aguardando Subcomandante"), ("comandante", "Aguardando Comandante"), ("concluida", "Concluída"), ("indeferida", "Indeferida")], default="aguardando_aceite")
    parecer_chefe = models.TextField(blank=True)
    parecer_subcomandante = models.TextField(blank=True)
    decisao_comandante = models.TextField(blank=True)
    alerta_subcomandante_enviado_em = models.DateTimeField(null=True, blank=True)
    data_criacao = models.DateTimeField(default=timezone.now)
    def __str__(self):
        return f"Abono {self.protocolo}"

class RegistroAuditoria(models.Model):
    usuario = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL)
    acao = models.CharField(max_length=120)
    objeto = models.CharField(max_length=120)
    data_hora = models.DateTimeField(default=timezone.now)
    detalhes = models.TextField(blank=True)


class TipoSolicitacao(models.Model):
    nome = models.CharField(max_length=120, unique=True)
    descricao = models.TextField(blank=True)
    ativo = models.BooleanField(default=True)
    criado_em = models.DateTimeField(default=timezone.now)

    class Meta:
        ordering = ["nome"]
        verbose_name = "Tipo de solicitação"
        verbose_name_plural = "Tipos de solicitação"

    def __str__(self):
        return self.nome


class CodigoRecuperacaoSenha(models.Model):
    CANAIS = [("email", "E-mail"), ("whatsapp", "WhatsApp")]
    usuario = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="codigos_recuperacao")
    codigo_hash = models.CharField(max_length=128)
    canal = models.CharField(max_length=12, choices=CANAIS)
    criado_em = models.DateTimeField(default=timezone.now)
    expira_em = models.DateTimeField()
    tentativas = models.PositiveSmallIntegerField(default=0)
    utilizado = models.BooleanField(default=False)

    class Meta:
        ordering = ["-criado_em"]

    def __str__(self):
        return f"Recuperação de senha de {self.usuario_id} ({self.canal})"


class AnexoSolicitacao(models.Model):
    solicitacao = models.ForeignKey(Solicitacao, on_delete=models.CASCADE, related_name="anexos")
    arquivo = models.FileField(upload_to="solicitacoes/comprovantes/%Y/%m/")
    nome_original = models.CharField(max_length=255)
    enviado_em = models.DateTimeField(default=timezone.now)
    enviado_por = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)

    def __str__(self):
        return f"Anexo {self.nome_original} - {self.solicitacao.protocolo}"


class PerfilUsuario(models.Model):
    usuario = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="perfil_solis")
    foto = models.FileField(upload_to="perfis/usuarios/")

    def __str__(self):
        return f"Perfil de {self.usuario}"


class TramitacaoSolicitacao(models.Model):
    """Dados específicos de tramitação; solicitado só existe para permuta."""
    solicitacao = models.OneToOneField(Solicitacao, on_delete=models.CASCADE, related_name="tramitacao")
    solicitado = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.PROTECT, related_name="permutas_recebidas")
    status_aceite = models.CharField(max_length=20, default="nao_aplicavel", choices=[
        ("nao_aplicavel", "Não aplicável"), ("aguardando", "Aguardando aceite"),
        ("aceita", "Aceita"), ("recusada", "Recusada"),
    ])
    aceite_em = models.DateTimeField(null=True, blank=True)
    criado_em = models.DateTimeField(default=timezone.now)

    @property
    def exige_aceite(self):
        return self.solicitado_id is not None


class CodigoAssinatura(models.Model):
    """Código de dupla confirmação; nunca armazena o código em texto puro."""
    usuario = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    solicitacao = models.ForeignKey(Solicitacao, on_delete=models.CASCADE, related_name="codigos_assinatura")
    codigo_hash = models.CharField(max_length=128)
    expira_em = models.DateTimeField()
    criado_em = models.DateTimeField(default=timezone.now)
    tentativas = models.PositiveSmallIntegerField(default=0)
    utilizado = models.BooleanField(default=False)


class AssinaturaEletronica(models.Model):
    """Registro imutável da assinatura vinculada à versão do documento."""
    solicitacao = models.ForeignKey(Solicitacao, on_delete=models.PROTECT, related_name="assinaturas")
    usuario = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    papel = models.CharField(max_length=40)
    nome_completo = models.CharField(max_length=180)
    posto_graduacao = models.CharField(max_length=80, blank=True)
    cargo = models.CharField(max_length=100)
    documento_hash = models.CharField(max_length=64)
    registro_hash = models.CharField(max_length=64, unique=True)
    assinado_em = models.DateTimeField(default=timezone.now)
    ip_origem = models.GenericIPAddressField(null=True, blank=True)
    user_agent = models.CharField(max_length=255, blank=True)


class ConcessaoDispensa(models.Model):
    """Concessão individual de créditos de dispensa pelo Comandante."""
    comandante = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="dispensas_concedidas")
    motivo = models.TextField()
    prazo_inicio = models.DateField(null=True, blank=True)
    prazo_fim = models.DateField(null=True, blank=True)
    bloqueio_inicio = models.DateField(null=True, blank=True)
    bloqueio_fim = models.DateField(null=True, blank=True)
    periodos_bloqueados = models.JSONField(default=list, blank=True)
    bloquear_fins_semana = models.BooleanField(default=False)
    bloquear_feriados = models.BooleanField(default=False)
    criada_em = models.DateTimeField(default=timezone.now)

    def __str__(self):
        return f"Concessão {self.pk} - {self.motivo[:40]}"


class CreditoDispensa(models.Model):
    concessao = models.ForeignKey(ConcessaoDispensa, on_delete=models.PROTECT, related_name="creditos")
    policial = models.ForeignKey(Policial, on_delete=models.PROTECT, related_name="creditos_dispensa")
    quantidade_concedida = models.PositiveIntegerField()
    quantidade_utilizada = models.PositiveIntegerField(default=0)
    criado_em = models.DateTimeField(default=timezone.now)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["concessao", "policial"], name="uniq_concessao_policial")]

    @property
    def saldo(self):
        return max(0, self.quantidade_concedida - self.quantidade_utilizada)


class ImportacaoEscala(models.Model):
    titulo = models.CharField(max_length=180)
    arquivo = models.FileField(upload_to="escalas/originais/%Y/%m/")
    periodo_inicio = models.DateField()
    periodo_fim = models.DateField()
    importada_por = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    importada_em = models.DateTimeField(default=timezone.now)
    ativa = models.BooleanField(default=True)
    total_linhas = models.PositiveIntegerField(default=0)
    vinculados = models.PositiveIntegerField(default=0)
    nao_vinculados = models.PositiveIntegerField(default=0)
    pendencias_vinculo = models.JSONField(default=list, blank=True)

    class Meta:
        ordering = ["-importada_em"]

    def __str__(self):
        return self.titulo


class CodigoJornada(models.Model):
    codigo = models.CharField(max_length=8, unique=True)
    horario = models.CharField(max_length=160, blank=True)
    horas_diurnas = models.DecimalField(max_digits=5, decimal_places=2, default=0)
    horas_noturnas = models.DecimalField(max_digits=5, decimal_places=2, default=0)
    descricao = models.CharField(max_length=100, blank=True)

    def __str__(self):
        return f"{self.codigo} - {self.horario or self.descricao}"


class EscalaServico(models.Model):
    data = models.DateField(unique=True)
    importacao = models.ForeignKey(ImportacaoEscala, null=True, blank=True, on_delete=models.PROTECT, related_name="dias")
    titulo = models.CharField(max_length=120, default="Escala de teste")
    ambiente_teste = models.BooleanField(default=True)
    criada_por = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    criada_em = models.DateTimeField(default=timezone.now)

    class Meta:
        ordering = ["data"]

    def __str__(self):
        return f"{self.titulo} - {self.data:%d/%m/%Y}"


class EscalaPolicial(models.Model):
    STATUS = [("escalado", "Escalado"), ("dispensado", "Dispensado"), ("situacao", "Outra situação"), ("sem_escala", "Sem escala publicada")]
    escala = models.ForeignKey(EscalaServico, on_delete=models.CASCADE, related_name="integrantes")
    policial = models.ForeignKey(Policial, null=True, blank=True, on_delete=models.PROTECT, related_name="itens_escala")
    matricula_importada = models.CharField(max_length=30, blank=True)
    nome_importado = models.CharField(max_length=180, blank=True)
    status = models.CharField(max_length=20, choices=STATUS, default="escalado")
    observacao = models.CharField(max_length=255, blank=True)
    numero_ordem = models.CharField(max_length=40, blank=True)
    secao = models.CharField(max_length=180, blank=True)
    grupo = models.CharField(max_length=30, blank=True)
    funcao = models.CharField(max_length=120, blank=True)
    codigo_original = models.CharField(max_length=40, blank=True)
    horario_original = models.CharField(max_length=160, blank=True)
    horas_diurnas = models.DecimalField(max_digits=5, decimal_places=2, default=0)
    horas_noturnas = models.DecimalField(max_digits=5, decimal_places=2, default=0)
    horas_total = models.DecimalField(max_digits=5, decimal_places=2, default=0)
    linha_origem = models.PositiveIntegerField(default=0)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["escala", "policial", "numero_ordem", "funcao", "grupo"], name="uniq_escala_policial_funcao")]


class UtilizacaoDispensa(models.Model):
    STATUS = [("autorizada", "Autorizada"), ("cancelada", "Cancelada")]
    credito = models.ForeignKey(CreditoDispensa, on_delete=models.PROTECT, related_name="utilizacoes")
    policial = models.ForeignKey(Policial, on_delete=models.PROTECT, related_name="dispensas_utilizadas")
    escala = models.ForeignKey(EscalaServico, on_delete=models.PROTECT, related_name="dispensas")
    data_utilizacao = models.DateField()
    status = models.CharField(max_length=20, choices=STATUS, default="autorizada")
    solicitada_em = models.DateTimeField(default=timezone.now)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["policial", "data_utilizacao"], name="uniq_dispensa_policial_dia")]
        ordering = ["data_utilizacao", "solicitada_em"]


class UnidadeOrganizacional(models.Model):
    TIPOS = [
        ("comando", "Comando"),
        ("subcomando", "Subcomando"),
        ("secao", "Seção"),
        ("pelotao", "Pelotão"),
    ]
    nome = models.CharField(max_length=120, unique=True)
    sigla = models.SlugField(max_length=40, unique=True)
    tipo = models.CharField(max_length=20, choices=TIPOS)
    ativa = models.BooleanField(default=True)
    superior = models.ForeignKey("self", null=True, blank=True, on_delete=models.PROTECT, related_name="subunidades")
    responsavel = models.OneToOneField(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="unidade_chefiada")

    class Meta:
        ordering = ["nome"]
        verbose_name = "Unidade organizacional"
        verbose_name_plural = "Unidades organizacionais"

    def __str__(self):
        return self.nome


class HistoricoTramitacao(models.Model):
    etapa = models.CharField(max_length=30)
    iniciado_em = models.DateTimeField(default=timezone.now)
    encerrado_em = models.DateTimeField(null=True, blank=True)
    resultado = models.CharField(max_length=30, blank=True)
    abono = models.ForeignKey(Abono, null=True, blank=True, on_delete=models.SET_NULL, related_name="historico_etapas")
    responsavel = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL)
    solicitacao = models.ForeignKey(Solicitacao, null=True, blank=True, on_delete=models.SET_NULL, related_name="historico_etapas")
    unidade = models.ForeignKey(UnidadeOrganizacional, null=True, blank=True, on_delete=models.SET_NULL)

    class Meta:
        ordering = ["iniciado_em"]
        indexes = [
            models.Index(fields=["etapa", "iniciado_em"], name="gestia_etapa_ini_idx"),
            models.Index(fields=["unidade", "iniciado_em"], name="gestia_unid_ini_idx"),
        ]


class RegistroExclusao(models.Model):
    tipo_registro = models.CharField(max_length=60)
    identificador = models.CharField(max_length=120)
    resumo = models.JSONField(default=dict)
    motivo = models.TextField(blank=True)
    criado_em = models.DateTimeField(default=timezone.now)
    usuario = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL)

    class Meta:
        ordering = ["-criado_em"]


class SolicitacaoCargaFixa(models.Model):
    ETAPAS = [
        ("smp", "Aguardando disponibilidade da SMP"),
        ("corset", "Aguardando parecer da CORSET"),
        ("saa", "Aguardando parecer do SSO/RH"),
        ("comandante", "Aguardando decisão do Comandante"),
        ("concluida", "Concluída"),
        ("encerrada", "Encerrada por indisponibilidade"),
        ("indeferida", "Indeferida"),
    ]
    protocolo = models.CharField(max_length=40, unique=True, editable=False)
    solicitante = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="cargas_fixas_solicitadas")
    descricao = models.TextField(blank=True)
    itens = models.JSONField(default=list)
    etapa = models.CharField(max_length=20, choices=ETAPAS, default="smp")
    disponibilidade_smp = models.CharField(max_length=3, choices=[("sim","Sim"),("nao","Não")], blank=True)
    parecer_smp = models.TextField(blank=True)
    parecer_corset = models.JSONField(default=dict, blank=True)
    assinatura_corset = models.DateTimeField(null=True, blank=True)
    parecer_saa = models.JSONField(default=dict, blank=True)
    assinatura_saa = models.DateTimeField(null=True, blank=True)
    decisao_comandante = models.TextField(blank=True)
    criada_em = models.DateTimeField(default=timezone.now)

    class Meta:
        ordering = ["-criada_em"]
        verbose_name = "Solicitação de carga fixa de material bélico"
        verbose_name_plural = "Solicitações de carga fixa de material bélico"

    def __str__(self):
        return f"Carga fixa {self.protocolo}"
