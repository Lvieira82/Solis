from django import forms
from .models import Solicitacao, Abono, TipoSolicitacao

class SolicitacaoForm(forms.ModelForm):
    tipo = forms.ChoiceField(
        choices=[],
        widget=forms.Select(attrs={"class": "field", "id": "id_tipo"})
    )

    class Meta:
        model = Solicitacao
        fields = ["tipo", "descricao"]
        widgets = {
            "descricao": forms.Textarea(attrs={
                "class": "field", "rows": 6,
                "placeholder": "Descreva os detalhes da solicitação..."
            }),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # Garante que as modalidades iniciais apareçam mesmo em uma instalação nova.
        iniciais = [
            "Autorização para viajar",
            "Autorização para tirar serviço em outra unidade",
            "Dispensa por apreensão",
            "Folga",
            "Licença-prêmio",
            "Outras",
            "Permuta de serviço",
        ]
        for nome in iniciais:
            TipoSolicitacao.objects.get_or_create(nome=nome)
        tipos = TipoSolicitacao.objects.filter(ativo=True).order_by("nome")
        self.fields["tipo"].choices = [("", "Selecione o tipo")] + [
            (tipo.nome, tipo.nome) for tipo in tipos
        ]
        self.fields["tipo"].widget.attrs.update({"class": "field", "id": "id_tipo"})

    def clean(self):
        data = super().clean()
        if not (data.get("descricao") or "").strip():
            self.add_error("descricao", "Informe os detalhes da solicitação.")
        if data.get("tipo") and not TipoSolicitacao.objects.filter(nome=data["tipo"], ativo=True).exists():
            self.add_error("tipo", "Este tipo de solicitação não está disponível.")
        return data

class AbonoForm(forms.ModelForm):
    class Meta:
        model = Abono
        fields = ["tipo", "nome_solicitado", "matricula_solicitado", "email_solicitado", "dados_servico"]
        widgets = {
            "tipo": forms.Select(attrs={"class": "field"}),
            "nome_solicitado": forms.TextInput(attrs={"class": "field"}),
            "matricula_solicitado": forms.TextInput(attrs={"class": "field"}),
            "email_solicitado": forms.EmailInput(attrs={"class": "field"}),
            "dados_servico": forms.Textarea(attrs={"class": "field", "rows": 7, "placeholder": "GH, OPM, local, posto de serviço, guarnição, datas e horários..."}),
        }
