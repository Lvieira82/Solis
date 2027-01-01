from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.db.models.deletion import ProtectedError
from django.utils import timezone

from gestao.models import (
    Policial,
    CreditoDispensa,
    EscalaPolicial,
    RegistroAuditoria,
    RegistroExclusao,
)

ALVOS = {
    "22222222": 89,
    "11111111": 88,
    "87654321": 87,
    "12345678": 86,
    "92112935": 2,
}


class Command(BaseCommand):
    help = "Remove exclusivamente os cinco cadastros de policiais de teste autorizados."

    def handle(self, *args, **options):
        User = get_user_model()
        encontrados = []
        for matricula, esperado_id in ALVOS.items():
            policial = Policial.objects.filter(matricula=matricula).first()
            if not policial:
                self.stdout.write(self.style.WARNING(f"{matricula}: já não existe; ignorado."))
                continue
            if policial.pk != esperado_id:
                raise CommandError(
                    f"Conferência interrompida: matrícula {matricula} está no ID "
                    f"{policial.pk}, mas o ID esperado era {esperado_id}."
                )
            encontrados.append(policial)

        if not encontrados:
            self.stdout.write(self.style.SUCCESS("Nenhum cadastro alvo restante."))
            return

        # Pré-validação: nunca apagar créditos que já tenham sido utilizados.
        for policial in encontrados:
            creditos = CreditoDispensa.objects.filter(policial=policial)
            for credito in creditos:
                if credito.utilizacoes.exists():
                    raise CommandError(
                        f"Limpeza interrompida: {policial.matricula} possui o crédito "
                        f"{credito.pk} com utilização vinculada. É necessária análise manual."
                    )

        resumo = []
        try:
            with transaction.atomic():
                for policial in encontrados:
                    user = policial.user
                    creditos = CreditoDispensa.objects.filter(policial=policial)
                    qtd_creditos = creditos.count()

                    # Preserva as linhas importadas da escala e seus dados de exibição.
                    EscalaPolicial.objects.filter(policial=policial).update(policial=None)

                    # Os créditos sem utilização pertencem ao cadastro de teste removido.
                    creditos.delete()

                    RegistroExclusao.objects.create(
                        tipo_registro="Policial de teste",
                        identificador=f"ID {policial.pk} | matrícula {policial.matricula}",
                        resumo={
                            "policial_id": policial.pk,
                            "matricula": policial.matricula,
                            "posto_graduacao": policial.posto_graduacao,
                            "unidade": policial.unidade,
                            "usuario_id": user.pk if user else None,
                            "creditos_dispensa_removidos": qtd_creditos,
                            "escalas_preservadas": True,
                        },
                        motivo="Limpeza de cadastro de teste solicitada pelo responsável do SOLIS.",
                    )

                    RegistroAuditoria.objects.create(
                        usuario=None,
                        acao="Limpeza de cadastro de policial de teste",
                        objeto=f"Policial {policial.pk}",
                        detalhes=(
                            f"Cadastro de teste removido. Matrícula={policial.matricula}; "
                            f"créditos sem utilização removidos={qtd_creditos}; "
                            "linhas históricas de escala preservadas."
                        ),
                    )

                    matricula = policial.matricula
                    policial.delete()

                    # Bloqueia o login sem apagar histórico/auditoria que possa referenciar o usuário.
                    if user:
                        user.is_active = False
                        user.save(update_fields=["is_active"])

                    resumo.append((matricula, user.pk if user else None, qtd_creditos))

        except ProtectedError as exc:
            raise CommandError(
                "Limpeza cancelada integralmente: há registros protegidos vinculados "
                "a um dos cadastros. Nenhuma exclusão foi confirmada. "
                f"Detalhe técnico: {exc}"
            )

        for matricula, user_id, qtd_creditos in resumo:
            self.stdout.write(
                self.style.SUCCESS(
                    f"Matrícula {matricula}: perfil removido; usuário {user_id or 'não vinculado'} "
                    f"desativado; {qtd_creditos} crédito(s) de teste removido(s)."
                )
            )
        self.stdout.write(self.style.SUCCESS("Limpeza concluída com auditoria preservada."))
