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
# 1. Extraia o ZIP e entre na pasta
cd prototipo_95cipm

# 2. Crie e ative o ambiente virtual
py -m venv venv
.\venv\Scripts\Activate.ps1

# 3. Instale as dependências
python -m pip install --upgrade pip
pip install -r requirements.txt

# 4. Crie as tabelas
python manage.py makemigrations gestao
python manage.py migrate

# 5. Crie o usuário administrador
python manage.py createsuperuser

# 6. Inicie o servidor
python manage.py runserver
```

Acesse http://127.0.0.1:8000/

Entre com o usuário e senha criados no passo 5.

## Testar o e-mail de aceite
No protótipo, o backend de e-mail é o `console.EmailBackend`: o conteúdo do e-mail e o link aparecem no terminal onde `runserver` está executando. Isso permite testar o fluxo sem credenciais SMTP. Para envio real, configurar SMTP em `config/settings.py` e usar HTTPS.

## Limitações deliberadas desta versão
- A assinatura Gov.br ainda não está integrada. O PDF identifica que a assinatura eletrônica está pendente de integração.
- O aceite do abono usa link individual e confere o e-mail informado, mas isso NÃO é autenticação forte de identidade. Antes de produção, adicionar autenticação real (por exemplo, código OTP enviado ao e-mail cadastrado ou provedor institucional), expiração, uso único e trilha de auditoria protegida.
- A tramitação está representada no modelo e na interface, mas os pareceres e permissões de cada autoridade ainda precisam ser implementados.
- O PDF é uma primeira versão funcional e não reproduz milimetricamente o formulário original nem inclui os campos de assinatura/pareceres oficiais.
- Não utilizar dados pessoais reais nem documentos reais em ambiente de demonstração.

## Próximas implementações
1. Cadastro de policiais com matrícula, posto/graduação, unidade e e-mail institucional.
2. Modelos de texto configuráveis por modalidade.
3. Fluxo real de pareceres SPO, Subcomandante e Comandante.
4. Assinatura eletrônica qualificada ou integração oficial Gov.br, conforme viabilidade e autorização.
5. PDF fiel aos modelos institucionais fornecidos.
6. SMTP institucional, HTTPS, controles de acesso, logs e política de retenção.


## Administração adicionada
- Menu Administração disponível somente para usuários `is_staff`.
- Cadastro e desativação de novos tipos/modalidades de solicitação que podem surgir na rotina da unidade.
- Gestão de usuários: "Excluir acesso" desativa a conta (`is_active=False`) para preservar solicitações e histórico. O administrador conectado não pode desativar a própria conta.
- Exclusão de solicitações com confirmação.
- Cadastro de usuários pelo Django Admin (`/admin/auth/user/add/`).

Depois de atualizar:
```powershell
python manage.py makemigrations gestao
python manage.py migrate
```

Atenção: a exclusão de solicitações é definitiva nesta versão. Para uso institucional, é recomendável evoluir para cancelamento/arquivamento com justificativa e trilha de auditoria.


## Correção de escopo: modalidades de solicitação
Não existe cadastro de edital neste sistema. A área administrativa permite cadastrar novas modalidades de solicitação que possam surgir na rotina da 95ª CIPM. Elas passam a aparecer na lista do formulário para os policiais. Ao excluir uma modalidade, ela é desativada, não apagada, para preservar os protocolos já emitidos.

Após atualizar os arquivos:
```powershell
python manage.py makemigrations gestao
python manage.py migrate
```

As seis modalidades iniciais são criadas automaticamente. A administração pode cadastrar outras modalidades conforme surgirem novas necessidades.


## Acesso por matrícula e recuperação de senha
- A tela de entrada autentica exclusivamente pela matrícula vinculada ao cadastro `Policial`; não aceita nome de usuário como alternativa.
- A conta precisa estar ativa e ter um registro `Policial` com matrícula única.
- O e-mail de recuperação é o e-mail cadastrado na conta Django do policial.
- O link de redefinição usa o mecanismo nativo do Django, com token temporário e uso controlado.
- A tela "Esqueci minha senha" não revela se determinado e-mail existe no sistema.

### Cadastro de policial para permitir o acesso
1. No Django Admin, crie o usuário em `/admin/auth/user/add/`.
2. Preencha nome, sobrenome e e-mail válido no usuário.
3. Cadastre o registro correspondente em `Policial`, vinculando o usuário e informando a matrícula.
4. O policial entra na tela inicial com a matrícula e a senha definida no cadastro.

### Envio real de e-mail
No computador de desenvolvimento, o backend padrão imprime o e-mail no terminal do `runserver`. Para enviar mensagens reais, configure as variáveis de SMTP do arquivo `.env.example` no ambiente do servidor. Não coloque credenciais SMTP diretamente no código nem compartilhe senhas em repositório.

**Atenção:** sem SMTP configurado, a recuperação não chega à caixa de e-mail; o conteúdo de teste aparece apenas no terminal. Antes de uso institucional, valide o servidor SMTP e o endereço remetente com a equipe de infraestrutura.


## Publicação no Render (ambiente de demonstração)

O projeto foi preparado para executar como Django Web Service no Render, com PostgreSQL e WhiteNoise.

### Configuração do Web Service
- Repositório: `https://github.com/Lvieira82/Solis`
- Branch: `main`
- Root Directory: deixar em branco se `manage.py` estiver na raiz do repositório
- Runtime: `Python`
- Build Command: `./build.sh`
- Start Command: `gunicorn config.wsgi:application --bind 0.0.0.0:$PORT`

