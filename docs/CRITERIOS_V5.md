# Critérios de aceite da V5

| # | Critério | Evidência | Estado |
|---|---|---|---|
| 1 | Extrato real do PicPay lido em CSV e PDF com o mesmo resultado | Teste local com arquivo do autor, 40 movimentações, saldos diários conferidos | Aceito |
| 2 | Extrato real do Banco do Brasil lido com saldos diários conferidos | Teste local com arquivo do autor, 16 movimentações | Aceito |
| 3 | Itaú, Bradesco, Santander, BTG e Nubank | Só exemplos sintéticos | **Falta arquivo real** |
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
