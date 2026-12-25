# Cópia de segurança do banco

Todo dia, às 3h10, o agendador cria uma cópia do banco, comprime, criptografa, confere e envia para a nuvem.

## Ligar

1. Instale o cliente do MySQL no servidor: `sudo apt install mysql-client`.
2. Gere a chave: `python -m app.backup key`.
3. Preencha no `.env` do servidor:

   ```
   BACKUP_DIR=/var/backups/caderneta
   BACKUP_KEY=...
   ```

4. Para a nuvem, crie um espaço **privado** compatível com S3 (Cloudflare R2, Backblaze B2, AWS S3) e uma chave que acesse só ele:

   ```
   BACKUP_S3_ENDPOINT=https://...
   BACKUP_S3_BUCKET=...
   BACKUP_S3_REGION=auto
   BACKUP_S3_ACCESS_KEY=...
   BACKUP_S3_SECRET_KEY=...
   ```

5. Crie a primeira: `python -m app.backup create`.

**Guarde `BACKUP_KEY` e `STATEMENT_ENCRYPTION_KEY` fora do servidor**, em um gerenciador de senhas. Sem elas, nenhuma cópia pode ser lida, nem por você.

Se uma cópia falhar, o servidor manda e-mail para `SECURITY_ALERT_EMAIL`.

## Quanto tempo fica guardado

Sete diárias, quatro semanais e seis mensais, no servidor e na nuvem.

## Restaurar

A restauração só aceita um banco **vazio**. Ela nunca escreve por cima do banco em uso.

```bash
python -m app.backup list
python -m app.backup download caderneta-AAAAMMDDTHHMMSSZ.bak
python -m app.backup check /var/backups/caderneta/caderneta-AAAAMMDDTHHMMSSZ.bak
mysql -e "CREATE DATABASE caderneta_nova"
python -m app.backup restore /var/backups/caderneta/caderneta-....bak --into mysql+pymysql://USUARIO:SENHA@127.0.0.1/caderneta_nova
```

Depois:

1. Aponte `DATABASE_URL` para o banco novo e rode `alembic upgrade head`.
2. **Reaplique as exclusões de conta feitas depois da cópia**, com `scripts/erasure_journal.py`. Sem isso, contas apagadas voltariam.
3. Reinicie os três serviços.

Treine a restauração a cada três meses. Uma cópia que nunca foi restaurada não é garantia.

## Proteção extra

Ative no serviço de nuvem o bloqueio de exclusão por 30 dias (Object Lock). Assim, quem invadir o servidor não apaga as cópias antigas.
