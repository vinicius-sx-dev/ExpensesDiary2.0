# Atualização de integridade financeira

A branch parte de `cdc0ace`. As migrações 005 a 010 acrescentam recibos por linha, índice privado de aprendizado, contas, transferências, estornos vinculados, revisão de essencialidade e identificadores OFX protegidos.

## Atualização local

Pare a API e os jobs. Faça backup do banco e confirme a restauração em uma instância descartável. Mantenha o `DATABASE_URL`, o `JWT_SECRET` e a `STATEMENT_ENCRYPTION_KEY` existentes. A chave precisa ser a mesma que criptografou os dados legados. Revise a saída de `alembic current` antes de aplicar a migração. Em caso de rollback, restaure o backup com a versão anterior do código.

```sh
git fetch origin
git switch --track origin/fix/financial-integrity-and-learning
python -m pip install -r requirements.lock
python -m alembic current
python -m alembic upgrade head
python -m uvicorn app.main:app --host 0.0.0.0 --port 8000
```

No Windows, execute os comandos de Python com o ambiente virtual ativado por `.venv\Scripts\Activate.ps1`. Para importação, use Linux/WSL ou o modo de desenvolvimento Windows já documentado no projeto. Em outro terminal, configure `EXPO_PUBLIC_API_URL` com o endereço acessível ao dispositivo.

```sh
cd mobile
npm ci
npx expo run:android
```

Para iOS, use `npx expo run:ios` no macOS. Quando a pasta nativa precisar ser regenerada, revise as mudanças locais antes do prebuild.

## Validação

| Caso | Evidência |
|---|---|
| CSV, PDF textual, OFX e DOCX | Fixtures sintéticas das estratégias PicPay, Nubank, BB, Itaú, Bradesco, Santander, Caixa, BTG, Sicredi e Mercado Pago. |
| XML | Fixtures sintéticas dos esquemas aceitos, incluindo CAMT.053. |
| PDFs com páginas sem camada de texto | Recusa com erro específico. OCR pendente. |
| Confirmação parcial | A segunda linha fica disponível após confirmar a primeira. Retry da primeira não duplica. |
| Integridade | Transferência de R$ 500 preserva o patrimônio e gera R$ 0 em renda e consumo. Compra de R$ 100 com estorno de R$ 40 gera R$ 60 de consumo e R$ 0 de renda. |
| Aprendizado local | Com 5.001 exemplos sintéticos, a consulta passou de 143,82 ms para 0,35 ms na mediana de três execuções em SQLite. O exemplo mais antigo passou a ser encontrado. |
| Worker PDF | Mesma precisão nos dois arquivos sintéticos. Mediana de três execuções passou de 143,3 para 122,5 ms no PDF de duas linhas e de 405,6 para 383,9 ms no PDF de 100 páginas e 2.000 transações. |

Uma comparação exploratória com pdfplumber 0.11.9 encontrou os campos esperados nos dois PDFs sintéticos, sem medir o mesmo pipeline. O teste em processo isolado continua com pypdf. A adoção de um extrator complementar depende de ganho demonstrado em layouts complexos e compatibilidade com os limites do worker.

## Roteiro em dispositivo

1. Entre com 2FA. No Diário, selecione um CSV e um PDF textual de teste. Confira valores, sinais, quantidade e categorias antes de salvar.
2. Confirme apenas parte da prévia, salve a revisão, reinicie o app e retome pela lista de prévias pendentes. Reenvie o arquivo após expirar e confira o reconhecimento das linhas confirmadas.
3. Registre duas contas e confira os saldos antes e depois de uma transferência. Valide o consumo líquido após conciliar um estorno.
4. Abra Hoje e Semana. Gere um PDF sem comentários e outro com comentários solicitados explicitamente. Salve o retrato e abra pelo histórico. Edite um lançamento e consulte novamente a semana para conferir que os comentários históricos ficaram vinculados ao retrato original.

## Limites desta entrega

A validação bancária desta rodada usou fixtures sintéticas. OCR, IA auxiliar de importação, layouts generalistas com datas agrupadas ou descrições quebradas, resgate de metas, conciliação automática de contrapartes e homologação das integrações externas continuam pendentes. O fluxo de fatura exige vínculo explícito com a conta onde as compras foram registradas. A deduplicação comprovada entre arquivos se aplica ao OFX com identificador e conta de origem. Outros cruzamentos podem exigir revisão manual. O benchmark não mediu memória ou concorrência de PDFs próximos de 5 MiB. A confirmação mantém o processamento em worker isolado e síncrono.
