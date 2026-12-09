# Avaliação do OCR e da inteligência

| Item | Configuração |
| --- | --- |
| OCR | Tesseract 5.5.0, modelo local `eng`, PSM 6, uma thread, pipeline `tesseract-printed-brl-v1` |
| Entrada de regressão | Imagem sintética legível com cabeçalho explícito e três linhas numéricas. Um segundo documento sintético testa o caminho de fila e recovery |
| Reconhecimento observado | 3/3 nas duas direções na imagem principal. Datas e valores correspondentes em centavos. O conjunto não estima acurácia por emissor, ruído ou manuscrito |
| Segurança da escrita | A confirmação sem reentrada de dados, ou com valor divergente, retornou 422. A seleção válida gravou um movimento e preservou as duas linhas pendentes |
| Classe de gasto | Reuso do índice privado de estabelecimentos confirmados. Conflitos suspendem a sugestão. Categorias explicitamente pendentes ficam fora da aprendizagem |
| Recorrência | Três datas distintas, dados confirmados, grupos por estabelecimento/conta/tipo/categoria. Tolerância de um dia e ajuste do último dia do mês. Estornos líquidos reduzem ou removem a ocorrência |
| Artefatos | Nenhum peso foi treinado ou modificado. O ambiente só tinha os idiomas `eng` e `osd`; os exemplos numéricos não demonstram OCR textual em português |

Calibração de limiar, CER/WER, amostra adversarial maior, falsos aceites por layout, análise de manuscritos e comparação PaddleOCR/VLM permanecem pendentes. Não há uso de extratos de clientes para treinamento. A medição temporal e a memória medida do baseline impresso estão no relatório de testes.
