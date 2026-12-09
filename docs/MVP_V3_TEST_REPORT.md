# Relatório de validação do MVP V3

Branch `feat/mvp-v3-inteligencia-financeira`, a partir de `0a05c036a3d853d625b7c2fee15462f5cb7da109`. Em 9 de dezembro de 2026 foram executadas validações no ambiente local. A branch tem implementações funcionais e testes reais, com itens de implementação e homologação em aberto. O lançamento permanece bloqueado.

## Rastreabilidade dos incrementos

| Revisão | Conteúdo |
| --- | --- |
| `698bde2` | Dependências auditadas e configuração nativa do Expo |
| `2a78a5c` | Cadastro, recuperação, domínio financeiro, documentos, análise e exportação |
| `0906e78` | Fluxos do app, mídia e infraestrutura de teste |
| `5e4d86a` | Conciliação por duas pontas, compatibilidade Expo e verificação do PDF real |

## Execuções

| Suíte | Baseline | V3 |
| --- | --- | --- |
| API MySQL 8.4.9 | 154 passaram; 1 skip | 174 passaram; 1 skip da amostra PicPay privada |
| Unitários mobile | 6 passaram | 6 passaram |
| Browser com fixtures HTTP | 3 passaram, em 360/768/1280 px | 4 passaram, em 360/390/768/1280 px |
| Browser com serviços reais locais | Não havia essa suíte | 1 passou. Cadastro, OTP STARTTLS, upload multipart, confirmação, meta, aporte, resgate e PDF |
| Bundle Android | Fora da rodada da base | Export Hermes de 2,1 MB e seis ativos. APK e instalação em aparelho pendentes |
| Auditorias | Quatro pacotes npm afetados; pip lock sem vulnerabilidades conhecidas | Zero vulnerabilidades conhecidas em npm audit e pip-audit |

## Evidências de funcionamento

| Área | Validação executada | Limite de cobertura |
| --- | --- | --- |
| Cadastro, OTP e recuperação | Conta só existe após verificação do e-mail. Cenário separado cobriu código de recuperação rejeitado no login, vínculo ao aparelho, uso único e revogação do access/refresh | SMTP STARTTLS local com caixa sintética. SMTP externo, alteração de e-mail e ciclo de exclusão aguardam |
| Resgate e meta guiada | E2E criou meta incompleta, reservou R$ 30 e resgatou R$ 10. O app mostrou R$ 20 reservados. API testou retry, inconsistência, idempotência e acesso cruzado | Conta financiadora e teste concorrente específico para resgate aguardam |
| Contas e transferência | Testes HTTP verificaram versão, histórico, arquivamento, integridade de saldo e replay de criação. Duas pontas de R$ 15 geraram uma transferência e saldo de −R$ 15 / R$ 15 nas contas | Reversão completa de transferências e estornos permanece em aberto |
| Documentos | Upload binário XLSX/TXT, prévia sem escrita, fórmula/externo/valor ambíguo recusados. Fluxo web real enviou CSV multipart e confirmou duas linhas | Matriz ampliada de documentos e dispositivos físicos pendentes |
| OCR | Tesseract rodou sobre imagem sintética. Foram confirmados OCR, regiões, validação, isolamento da fila e retomada de lease perdido. O original cifrado foi removido após gerar prévia | Falta corpus de layouts livres, PDF de imagem, manuscrito e OCR em português |
| Diário | Cursor estável em teste com inserção entre páginas, nome exato do estabelecimento e filtros na API | Virtualização integral e filtros visuais completos ainda ausentes |
| Análise | Totais calculados na API, janelas equivalentes, estorno em período posterior com consumo negativo, recorrência de fim de mês e isolamento | Classificador por corpus calibrado, perfis e descarte persistente ainda ausentes |
| Receitas | 60 IDs únicos, ingredientes e preparo. Busca por grupo com preços nulos | Faltam seed verificável e correspondência específica ampliada |
| Notificações | Janela silenciosa, limite semanal, lembrete mensal, dedup e passe do transporte de teste | FCM/APNs e dispositivos reais, outros gatilhos e variações de presença ficam pendentes |
| Saída de dados | CSV para o titular escapou fórmula e excluiu transação de outro usuário. E2E baixou PDF local com assinatura `%PDF-` | PDF nativo e exportação integral legalmente revisada ficam pendentes |
| Mídia | FFprobe validou H.264, resolução, duração e ausência de áudio. Assets incluídos no export web | Player e consumo de memória em aparelhos aguardam |
| Banco | MySQL novo, upgrade de fixture legada a partir de 004, dump e restauração com a mesma chave. Mantidos valor de 1.234 centavos e contexto protegido | Bancos e dados reais ficaram fora da rodada |

## Medições

