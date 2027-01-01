# Protótipo – Sistema de Gestão Administrativa da 95ª CIPM

Protótipo inicial em Django para validar os fluxos de:
- Solicitações: viagem, serviço em outra unidade, dispensa por apreensão, folga, licença-prêmio e outras (campo aberto).
- Abonos: ordinário e extraordinário, com convite de aceite por e-mail.
- Painel de acompanhamento e geração inicial de PDF.

## Requisitos
- Windows 10/11
- Python 3.11 ou superior
- VS Code (opcional)

## Como iniciar no Windows (PowerShell)

```powershell
cd prototipo_95cipm
py -m venv venv
.\venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -r requirements.txt
python manage.py migrate
python manage.py createsuperuser
python manage.py runserver
```

Acesse http://127.0.0.1:8000/.

## Publicação no Render

O projeto é executado como Django Web Service, com PostgreSQL e WhiteNoise.

- Repositório: https://github.com/Lvieira82/Solis
- Branch: main
- Build Command: ./build.sh
- Start Command: gunicorn config.wsgi:application --bind 0.0.0.0:$PORT

Configure no ambiente do serviço as variáveis `DATABASE_URL`, `SECRET_KEY`, `RENDER=true`, `DEBUG=False`, `ALLOWED_HOSTS`, `CSRF_TRUSTED_ORIGINS` e as credenciais de e-mail institucional: `EMAIL_HOST`, `EMAIL_PORT`, `EMAIL_USE_TLS`, `EMAIL_HOST_USER`, `EMAIL_HOST_PASSWORD`, `DEFAULT_FROM_EMAIL`.

## Alertas automáticos de substituição da SPO após 48 horas

Os alertas são verificados pela própria aplicação, por meio do middleware do Django, sem Cron Job ou serviço agendado separado. Durante as requisições ao Web Service, a aplicação verifica periodicamente (com intervalo mínimo de cinco minutos por instância de cache) se existem:
- permutas aceitas há pelo menos 48 horas sem decisão da SPO;
- dispensas por apreensão há pelo menos 48 horas sem decisão da SPO;
- abonos aceitos há pelo menos 48 horas sem decisão da SPO.

Quando identifica um caso elegível, envia e-mail aos usuários ativos do grupo Subcomandante com endereço cadastrado. A data/hora do alerta só é gravada quando o backend de e-mail confirma o envio; o acesso substitutivo continua bloqueado antes dessa confirmação. A rotina pode ser executada manualmente para conferência com:

```bash
python manage.py alertar_subcomandante_spo
```

**Limitação operacional:** como a verificação é acionada por requisições, o alerta não é disparado exatamente no instante em que completam 48 horas se o sistema estiver sem acessos. Ele será processado na próxima requisição após o intervalo de verificação. A entrega também depende de o SMTP/provedor de e-mail estar configurado e disponível. Não é necessário contratar Cron Job.

## Autenticação dos destinatários

O aceite de abono exige login na conta SOLIS vinculada à matrícula indicada, senha da conta e código temporário enviado ao e-mail cadastrado, com validade de 10 minutos e limite de cinco tentativas. A resposta à permuta exige autenticação da conta e confirmação por código. O cadastro de abono possui uma única entrada: `/solicitacoes/nova/`; o endereço antigo `/abonos/novo/` redireciona para ela.
