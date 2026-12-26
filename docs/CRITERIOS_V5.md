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
| 15 | Política de privacidade e termos | Rascunhos em `docs/legal` | **Falta** definir o responsável, revisar com advogado e publicar |
| 16 | BTG, PicPay antigo/Negócios e bancos menores | `tests/test_bank_layouts.py`: 22 layouts de 14 bancos lidos como PDF; CSV de Inter e C6 | Aceito na estrutura; **falta arquivo real**. Dez bancos só têm leitor por conteúdo |
| 17 | Remover uma linha do extrato é percebido | `test_a_missing_movement_is_always_noticed` | Aceito, exceto primeira e última linha sem saldo informado |
| 18 | Botões respondem, animações respeitam "reduzir movimento" | `tests/ui/speed.spec.ts` | Aceito no navegador; vibração **falta aparelho real** |
| 19 | Voltar a uma aba não baixa nada de novo | `tests/ui/speed.spec.ts` | Aceito |
| 20 | Queda de rede não desconecta; token reutilizado encerra a sessão | `tests/test_sessions.py`, `device.test.mjs`, `races_v4.py` | Aceito em lógica; **falta aparelho real** |
| 21 | Imagens livres e registradas | `mobile/assets/CREDITS.md` | Aceito |
| 22 | Valor por dia nunca promete mais do que existe | `test_never_promises_more_than_there_is`: 300 cenários aleatórios por execução | Aceito |
| 23 | Renda prevista aparece separada; reservas e aportes prometidos são descontados | `tests/test_planning.py` | Aceito |
| 24 | Pagamento importado não é contado duas vezes, e o usuário pode corrigir | `test_a_recorded_payment_is_not_counted_twice`, `planning.spec.ts` | Aceito |
| 25 | Aviso antes do vencimento | `test_planning.py`, `planning.test.mjs` | Aceito em lógica; **falta aparelho real** |
| 26 | Bloqueio por digital, rosto ou senha | `planning.test.mjs` | Aceito em lógica; **falta aparelho real** |
| 27 | Esconder valores cobre todas as abas | `planning.spec.ts` | Aceito |
| 28 | Contraste mínimo de 4,5:1 nos dois temas | `planning.test.mjs`, `planning.spec.ts` | Aceito, exceto texto sobre foto (camada escura) |
| 29 | Aviso de falha não leva texto nem identificação | `test_failures_are_grouped_and_never_keep_text`, `planning.test.mjs` | Aceito |
| 30 | Projeto nativo com ícone, abertura, temas e permissões mínimas | `expo prebuild` de Android e iOS | Aceito na geração; **falta compilar com conta Expo** |
| 31 | Só com a chave da Pluggy: tocar, escolher o banco, autorizar e voltar | `test_openfinance.py`, `autonomy.spec.ts`, `expo prebuild` | Aceito com respostas simuladas; **falta chave real e aparelho** |
| 32 | Menor sem autorização não abre nada; responsável é conferido por e-mail e CPF | `test_family.py`, `family.spec.ts` | Aceito com Serpro simulado; **faltam contrato e advogado** |
| 33 | Bloqueios de menor valem no servidor | `test_family.py` | Aceito |
| 34 | Cinco notícias, no máximo uma mundial, e um ensinamento por dia | `test_defenses.py`, `family.spec.ts` | Aceito |
| 35 | Ataque identificado gera alerta e bloqueio | `test_defenses.py` | Aceito em lógica; **falta e-mail real** |
| 36 | Cópia criptografada restaura todos os dados | `test_backup.py`, com MySQL real e S3 emulado | Aceito; **falta a nuvem escolhida** |
| 37 | Rajada, IP forjado e conexão lenta são contidos | Nginx 1.24 com `deploy/nginx.conf` | Aceito em ambiente isolado; **falta a VPS** |

## Preços das receitas

41 dos 84 ingredientes têm fonte; 41 são premissas do projeto e 2 (água e gelo) custam zero. Frutas e legumes usam o atacado da CEAGESP multiplicado por 1,6, a mediana entre varejo e atacado de seis produtos que têm os dois preços (de 1,23 a 2,66). Folhas vendidas em maço ficaram como premissa, porque essa relação não vale para elas.

## Velocidade medida

Navegador com processador limitado a 1/6, 50 movimentações, mediana de três execuções. Medir em celular ainda é necessário.

| Ação | 5.0.0 | 5.1.0 |
| --- | --- | --- |
| Abrir o Diário pela primeira vez | 216 ms, 4 buscas | 20 ms, 1 busca |
| Voltar ao Diário | 136 ms, 4 buscas | 15 ms, 0 buscas |
| Voltar às Dicas | 27 ms, 3 buscas | 16 ms, 0 buscas |
| Buscas depois de salvar um gasto | 6, com o formulário esperando | 3, com o formulário já fechado |
| Pacote inicial na web | 810 KB | 715 KB |

