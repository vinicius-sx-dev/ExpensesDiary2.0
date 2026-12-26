# Open Finance via Pluggy

## Ativar

1. Copie `PLUGGY_CLIENT_ID` e `PLUGGY_CLIENT_SECRET` do painel da Pluggy para o `.env` da API.
2. Rode `alembic upgrade head` e reinicie a API. No Diário, abra "Bancos conectados" e toque em "Conectar um banco".
3. Mantenha `PLUGGY_SANDBOX=true` para ver os bancos fictícios. Ela é ignorada em produção.
4. Rode `python -m app.scheduler` ao lado da API. Ele repete falhas, atualiza conexões a cada 8 horas e termina revogações.
5. Em produção, crie um webhook no painel para `https://SUA-API/openfinance/webhook` e preencha `PLUGGY_WEBHOOK_URL` e `PLUGGY_WEBHOOK_SECRET`. Para trocar o segredo, use os dois separados por vírgula durante a troca.

O componente nativo exige uma nova build do aplicativo (`npx expo run:android` ou EAS). Expo Go não basta.
O client secret expira: acompanhe o prazo no painel. Ao vencer, novas leituras param e o diário continua.

## O caminho da pessoa

Conectar um banco, aceitar a leitura, escolher o banco, autorizar no app ou site do banco e voltar para a Caderneta.

- O banco devolve a pessoa por `caderneta://banco` (`PLUGGY_REDIRECT_URI`). Sem esse endereço, ela ficaria presa no navegador.
- O bloqueio por digital espera até 15 minutos enquanto a conexão está aberta.
- Se o celular fechar o app durante a autorização, o webhook recupera a conexão. Por isso ele é importante em produção.
- Contas de 12 a 17 anos só conectam se o responsável liberar.

**Falta testar com chaves reais e em um celular.** O teste automático usa respostas simuladas da Pluggy.

## Regras

- Compra no cartão vira despesa na data da compra, mesmo com a fatura aberta. Parcelas futuras só entram no dia.
- Pagamento de fatura, transferência entre contas próprias e aplicações não viram gasto.
- Saldo da conta nova é ajustado para ser igual ao do banco. Aplicações ficam em uma conta "Guardado e investido".
- Se já existe conta no diário, o usuário escolhe continuar nela ou criar outra antes de qualquer registro.
- Possível repetição de lançamento manual ou de extrato vira dúvida. Extrato idêntico na mesma conta é ligado sozinho.
- Lançamento excluído pelo usuário não volta. Categoria e notas do usuário são preservadas quando o banco corrige valor ou data.
- Desconectar mantém o diário e revoga o consentimento. Excluir a conta também revoga.

## Segurança

Credenciais só no servidor. Item é aceito apenas se o `clientUserId` informado pela Pluggy for do próprio usuário.
Webhook exige HMAC-SHA256 do corpo, cinco minutos de tolerância e evento único. O endereço da API é fixo e
redirecionamentos são recusados. Nomes de contrapartes, CPF, número de conta e de contrato não são gravados.

A simulação antiga (`PLUGGY_MOCK_ENABLED`) continua apenas para desenvolvimento.
