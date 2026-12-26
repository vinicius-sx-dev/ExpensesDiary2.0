# Homologação e deploy

## VPS, passo a passo

Testado em ambiente isolado com Nginx 1.24 e MySQL 8. Falta repetir no seu servidor.

1. Ubuntu 24.04 com 2 GB de memória ou mais. Crie o usuário `caderneta`, sem senha e sem sudo. Entre por chave SSH e desligue o login por senha.
2. Firewall: `sudo ufw allow OpenSSH && sudo ufw allow 80,443/tcp && sudo ufw enable`. As portas 8000 e 3306 ficam fechadas.
3. Instale: `sudo apt install python3.12-venv mysql-server mysql-client nginx certbot tesseract-ocr tesseract-ocr-eng`.
4. Coloque o projeto em `/opt/caderneta`, crie o `.venv` e rode `pip install -r requirements.lock`.
5. Preencha `/opt/caderneta/.env` e proteja: `chmod 600 .env`.
6. Rode `alembic upgrade head`.
7. Copie `deploy/caderneta-*.service` para `/etc/systemd/system` e ligue: `sudo systemctl enable --now caderneta-api caderneta-scheduler caderneta-documents`.
8. Crie `/var/backups/caderneta`, do usuário `caderneta`, e siga [BACKUP.md](BACKUP.md).
9. Emita o certificado com o Certbot, copie `deploy/nginx.conf`, troque o domínio e confira com `sudo nginx -t`.

### Proteção contra excesso de acessos (DDoS)

São três camadas: Cloudflare, Nginx e a própria API. **Só a Cloudflare segura um ataque grande**, porque ele encheria a rede da VPS antes de chegar ao Nginx.

1. Coloque o domínio na Cloudflare e ligue o proxy (nuvem laranja). O plano gratuito serve.
2. Em SSL/TLS, use "Full (strict)".
3. No firewall da VPS, aceite 80 e 443 **só dos endereços da Cloudflare**. Sem isso, basta descobrir o IP para contornar tudo.
4. Ative no `nginx.conf` as linhas de `real_ip`. Sem elas, todos os usuários parecem um só e são bloqueados juntos.

### Quando crescer

A API não guarda estado no disco, então dá para ter várias. Mude, nesta ordem: banco gerenciado, `RATE_BACKEND=redis`, mais de uma API atrás de um balanceador. O agendador continua sendo um só.

Leia primeiro [os achados e pendências](DEPLOY_AUDIT.md). Publicar o código no GitHub não publica a aplicação nem configura sua infraestrutura.

## Configuração

Use Python 3.12, MySQL 8.4/InnoDB e `pip install -r requirements.lock`. Injete segredos pelo ambiente/gerenciador de segredos. Não use credenciais do ambiente local e não exponha valores em comandos versionados.

- `ENVIRONMENT=production`: obrigatório no serviço real; outros valores aceitos são `development` e `test`.
- `DATABASE_URL`: usuário exclusivo do banco; dê permissões DDL apenas ao processo de migração, e DML à aplicação. Conexão remota precisa ser protegida na infraestrutura.
- `JWT_SECRET`: gere com `python -c "import secrets; print(secrets.token_urlsafe(48))"` e armazene como segredo. Não reutilize exemplos.
- `ALLOWED_HOSTS`: JSON com hostname da API, sem protocolo, porta, wildcard ou localhost. Exemplo não secreto: `["api.seudominio.com"]`.
- `CORS_ORIGINS`: JSON com origens HTTPS exatas, sem caminho. `[]` é válido se somente clientes nativos acessarem a API.
- `SMTP_HOST`, `SMTP_PORT`, `SMTP_USER`, `SMTP_PASSWORD`, `SMTP_FROM`: obrigatórios para produção, STARTTLS validado.
- `GEMINI_API_KEY`: opcional e somente no backend. Em produção, crie a chave em um projeto **com faturamento**: os [termos do Google](https://ai.google.dev/gemini-api/terms) permitem usar e revisar o que passa pela cota gratuita e pedem para não enviar dados pessoais por ela.
- `GROQ_API_KEY`: reserva opcional. Vazia, só o Gemini é usado.
- `AI_GLOBAL_HOURLY_LIMIT`: teto global de chamadas por hora, padrão 100, além do limite individual. A janela é fixa; configurar limites de orçamento também no provedor.
- `REGISTRATION_ENABLED`: produção assume `false`. A ativação exige confirmação do OTP por e-mail na mesma instalação que solicitou o cadastro. Consulte os gates em [MVP V3](MVP_V3_RELEASE_CHECKLIST.md) antes de abrir o cadastro público.

Se utilizar o arquivo `.env.example`, substitua `ENVIRONMENT=development` por `production` e altere hosts/origens. Não leve a configuração local intacta ao servidor.

## Sequência operacional

1. Fazer backup e testar restauração. Em banco legado, seguir `MIGRATION.md`; nunca assumir que um esquema anterior é compatível só porque existe `users`.
2. Executar `alembic upgrade head` com credencial de migração em homologação antes da produção.
3. Colocar proxy HTTPS na frente do Uvicorn e bloquear acesso externo direto à porta da aplicação. Exemplo para proxy na própria máquina:

   ```sh
   uvicorn main:app --host 127.0.0.1 --port 8000 --proxy-headers --forwarded-allow-ips=127.0.0.1 --limit-concurrency=100 --timeout-keep-alive=5
   ```

   Ajustar os limites após medir carga. Em contêineres, usar somente IPs/redes efetivamente confiáveis e regras de rede; nunca liberar proxy headers de qualquer origem. O proxy deve repassar Host autorizado e IP real, limitar cabeçalhos/corpo/conexões e tempos de leitura. O serviço deve reiniciar sob supervisão e executar sem root.
4. Confirmar `/health`, rejeição de Host inválido, ausência de `/docs` e `/openapi.json`, e login/OTP real. Não registrar query strings, Authorization, corpos ou respostas financeiras nos logs do proxy.
5. Manter `python -m app.scheduler` rodando. Ele substitui o cron: Open Finance, dicas, avisos, notícias, alerta de ataque, cópia do banco, limpeza e retrato semanal. Rode **um só** por instalação; uma trava no banco impede repetição.
6. Gerar app com `EXPO_PUBLIC_API_URL=https://...`, instalar em aparelho e testar; essas variáveis são públicas e não podem conter segredos. Exportação web exige hospedagem HTTPS e política de segurança do frontend revisada.
7. Habilitar alertas de erros 5xx/429, latência, pool SQL, tentativas de login, despesas do provedor e falhas de backup, sem dados privados.

## Testes de banco

`python -m pytest -q` usa SQLite temporário por padrão e ignora `DATABASE_URL` para selecionar o banco de testes. Para MySQL defina **TEST_DATABASE_URL** apontando para banco novo descartável com nome terminado em `_test`. A suíte apaga/recria tabelas. Nunca usar banco real, mesmo com esse sufixo. O workflow do repositório cria seu próprio MySQL descartável.

## Limitações para o usuário

Perder a resposta de rotação do refresh pode exigir novo login. Sair somente do aparelho não revoga o token remoto. Sem recuperação de senha, conta esquecida exige um procedimento seguro ainda não implementado. Comentários de IA não são armazenados no retrato; exporte o relatório exibido para guardá-los. O diário não concilia saldo bancário e permite registrar despesas reais mesmo com saldo negativo.