### Banco de dados
Crie um PostgreSQL no Render e conecte-o ao Web Service usando a variável `DATABASE_URL` com a **Internal Database URL**. Prefira a mesma região para o serviço e o banco.

### Variáveis de ambiente do Web Service
- `RENDER` = `true`
- `DEBUG` = `False`
- `SECRET_KEY` = gerar um valor longo e aleatório no Render
- `DATABASE_URL` = Internal Database URL do PostgreSQL
- `ALLOWED_HOSTS` = hostname do serviço, se necessário; o hostname `onrender.com` também é adicionado automaticamente pelo Render
- `CSRF_TRUSTED_ORIGINS` = URL HTTPS completa do serviço, por exemplo `https://nome-do-servico.onrender.com`
- `EMAIL_HOST`, `EMAIL_PORT`, `EMAIL_USE_TLS`, `EMAIL_HOST_USER`, `EMAIL_HOST_PASSWORD`, `DEFAULT_FROM_EMAIL` = configurar apenas quando houver provedor de e-mail habilitado

### Importante sobre o banco gratuito
O PostgreSQL gratuito do Render expira após 30 dias e, depois do prazo de tolerância, os dados são excluídos. Use-o somente para demonstração descartável. Para armazenar solicitações reais, escolha um banco pago com política de backup adequada.

### Importante sobre e-mail
Serviços Web gratuitos do Render não permitem saída SMTP nas portas 25, 465 e 587. Para recuperação de senha e notificações em produção, use um provedor de e-mail com API HTTPS ou um plano/serviço cuja política permita o método de envio escolhido.

### Primeiro acesso administrativo
Depois que o deploy estiver concluído, crie um superusuário pelo Shell do serviço (ou por um comando administrativo seguro):
`python manage.py createsuperuser`

Cadastre cada conta com um registro `Policial` vinculado e matrícula única antes de liberar o acesso por matrícula.

### Aviso de uso
Esta publicação serve para validação técnica/demonstração. O README já registra funcionalidades ainda não finalizadas, como assinatura Gov.br, tramitação e permissões completas. Não utilize dados pessoais, documentos funcionais ou solicitações reais até concluir os controles de acesso, auditoria, política de retenção, e-mail e validação institucional.


## Alertas de substituição da SPO após 48 horas

Foi incluído o comando administrativo `python manage.py alertar_subcomandante_spo`. Ele verifica permutas aceitas há pelo menos 48 horas e solicitações de dispensa por apreensão de arma sem decisão da SPO há pelo menos 48 horas. Também verifica abonos aceitos há pelo menos 48 horas. O acesso do Subcomandante só é liberado depois que o envio do alerta é confirmado e sua data/hora é gravada no próprio processo.

### Agendamento obrigatório no Render

No painel do Render, crie um **Cron Job** usando o mesmo repositório, branch `main`, região e variável `DATABASE_URL` do Web Service:

- Build Command: `pip install -r requirements.txt`
- Command: `python manage.py alertar_subcomandante_spo`
- Schedule (UTC): `0 * * * *` (a cada hora, no minuto zero).

Configure também as variáveis de ambiente de e-mail necessárias para que o Cron Job consiga entregar as mensagens. Sem esse Cron Job ativo, o alerta não será enviado automaticamente e o Subcomandante continuará sem acesso de substituição, mesmo após as 48 horas.

### Confirmação de identidade dos policiais indicados

O aceite de abono exige login na conta SOLIS vinculada à matrícula indicada, senha da conta e código temporário enviado ao e-mail cadastrado, com validade de 10 minutos e limite de cinco tentativas. A resposta à permuta exige senha e código de confirmação por e-mail. O cadastro de abono possui uma única entrada: `/solicitacoes/nova/`; o endereço antigo `/abonos/novo/` redireciona para ela.
