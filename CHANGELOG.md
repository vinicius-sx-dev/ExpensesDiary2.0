# Histórico de versões

Cada versão registra o que foi adicionado, alterado e excluído, e por quê.

## 5.3.2 · 26/12/2026

### Alterado

- **O Gemini passa a ser a IA do app**, no lugar da Groq. A Groq fica como reserva opcional, igual ao pré-renderizador. Vale para leitura de extratos, comentários da semana e mensagens das dicas.
- Os três usos passam por `app/ai_client.py`. Os avisos de permissão e a política de privacidade citam os dois serviços.

## 5.3.1 · 26/12/2026

### Alterado

- **Fotos e PDFs escaneados são lidos também no Windows.** Os limites de memória, processador e programas usam o Job Object do Windows. O GitHub testa em um Windows real a cada envio.
- PDFs escaneados viram imagem com uma biblioteca Python (`pypdfium2`). *Por quê:* o `pdftoppm` era um programa à parte, que faltava no roteiro da VPS.
- Importar no Windows não exige mais `ALLOW_WINDOWS_IMPORT_DEV`. Produção continua só no Linux.

### Corrigido

- Sem o Tesseract, a foto ficava na fila. Agora o app avisa na hora.

## 5.3.0 · 25/12/2026

### Adicionado

- **Nome Caderneta e novo ícone:** o caderno escolhido, com a moeda que brota.
- **Contas de 12 a 17 anos com autorização do responsável.** E-mail confirmado, CPF conferido na base oficial, controles e registro de cada ação. Fica desligado até o contrato com o Serpro. *Por quê:* a lei pede mais do que uma data digitada. Ver `docs/MENORES.md`.
- **Volta do banco para o app** na conexão Pluggy, e recuperação da conexão se o celular fechar o app no meio.
- **Ensinamento do dia** em Hoje, com 39 textos curtos em `app/lessons.json`. Para acrescentar, basta incluir um item no arquivo.
- **Cinco notícias de economia** da Agência Brasil, em uma linha discreta no fim de Hoje. Só carregam quando abertas.
- **Alerta de ataque** por e-mail, com bloqueio temporário da origem.
- **Cópia diária do banco**, criptografada, no servidor e na nuvem, com restauração testada. Ver `docs/BACKUP.md`.
- **Agendador único** (`python -m app.scheduler`) no lugar de várias tarefas do cron.
- **Pasta `deploy/`** com Nginx e serviços para a VPS.

### Alterado

- O cadastro pede a data de nascimento. Contas antigas informam uma vez, ao abrir.
- O identificador do app passou a `app.caderneta.mobile`. *Por quê:* não pode mudar depois de publicado.
- Quando a loja informa a idade, vale o sinal mais protetor.

### Corrigido

- **A conexão com banco não tinha endereço de volta** e o bloqueio por digital podia encerrá-la no meio.
- Rotas da Pluggy respondiam a visitantes que o recurso estava desligado. Agora pedem login primeiro.
- O `.env.example` copiado sem mudanças impedia a API de ligar (`ADVISOR_PUSH_ENABLED` vazio).
- JSON aninhado demais é recusado antes de ser lido.
- A API se recusa a ligar em produção com o `JWT_SECRET` que ficou exposto no histórico do Git.

### Excluído

- Nada.

## 5.2.0 · 25/12/2026

### Adicionado

- **Quanto dá para gastar por dia**, até o próximo recebimento. Desconta contas a pagar, dinheiro reservado e aportes prometidos. O salário previsto aparece separado. *Por quê:* responder "posso gastar hoje?" é mais útil do que mostrar só o saldo.
- **Ritmo de gastos:** quando o dinheiro acaba, ou quanto sobra, se tudo continuar igual.
- **Contas e recebimentos** em Planos, com calendário, parcelas numeradas, pagamento em dois toques e sugestões tiradas do Diário. Um pagamento importado dá baixa na conta sozinho.
- **Aviso antes de vencer**, sem disputar o limite semanal das dicas.
- **Primeiros passos** na tela Hoje, marcados pelos dados reais.
- **Bloqueio por digital, rosto ou senha do aparelho**, com proteção na lista de apps recentes. *Por quê:* o login agora dura meses.
- **Esconder valores** com um toque.
- **Modo escuro**, igual ao aparelho ou escolhido.
- **Ícone, tela de abertura e `eas.json`.** O script `scripts/icons.py` desenha as três propostas.
- **Avisos de falha no próprio servidor**, só com o lugar do código. *Por quê:* corrigir defeitos sem enviar dados a outra empresa.
- Rascunhos da política de privacidade, dos termos e da página de exclusão (`docs/legal`), e o guia `docs/GERAR_APP.md`.

