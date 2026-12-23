# Critérios de aceite da V5

| # | Critério | Evidência | Estado |
|---|---|---|---|
| 1 | Extrato real do PicPay lido em CSV e PDF com o mesmo resultado | Teste local com arquivo do autor, 40 movimentações, saldos diários conferidos | Aceito |
| 2 | Extrato real do Banco do Brasil lido com saldos diários conferidos | Teste local com arquivo do autor, 16 movimentações | Aceito |
| 3 | Itaú, Bradesco, Santander, BTG e Nubank | Estruturas publicadas, refeitas em `tests/bank_layouts.py` | Aceito na estrutura; **falta arquivo real** |
| 4 | IA só completa o que está escrito no documento e nunca grava sozinha | `tests/test_statement_ai.py`, `tests/test_reader_fuzz.py` | Aceito com IA simulada |
| 5 | Dúvidas bloqueiam a confirmação até a resposta | `test_statement_ai.py`, `autonomy.spec.ts` | Aceito |
| 6 | Dados pessoais de transferências não saem do servidor | Testes de remoção de nomes e documentos | Aceito |
| 7 | Pluggy ativa só com as chaves, sem duplicar nem misturar usuários | `tests/test_openfinance*.py` | Aceito com provedor simulado |
| 8 | Conexão no sandbox real da Pluggy | Exige as chaves do autor | **Pendente** |
| 9 | Sugestão automática com custo, economia e passo a passo | `tests/test_suggestions.py` | Aceito |
| 10 | Notificação antes do hábito, inclusive sem Firebase | `alerts.test.mjs`, `test_suggestions.py` | Aceito em lógica; **falta aparelho real** |
| 11 | Câmera envia foto e permite correção | `autonomy.spec.ts` no navegador | Aceito no navegador; **falta aparelho real** |
| 12 | PDF, PNG e relatório mensal | `autonomy.spec.ts` | Aceito no navegador; **falta aparelho real** |
| 13 | Diagnóstico e comparação de crédito | `tests/test_suggestions.py` | Aceito |
| 14 | Concorrência e migração em MySQL | Suíte em MySQL, `test_openfinance_races.py` | Aceito |
| 15 | Política de privacidade e termos | Texto jurídico | **Pendente antes do lançamento** |
| 16 | BTG, PicPay antigo/Negócios e bancos menores | `tests/test_bank_layouts.py`: 22 layouts de 14 bancos lidos como PDF; CSV de Inter e C6 | Aceito na estrutura; **falta arquivo real**. Dez bancos só têm leitor por conteúdo |
| 17 | Remover uma linha do extrato é percebido | `test_a_missing_movement_is_always_noticed` | Aceito, exceto primeira e última linha sem saldo informado |
| 18 | Botões respondem, animações respeitam "reduzir movimento" | `tests/ui/speed.spec.ts` | Aceito no navegador; vibração **falta aparelho real** |
| 19 | Voltar a uma aba não baixa nada de novo | `tests/ui/speed.spec.ts` | Aceito |
| 20 | Queda de rede não desconecta; token reutilizado encerra a sessão | `tests/test_sessions.py`, `device.test.mjs`, `races_v4.py` | Aceito em lógica; **falta aparelho real** |
| 21 | Imagens livres e registradas | `mobile/assets/CREDITS.md` | Aceito |

## Velocidade medida

Navegador com processador limitado a 1/6, 50 movimentações, mediana de três execuções. Medir em celular ainda é necessário.

| Ação | 5.0.0 | 5.1.0 |
| --- | --- | --- |
| Abrir o Diário pela primeira vez | 216 ms, 4 buscas | 20 ms, 1 busca |
| Voltar ao Diário | 136 ms, 4 buscas | 15 ms, 0 buscas |
| Voltar às Dicas | 27 ms, 3 buscas | 16 ms, 0 buscas |
| Buscas depois de salvar um gasto | 6, com o formulário esperando | 3, com o formulário já fechado |
| Pacote inicial na web | 810 KB | 715 KB |

