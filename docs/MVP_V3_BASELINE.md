# Baseline do ExpensesDiary

Base `fix/import-learning-reports` em `0a05c036a3d853d625b7c2fee15462f5cb7da109`. A cópia local começou sem alterações. O remoto informou a mesma revisão, 24 commits à frente de `origin/main` e nenhum atrás. A branch de trabalho parte desse commit e chama-se `feat/mvp-v3-inteligencia-financeira`.

Ambiente local Linux x86-64, 9 CPUs lógicas visíveis, Python 3.12.16, Node 24.22.3, npm 11.21.3 e MySQL Community 8.4.9 em instância descartável com bind em loopback. Nenhum banco real foi utilizado.

| Verificação da base | Resultado |
| --- | --- |
| Publicação e padrões de segredo | Passou |
| Pytest com SQLite | 150 passaram. Quatro casos de concorrência exigiam MySQL e um usava amostra privada |
| Pytest com MySQL | 154 passaram. A amostra privada PicPay permaneceu ausente |
| TypeScript e testes unitários mobile | Typecheck e 6 testes passaram |
| Compilação web | Passou |
| Compatibilidade Expo | O serviço de verificação indicou atualizações dentro do SDK 58 |
| npm audit | Identificou `cross-spawn`, `dompurify`, `minimatch` e `terser` |
| pip-audit | Nenhuma vulnerabilidade conhecida reportada no lock |
| Playwright | O download padrão de Chromium retornou 403. O Chromium alternativo foi obtido por pacote npm isolado, e o checkout intacto passou os três cenários |

## Contratos auditados

| Área | Entrada e saída | Persistência e caminhos de erro |
| --- | --- | --- |
| Acesso | `/auth/register`, `/auth/login`, `/auth/verify`, refresh, perfil e logout | Usuário, sessão vinculada ao aparelho, desafios e cotas SQL. Cadastro criava usuário antes da prova de e-mail. SMTP com STARTTLS e falha sem OTP no corpo |
| Diário | `/entries`, `/movements`, `/categories`, edição e estorno | Centavos inteiros, entradas e despesas. Contexto autenticado por Fernet. Paginação offset e pesquisa da tela limitadas ao que já havia sido carregado |
| Contas | `/accounts`, `/accounts/transfers` | Carteira padrão sem ID, abertura separada da renda, transferência com duas contas. Faltavam edição e arquivamento |
| Planos | `/goals`, `/budgets`, `/contributions` | Metas cifradas; aporte interno usa lock da carteira; prazo e alvo obrigatórios; sem resgate |
| Importação | `/imports/preview`, prévia, rascunho, confirmação e descarte | Worker isolado do processo web, leases e retenção de uma hora da prévia. Valida MIME e tamanho. Recibos duráveis, confirmações parciais e erros de duplicidade |
| Semana | `/reports/weekly`, histórico, comentário opcional e PDF local | Snapshots cifrados, totais em centavos, estorno atribuído à despesa e Groq restrita a agregados |
| Dicas | `/advisor/preferences`, padrões, simulação, aparelhos e histórico | Regras determinísticas e preços condicionados a feed verificável. O config do Expo sobrescrevia o bloco anterior com EAS e notificações |
| Navegação | Hoje, Diário, Planos, Semana e Dicas | Estado local React, stores Zustand, sessão protegida conforme plataforma. Na base, Dicas precedia Hoje na barra |
| Pluggy | Rotas históricas `/pluggy` | Simulador sob flag desligada. Sem fluxo de conexão bancária nas telas auditadas |

A carga sintética da base saturou o pool a partir de 25 usuários virtuais. O guard de cota tentava obter uma segunda conexão enquanto a dependência de autenticação retinha a primeira. O comparativo e os números por faixa estão no [relatório de validação](MVP_V3_TEST_REPORT.md).
