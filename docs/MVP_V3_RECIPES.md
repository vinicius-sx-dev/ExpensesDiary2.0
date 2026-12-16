# Receitas e preços

O acervo V1 contém 60 receitas originais em nove tipos, com porções, tempo, ingredientes, preparo e ingredientes que exigem atenção para alergias. A consulta `GET /advisor/recipes` aceita filtro por tipo. A coleção e seus textos fazem parte da licença MIT do repositório. As temperaturas para carnes moídas e aves foram conferidas na orientação de [segurança alimentar do USDA](https://ask.fsis.usda.gov/article/What-is-a-safe-internal-temperature-for-cooking-meat-and-poultry).

O catálogo local mantém o custo por porção nulo. Não havia amostra licenciada e rastreável de 40 preços para compor o seed. A simulação anterior de duas receitas conserva o feed opcional verificável, que exige fonte, embalagem, validade, localidade e amostragem. Ela separa custo consumido e desembolso por embalagem, com arredondamento conservador em centavos. No teste sem preço verificável, o app mostra a alternativa sem estimativa de economia.

Ficam pendentes preço de referência do acervo, expansão do cálculo por ingredientes do novo catálogo, seleção automática por estabelecimento e preferências persistidas de tipo de substituição. A disponibilidade de preços depende de fonte verificável.
