# Histórico de versões

Cada versão registra o que foi adicionado, alterado e excluído, e por quê.

## 5.0.0 · 23/12/2026

### Adicionado

- **Leitura em camadas de extratos:** modelos prontos, depois relações entre valores (sinal, seção, saldo corrido, saldo do dia), depois IA. *Por quê:* modelos fixos quebram quando o banco muda o arquivo.
- **Segunda leitura por IA** (`app/statement_ai.py`), com autorização do usuário e dados pessoais removidos. *Por quê:* achar inconsistências sem confiar cegamente em nenhum dos dois leitores.
- **Dúvidas para o usuário** quando nenhuma leitura comprova uma linha. *Por quê:* dinheiro não deve ser adivinhado.
- **Open Finance via Pluggy** (`app/openfinance`): contas, cartões, empréstimos, conciliação, webhook assinado e revogação. *Por quê:* basta preencher as chaves para ativar.
- **Sugestões automáticas** com receita, passo a passo, custo e economia estimados, para comida, jogos, festas, assinaturas, beleza e compras por impulso.
- **Estimativa de preços por estado** (`app/advisor/price_estimates.json`), com fontes e premissas identificadas.
- **Notificações de hábitos e de limites**, com opção discreta. Sem Firebase/APNs configurados, o próprio celular agenda os avisos.
- **Diagnóstico do orçamento** e **comparação de empréstimos** com médias do Banco Central.
- **Botão de câmera**, relatório mensal e exportação em PNG.
- Perfil opcional: estado, hobbies, restrições alimentares, renda e vínculo.

### Alterado

- Hábitos opcionais aparecem sem revisão manual. Marcar como essencial continua excluindo o gasto.
- A IA dos relatórios pode sugerir cortes, só em gastos não essenciais.
- Lançamento manual pede só valor e categoria. O resto fica em "Mais detalhes".
- Transferências para o próprio titular, cofrinhos e aplicações são reconhecidas e não viram gasto.
- Valores lidos de fotos já vêm preenchidos e podem ser corrigidos.
- `pypdf` 7, Expo 58.1.5, `domutils` e `plist` atualizados por segurança.
- A validação do GitHub instala as dependências de teste e roda `ruff` e `mypy`. *Por quê:* ela falhava antes de executar os testes.

### Excluído

- Busca de cidade restrita ao Paraná na tela de dicas. *Por quê:* o app passa a atender o Brasil todo por estado.
- Exigência de digitar de novo todos os campos de uma foto. *Por quê:* era lento, e o usuário agora corrige direto.
- Bloqueio de links em PDF. *Por quê:* extratos reais têm links, e o leitor nunca os abre.
