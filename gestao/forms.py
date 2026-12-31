from django import forms
from .models import Solicitacao, Abono, TipoSolicitacao

class SolicitacaoForm(forms.ModelForm):
    tipo = forms.ChoiceField(
        choices=[],
        widget=forms.Select(attrs={"class": "field", "id": "id_tipo"})
    )

    class Meta:
        model = Solicitacao
        fields = ["tipo", "descricao", "data_servico_solicitante", "data_servico_solicitado"]
        widgets = {
            "descricao": forms.Textarea(attrs={
                "class": "field", "rows": 6,
                "placeholder": "Descreva os detalhes da solicitação..."
            }),
            "data_servico_solicitante": forms.DateInput(attrs={"class": "field", "type": "date"}),
            "data_servico_solicitado": forms.DateInput(attrs={"class": "field", "type": "date"}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # Garante que as modalidades iniciais apareçam mesmo em uma instalação nova.
        iniciais = [
            "Abono de serviço",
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
        self.fields["descricao"].required = False
        self.fields["tipo"].choices = [("", "Selecione o tipo")] + [
            (
                tipo.nome,
                "Permuta de serviço extra" if tipo.nome == "Permuta de serviço" else ("Dispensa por apreensão de arma" if tipo.nome == "Dispensa por apreensão" else tipo.nome),
            )
            for tipo in tipos
        ]
        self.fields["tipo"].widget.attrs.update({"class": "field", "id": "id_tipo"})

    def clean(self):
        data = super().clean()
        if data.get("tipo") != "Abono de serviço" and not (data.get("descricao") or "").strip():
            self.add_error("descricao", "Informe os detalhes da solicitação.")
        if data.get("tipo") and not TipoSolicitacao.objects.filter(nome=data["tipo"], ativo=True).exists():
            self.add_error("tipo", "Este tipo de solicitação não está disponível.")
        tipo_normalizado = (data.get("tipo") or "").strip().casefold()
        if (tipo_normalizado == "folga" or tipo_normalizado.startswith("dispensa por apreensão")) and not data.get("data_servico_solicitante"):
            self.add_error("data_servico_solicitante", "Informe a data pretendida para usufruir o benefício.")
        if "permuta" in tipo_normalizado:
            data_solicitante = data.get("data_servico_solicitante")
            data_solicitado = data.get("data_servico_solicitado")
            if not data_solicitante:
                self.add_error("data_servico_solicitante", "Informe a data do serviço que você deseja permutar.")
            if not data_solicitado:
                self.add_error("data_servico_solicitado", "Informe a data do serviço que o outro policial realizará em troca.")
            if data_solicitante and data_solicitado and data_solicitante == data_solicitado:
                self.add_error("data_servico_solicitado", "As datas dos serviços precisam ser diferentes.")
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
