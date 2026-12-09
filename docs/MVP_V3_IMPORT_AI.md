# Importação e OCR

CSV, OFX, XML/CAMT, DOCX e PDF textual seguem o pipeline existente. XLSX aceita um worksheet tabular, até 20 colunas e até 2.000 linhas de dados. Datas devem ser textuais completas ou células ISO compatíveis. Valores usam precisão decimal até centavos e direção explícita, sinal inequívoco ou colunas separadas de crédito e débito. TXT exige tabulação e cabeçalho reconhecido. XLSX/TXT usam seleção de layout genérico.

O parser OOXML valida formato ZIP, tamanho expandido, razão de compressão, nomes repetidos, paths, XML, relações externas e possíveis referências a macros. XLSX também recusa fórmulas, planilhas múltiplas, células mescladas e conexões de dados. Uma entrada ambígua recusa o documento nesse adapter. Confirme sempre a cobertura do documento original.

## OCR impresso em opt-in

`STATEMENT_OCR_ENABLED=true` habilita PNG e JPEG no Linux com Tesseract 5 e `eng.traineddata`. O formato homologado no corpus sintético tem uma página, cabeçalho `DATA VALOR BRL` e linhas como `2025-01-05 -12,34`. O worker reencoda pixels, limita a imagem a 6 milhões de pixels, executa OCR local, valida todas as linhas reconhecidas e devolve as regiões, o texto lido e a versão do parser. O limiar de OCR é um filtro operacional. A prévia mantém os itens da imagem desmarcados. Para registrar uma linha, confira data, magnitude e direção no original. O servidor valida a revisão contra os candidatos cifrados, dentro da transação de confirmação.

Via `POST /imports/preview?queued=true`, o cliente recebe 202 e acompanha `GET /imports/jobs/{id}`. `GET /imports/jobs` lista processamentos retomáveis, enquanto prévias prontas ficam em `GET /imports`. A exclusão de job cancela a gravação de prévia sob lease. O original permanece cifrado por até uma hora de uso e é apagado no sucesso, cancelamento, falha definitiva ou limpeza de expirados. Um lease de 45 s cobre uma execução com timeout menor. O worker admite duas tentativas, reaproveita limites de upload existentes e permite até dois jobs ativos por usuário. A identidade do upload faz dedup por locatário.

Pendentes de implementação ou homologação: OCR de PDF digitalizado e misto, HEIC, manuscrito em português, retificação guiada dos campos divergentes, análise de layout livre, comparação de OCR com múltiplos motores, câmera com recorte e perspectiva, totalização de páginas e linhas não identificadas, e treinamento ou provedor semântico. PDF digitalizado segue recusado com orientação de alternativa. O motor implementado não lê comprovantes gerais ou instruções de um documento.
