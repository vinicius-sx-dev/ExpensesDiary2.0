# Arquitetura do MVP V3

A API FastAPI continua sendo a fonte dos valores oficiais. MySQL 8.4 armazena o diário, e Alembic aplica a evolução incremental. O cliente Expo 58 exibe centavos e usa rascunhos em memória. SQLite continua disponível para testes rápidos.

| Camada | Alteração entregue |
| --- | --- |
| Acesso | Cadastro pendente vinculado ao aparelho, ativação depois do OTP, recuperação de senha com propósito separado e revogação de sessões/dispositivos |
| Domínio | Movimentos de reserva com sinal na leitura e magnitude positiva na tabela, revisão cifrada de contas, arquivamento e paginação por data/tipo/ID |
| Documentos | Adapters XLSX/TXT e OCR local restrito, revisão de campos financeiros, job SQL com lease, recuperação e limpeza de originais |
| Análise | Recorrência conservadora por estabelecimento e conta, comparação de janelas equivalentes e projeção mensal de metas |
| Apresentação | Assistente de metas, painel de receitas, vídeos locais e configurações, com navegação Hoje, Diário, Planos, Semana e Dicas |
| Operação | Admissão de concorrência, teste web real com HTTPS/SMTP/MySQL e pipeline de validação documental |

A API mantém o endpoint legado de movimentos com sua enumeração original. O cliente atualizado usa `/movements/page`. Metas incompletas aparecem mediante `/goals?include_planning=true`, protegendo leitores legados que esperam valor e data. O histórico de snapshots continua persistido.

O job de OCR roda em processo próprio. A API entrega dados cifrados à fila SQL. O worker monta uma amostra em memória e executa um binário local com ambiente mínimo. Ele grava apenas a prévia e seu status na mesma transação. O lançamento continua dependente da confirmação autenticada. O isolamento de rede do contêiner faz parte da configuração de homologação.
