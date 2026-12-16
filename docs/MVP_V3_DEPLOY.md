# Operação e homologação

1. Faça backup cifrado do MySQL de homologação e recupere uma cópia privada com a chave original.
2. Instale `requirements.lock` no Python 3.12. Execute `python -m alembic upgrade head` com o usuário de migração e teste o usuário de runtime separado. As migrations 011–015 acrescentam resgates, inscrições e recuperação, revisões/índices de conta fila de OCR e recibos por ponta de transferência.
3. Suba a API com host, CORS, TLS e SMTP autorizados. O cadastro público e Pluggy permanecem desligados em produção. O OCR e push começam desligados.
4. Para OCR em homologação Linux, confirme o binário `/usr/bin/tesseract`, idioma `eng`, permissões mínimas e isolamento. Execute `python -m app.statement_job_worker` em serviço próprio. `--once` executa um ciclo. Monitore profundidade e idade da fila. Para manutenção, execute `python -m app.maintenance` conforme política de retenção.
5. Para push, configure EAS, FCM v1 e APNs em conta autorizada. Habilite a flag só após testar entrega, revogação e rotas em aparelhos.
6. No mobile, instale com `npm ci`, valide `npx expo install --check`, forneça URL HTTPS para builds de release e gere development build de teste com SDK 58. Verifique plugins nativos no projeto Android já versionado antes de cortar release.
7. Para rollback das migrations novas, restaure backup verificado com a chave original. Faça antes uma avaliação das escritas pós-migração, pois restaurar backup anterior perde essas mudanças.

Use `scripts/run_mvp_e2e.sh` com Python que tenha `aiosmtpd==1.4.6`, Chromium e um banco MySQL vazio em loopback com sufixo `_test`. O script gera TLS descartável, usa STARTTLS local obrigatório e usa apenas amostras sintéticas. A CI tem job dedicado para esse fluxo.