### Alterado

- **Preços das receitas:** itens com fonte passaram de 20 para 41 de 84 (Procon-SP e CEAGESP).
- Exportar em PDF sempre mostra os valores; a imagem PNG pede para mostrá-los antes.
- O app não pede mais acesso a fotos, microfone nem armazenamento de leitura.

### Corrigido

- **`/health/ready` respondia "Migração pendente" desde a 5.0.0**, porque esperava a migração 020. Um teste agora compara com a última migração.

### Excluído

- Nada.

## 5.1.0 · 23/12/2026

### Adicionado

- **17 bancos no seletor:** Inter, C6, PagBank, Neon, Next, Will, PAN, Original, Safra, BMG, Sicoob, Banrisul, BRB, Banco do Nordeste, Stone, InfinitePay e Cora, com busca. *Por quê:* a maioria dos usuários tem conta em mais de um banco.
- **Layouts reais de 14 bancos** reconstruídos com dados inventados (`tests/bank_layouts.py`), entre eles BTG por dia, BTG Remunera+, PicPay antigo e PicPay Negócios.
- **Colunas por posição, saldo por dia, resumo do cabeçalho e valores com ponto decimal** no leitor de extratos. *Por quê:* vários PDFs não trazem sinal nem repetem a data.
- **Comprovantes em PDF** de Pix, transferência e boleto.
- **Lista de aparelhos conectados**, com nome do modelo, último uso e opção de desconectar um só.
- **Resposta ao toque** em todos os botões (encolhe, escurece e vibra no celular), avisos de confirmação, transição lateral entre abas e barras animadas. Tudo respeita a opção "reduzir movimento".
- **Fotos CC0**, ícones Lucide e fonte Gabarito, guardados no app. Créditos em `mobile/assets/CREDITS.md`.
- **Botão Registrar** em todas as telas.
- Testes permanentes de velocidade, toque, sessão e tamanho dos controles.

### Alterado

- **Velocidade:** as abas ficam prontas em segundo plano e guardam rolagem e texto digitado; respostas recentes são reaproveitadas da memória; salvar atualiza só o que mudou e fecha o formulário sem esperar.
- **Sessão do aparelho:** renova por mais 30 dias a cada uso, até 6 meses. *Por quê:* antes, terminava sempre 30 dias depois do login.
- **Queda de rede na renovação não desconecta mais.** O token anterior vale até o novo ser usado; depois disso, reutilizá-lo encerra a sessão, como antes.
- Falha momentânea do cofre do celular oferece "Tentar de novo" em vez de desconectar.
- Diário em linhas agrupadas por dia; editar e excluir aparecem ao tocar. Importação, bancos e contas abrem por atalhos.
- Datas em DD/MM/AAAA e mês escolhido por setas.
- "Saldos conferidos" só aparece quando **todos** os intervalos fecham.
- Tela de importação dividida em módulos (`src/components/statement`).

### Corrigido

- "Soma não bate" aparecia em arquivos corretos de Sicoob, C6, Santander, Itaú, Mercado Pago e Nubank.
- Tarifas com data eram ignoradas quando a descrição tinha palavras como "taxa" ou "encargos".
- "Compra no débito" sozinho virava nome de loja.
- O teste automático `test_generic_reader_only_returns_written_amounts` falhava em descrições de duas linhas. O leitor estava certo.

### Excluído

- Botão "Sair" do topo; agora fica em Configurações. *Por quê:* um toque acidental exigia novo código por e-mail.
- Vídeos decorativos e a dependência `expo-video`. *Por quê:* ficavam escondidos atrás de um botão e pesavam no app.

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