MySQL 8.4.9, Python 3.12.16 e Linux x86-64 com 9 CPUs lógicas visíveis. TestClient chamou o ASGI no processo com IPs sintéticos distintos, sem tráfego para produção. Cada usuário virtual executou uma consulta de movimentos, uma de contas, uma do relatório semanal e uma escrita. A amostra inclui um diário com 10.000 movimentos e 99 históricos menores. Percentil por posto mais próximo. Os p95 incluem as respostas de limitação. O endpoint de movimentos passa de offset legado para cursor na versão alterada.

| Usuários virtuais | Base com 5xx | V3 com 5xx | V3 com 429 | V3 p95 diário | V3 p95 contas | V3 p95 semana | V3 p95 escrita |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 10 | 0/40 | 0/40 | 0 | 233 ms | 153 ms | 191 ms | 119 ms |
| 25 | 38/100 | 0/100 | 0 | 565 ms | 554 ms | 449 ms | 351 ms |
| 50 | 144/200 | 0/200 | 0 | 624 ms | 980 ms | 1.035 ms | 827 ms |
| 100 | 343/400 | 0/400 | 107 | 1.193 ms | 1.211 ms | 1.215 ms | 1.149 ms |

Na base os p95 do diário foram 262 ms, 10,22 s, 20,27 s e 50,15 s, respectivamente. O controle de admissão da V3 devolve 429 com Retry-After quando sua fila atinge o prazo. As metas de latência de leitura foram atingidas nessa rodada de 10 usuários virtuais. Sob carga maior, a latência e a quantidade de 429 devem ser consideradas para dimensionamento. A amostra de 740 requisições não representa uso continuado em infraestrutura real.

| Operação | Resultado |
| --- | --- |
| Consulta com filtro no diário de 10.000 linhas | p50 33,36 ms, p95 44,51 ms. A amostra percorreu 600 linhas em 12 páginas |
| CSV com 1.000 linhas, worker isolado | p95 230 ms em 15 amostras na V3. Na base, p95 172 ms |
| OCR impresso de uma página sintética | p50 216 ms, p95 315 ms em 15 amostras. Pico do filho 27.632 KiB |
| Vídeos locais | 30–37 KB por vídeo, 5 s, 24 fps |

## Gates pendentes

Os IDs da especificação são agrupados pelos trechos ainda abertos. AUTH-05 exige validação SMTP no ambiente autorizado, embora a falha controlada já esteja testada. UI-02 e IMP-11 exigem dispositivos e tecnologia assistiva. FIN-03 ainda precisa de reversões completas, FIN-04 de concorrência específica de resgate, FIN-06 de cobertura de outros formatos de fatura e FIN-07 de uma travessia integral dos 10.000 itens sob escrita paralela. IMP-03–06/09/12 exigem corpus ampliado, formatos faltantes e carga concorrente com worker/leases em infraestrutura alvo. ML-01–03, REC-03/05, FOOD-02–04 e PUSH-01–04 exigem expansão de alias/regras, feedback persistente, preços verificáveis, gatilhos e recebimento em aparelho. REP-02 e OPS-03 exigem build e PDF nativos. SEC-02 ainda não cobre exclusão de conta. Consulte o [checklist de lançamento](MVP_V3_RELEASE_CHECKLIST.md).

## Reprodução

```bash
python scripts/check_publication.py
python -m pip_audit -r requirements.lock --no-deps --disable-pip
TEST_DATABASE_URL='mysql+pymysql://.../nome_test' python -m pytest -q -rs
PYTHONPATH=. python tests/integration/upgrade_fixture.py
EXPO_PUBLIC_API_URL=https://api.example.test npm --prefix mobile run typecheck
cd mobile
node --experimental-strip-types --test tests/*.test.mjs
npx expo install --check
EXPO_PUBLIC_API_URL=https://api.example.test npx expo export --platform web
npx playwright test
npm audit --audit-level=low
```

Capturas de [Hoje na base](evidence/Baseline_Hoje_360.png), [Hoje na V3](evidence/MVP_V3_Hoje_360.png) e [resgate em execução real](evidence/MVP_V3_Resgate_E2E_390.png). A extração de texto do PDF produzido pela execução real confirmou R$ 60,00 de disponível registrado e R$ 10,00 resgatados, depois de R$ 100,00 de entrada, R$ 20,00 de despesa e R$ 30,00 de aporte.

O CLI do Expo consultou a matriz remota durante a auditoria. A resposta alternou entre os patches React Native 0.88.1 e 0.88.2 sem mudança de SDK. A versão instalada final segue React Native 0.88.2, como indicado no manifesto `bundledNativeModules.json` do Expo 58.1.2. A checagem do manifesto local passou. A última consulta remota excedeu o tempo limite do proxy. As auditorias de dependências rodaram separadamente.

O roteiro MySQL usa bancos descartáveis separados para suíte, upgrade, restauração, benchmark e E2E. Veja [operação](MVP_V3_DEPLOY.md) e [gates de publicação](MVP_V3_RELEASE_CHECKLIST.md).
