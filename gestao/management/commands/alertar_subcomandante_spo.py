from datetime import timedelta

from django.core.management.base import BaseCommand
from django.core.mail import send_mail
from django.utils import timezone
from django.contrib.auth import get_user_model
from django.db.models import Q

from gestao.models import Abono, Solicitacao, RegistroAuditoria


class Command(BaseCommand):
    help = "Envia alerta ao Subcomandante quando a SPO ultrapassa 48 horas sem decidir."

    def handle(self, *args, **options):
        User = get_user_model()
        destinatarios = list(
            User.objects.filter(is_active=True, groups__name="Subcomandante")
            .exclude(email="")
            .values_list("email", flat=True).distinct()
        )
        if not destinatarios:
            self.stdout.write(self.style.WARNING("Nenhum Subcomandante ativo com e-mail cadastrado."))
            return

        agora = timezone.now()
        limite = agora - timedelta(hours=48)
        enviados = 0

        solicitacoes = Solicitacao.objects.filter(
            Q(
                tipo__icontains="permuta",
                tramitacao__status_aceite="aceita",
                tramitacao__aceite_em__lte=limite,
            ) | Q(
                tipo__istartswith="Dispensa por apreensão",
                data_criacao__lte=limite,
            ),
            etapa="spo", alerta_subcomandante_enviado_em__isnull=True,
        ).select_related("solicitante").distinct()

        for obj in solicitacoes.iterator():
            assunto = f"Substituição da SPO disponível – {obj.protocolo}"
            corpo = (
                "O prazo de 48 horas para manifestação da SPO expirou sem decisão.\n\n"
                f"Protocolo: {obj.protocolo}\nTipo: {obj.tipo}\n"
                "O Subcomandante já pode acessar o processo e atuar em substituição à SPO. "
                "A decisão encerra o fluxo, sem encaminhamento ao Comandante."
            )
            try:
                if send_mail(assunto, corpo, None, destinatarios, fail_silently=False) == len(destinatarios):
                    Solicitacao.objects.filter(pk=obj.pk, alerta_subcomandante_enviado_em__isnull=True).update(alerta_subcomandante_enviado_em=agora)
                    RegistroAuditoria.objects.create(
                        acao="Alerta 48h enviado ao Subcomandante",
                        objeto=str(obj.protocolo),
                        detalhes="Envio confirmado para: " + ", ".join(destinatarios),
                    )
                    enviados += 1
            except Exception as exc:
                self.stderr.write(f"Falha no alerta da solicitação {obj.protocolo}: {exc}")

        abonos = Abono.objects.filter(
            etapa="spo", aceito_em__lte=limite,
            alerta_subcomandante_enviado_em__isnull=True,
        )
        for obj in abonos.iterator():
            assunto = f"Substituição da SPO disponível – Abono {obj.protocolo}"
            corpo = (
                "O prazo de 48 horas para manifestação da SPO expirou sem decisão.\n\n"
                f"Protocolo: {obj.protocolo}\n"
                "O Subcomandante já pode acessar o processo e atuar em substituição à SPO. "
                "A decisão encerra o fluxo, sem encaminhamento ao Comandante."
            )
            try:
                if send_mail(assunto, corpo, None, destinatarios, fail_silently=False) == len(destinatarios):
                    Abono.objects.filter(pk=obj.pk, alerta_subcomandante_enviado_em__isnull=True).update(alerta_subcomandante_enviado_em=agora)
                    RegistroAuditoria.objects.create(
                        acao="Alerta 48h enviado ao Subcomandante",
                        objeto=f"Abono {obj.protocolo}",
                        detalhes="Envio confirmado para: " + ", ".join(destinatarios),
                    )
                    enviados += 1
            except Exception as exc:
                self.stderr.write(f"Falha no alerta do abono {obj.protocolo}: {exc}")

        self.stdout.write(self.style.SUCCESS(f"Alertas enviados e registrados: {enviados}"))
