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
    ConcessaoDispensa,
)

ALVOS = {
    "22222222": 89,
    "11111111": 88,
    "87654321": 87,
    "12345678": 86,
    "92112935": 2,
}


class Command(BaseCommand):
    help = "Remove exclusivamente os cinco cadastros e contas de acesso de teste autorizados."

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

        # Também localiza contas que possam ter ficado sem perfil Policial em uma
        # execução anterior, usando exclusivamente os usernames das matrículas autorizadas.
        usuarios_alvo = {
            matricula: User.objects.filter(username=matricula).first()
            for matricula in ALVOS
        }

        if not encontrados and not any(usuarios_alvo.values()):
            self.stdout.write(self.style.SUCCESS("Nenhum cadastro ou usuário alvo restante."))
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

        # Créditos de teste podem permanecer mesmo após a remoção do perfil.
        # Só removemos créditos sem utilização; concessões-mãe são preservadas.
        ids_policiais_alvo = list(ALVOS.values())
        creditos_alvo = CreditoDispensa.objects.filter(policial_id__in=ids_policiais_alvo)
        for credito in creditos_alvo:
            if credito.quantidade_utilizada or credito.utilizacoes.exists():
                raise CommandError(
                    f"Limpeza interrompida: o crédito {credito.pk} possui utilização "
                    "registrada. Nenhum crédito será removido."
                )

        resumo = []
        try:
            with transaction.atomic():
                creditos_removidos_sem_perfil = CreditoDispensa.objects.filter(
                    policial_id__in=ids_policiais_alvo
                ).count()
                CreditoDispensa.objects.filter(
                    policial_id__in=ids_policiais_alvo
                ).delete()
                for policial in encontrados:
                    user = policial.user or usuarios_alvo.get(policial.matricula)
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

                    # Exclui a conta de teste para que também desapareça da administração.
                    # Se houver qualquer FK protegida (solicitações, decisões etc.), a
                    # transação inteira será revertida e o comando informará o vínculo.
                    if user:
                        user_id = user.pk
                        # Concessões de teste referenciam o comandante com PROTECT.
                        # Preserva a identidade histórica e desativa o login.
                        if ConcessaoDispensa.objects.filter(comandante=user).exists():
                            user.is_active = False
                            user.save(update_fields=["is_active"])
                        else:
                            user.delete()

                    resumo.append((matricula, user_id if user else None, qtd_creditos))

                # Remove contas alvo que já estavam sem perfil Policial.
                matriculas_com_perfil = {p.matricula for p in encontrados}
                for matricula, user in usuarios_alvo.items():
                    if user and matricula not in matriculas_com_perfil:
                        user_id = user.pk
                        RegistroExclusao.objects.create(
                            tipo_registro="Usuário de teste",
                            identificador=f"username {matricula}",
                            resumo={"username": matricula, "usuario_id": user_id},
                            motivo="Exclusão de conta de teste solicitada pelo responsável do SOLIS.",
                        )
                        RegistroAuditoria.objects.create(
                            usuario=None,
                            acao="Exclusão de conta de usuário de teste",
                            objeto=f"Usuário {user_id}",
                            detalhes=f"Conta de teste username={matricula} removida.",
                        )
                        if ConcessaoDispensa.objects.filter(comandante=user).exists():
                            user.is_active = False
                            user.save(update_fields=["is_active"])
                        else:
                            user.delete()
                        resumo.append((matricula, user_id, 0))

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
                    f"conta de acesso removida; {qtd_creditos} crédito(s) de teste removido(s)."
                )
            )
        if creditos_removidos_sem_perfil:
            RegistroAuditoria.objects.create(
                usuario=None,
                acao="Remoção de créditos de dispensa de teste",
                objeto="Cadastros de teste autorizados",
                detalhes=(
                    f"{creditos_removidos_sem_perfil} crédito(s) sem utilização removido(s); "
                    "registros de concessão preservados."
                ),
            )
        self.stdout.write(
            self.style.SUCCESS(
                f"Limpeza concluída com auditoria preservada. "
                f"Créditos de teste removidos: {creditos_removidos_sem_perfil}."
            )
        )
