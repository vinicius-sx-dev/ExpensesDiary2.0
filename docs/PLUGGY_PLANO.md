# Pluggy real: plano de implementação

Decisão: usar a Pluggy como intermediária. Sandbox primeiro, produção depois do contrato.
Documentação consultada em 23/12/2026: https://docs.pluggy.ai

## Fatias

1. **Conexão (sandbox).** Tabela `pluggy_items` (dono, item cifrado, status, consentimento).
   `POST /pluggy/connect-token` no servidor; `react-native-pluggy-connect` no app.
   Ao receber um item, buscar na API e conferir `clientUserId` antes de vincular ao usuário.
2. **Contas e transações.** `GET /v2/transactions` com cursor `next`. Aceitar campos novos e
   guardar só os necessários. `PENDING` não entra no saldo; `POSTED` entra.
   Cartão: valor positivo é compra. Usar `type` para a direção.
3. **Atualizações.** Webhook com `X-Pluggy-Signature` sobre o corpo bruto, tolerância de
   5 minutos, comparação constante, `eventId` único e resposta rápida; processar em fila.
   Tratar criação, atualização, exclusão e reaparecimento.
4. **Conciliação.** Reconhecer o que já veio de extrato ou lançamento manual, transferências
   próprias e pagamento de fatura. Na dúvida, pedir confirmação; nunca apagar em silêncio.
5. **Consentimento.** Tela de conexões com status, reconectar e revogar. Excluir a conta do
   usuário também deve excluir os itens na Pluggy.
6. **Empréstimos.** Tipo, CET, saldo e parcelas para diagnóstico e comparação explicativa.

## Critérios de aceite

- Repetir sincronização ou webhook não duplica nem altera saldos.
- Um usuário não consegue vincular ou ler item de outro.
- Credenciais, payload bruto e tokens não aparecem em logs, no banco em claro ou no app.
- Consentimento expirado mostra "Reconectar", nunca "sem gastos".

## A confirmar com a Pluggy antes de assinar

Preço por conexão e mínimo mensal, categorização e estabelecimento no plano, empréstimos por
banco, prazo de entrada em produção, exigências cadastrais e responsabilidades de LGPD.
