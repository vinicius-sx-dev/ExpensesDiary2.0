# Contas de 12 a 17 anos

**Estado: pronto no código e desligado.** `MINORS_ENABLED=true` só funciona com o contrato do Serpro. Ligue depois da revisão por advogado.

## Como funciona

1. A pessoa informa a data de nascimento no cadastro. Menores de 12 são recusados.
2. De 12 a 17, informa também o e-mail do responsável. A conta é criada, mas **não abre nenhuma tela financeira**.
3. O responsável entra na Caderneta com o e-mail convidado (senha e código) e abre Configurações, Família.
4. Informa nome completo, CPF e relação, declara ser responsável legal e aceita o uso dos dados.
5. O servidor confere CPF, nome e nascimento na base oficial (Serpro, Consulta CPF). Só então libera a conta.

Sem autorização, a conta é apagada em 7 dias. Com a autorização retirada, para na hora e é apagada em 30 dias.

| Quem | Vê ou faz |
| --- | --- |
| Responsável | Totais do mês, saldo registrado e progresso dos objetivos. Pausa, libera ou retira a conexão com banco, baixa cópia, apaga a conta |
| Menor | Quem acompanha, o que essa pessoa vê e cada ação feita. Sempre pode sair, copiar e apagar os próprios dados |
| Ninguém antes dos 18 | Plano pago, comparação de empréstimos, leitura de extratos e comentários por IA |

O vínculo termina sozinho nos 18 anos. Os bloqueios valem no servidor, não só na tela.

## Base legal usada no desenho

| Regra | O que exige | O que fazemos |
| --- | --- | --- |
| [ECA Digital, Lei 15.211/2025](https://www.planalto.gov.br/ccivil_03/_ato2023-2026/2025/lei/L15211.htm), em vigor desde 17/03/2026 | Proteção por padrão, supervisão dos pais e vínculo da conta de até 16 anos ao responsável (art. 24, no capítulo de redes sociais) | Vínculo obrigatório até os 17, controles do responsável e opções restritas de fábrica |
| [LGPD, art. 14](https://www.planalto.gov.br/ccivil_03/_ato2015-2018/2018/lei/l13709.htm) | Melhor interesse; consentimento específico de um dos pais para crianças (menores de 12) | Não aceitamos menores de 12. Pedimos o consentimento também para adolescentes |
| Guia da ANPD de aferição de idade, 09/12/2026 | Data digitada, sozinha, é autodeclaração; em divergência vale o sinal mais protetor; coletar o mínimo | Usamos o sinal de idade da loja quando existe. Se ele indica menos de 18 e a data diz adulto, o cadastro para |

A ANPD informou período de adaptação até 17/03/2027 e fiscalização a partir de 18/03/2027.

## O que o CPF prova, e o que não prova

A consulta confirma que **CPF, nome e nascimento são da mesma pessoa adulta**. Ela não prova parentesco nem guarda. Isso fica na declaração do responsável, com data e versão do texto. O advogado precisa dizer se isso basta para este app ou se é preciso pedir documento.

## Dados guardados

- Data de nascimento: criptografada.
- CPF: **nunca é gravado nem registrado em log**. Fica só um código irreversível, feito com segredo do servidor, a data e o método da consulta.
- E-mail do responsável: criptografado, e apagado quando o pedido é aceito ou recusado.
- Idade informada pela loja: só o limite superior.

## Antes de ligar: os termos do Gemini

Os [termos da API do Gemini](https://ai.google.dev/gemini-api/terms) proíbem o uso em apps dirigidos a menores de 18 anos ou que eles provavelmente acessem. Bloquear a IA na conta do menor pode não bastar, porque a regra fala do app. Resolva com o advogado ou deixe `GEMINI_API_KEY` vazia quando `MINORS_ENABLED=true`, e confira também os termos da Groq.

## Para ligar

1. Abra ou use um CNPJ e emita o e-CNPJ.
2. Contrate a [Consulta CPF do Serpro](https://www.gov.br/pt-br/servicos/obter-solucao-de-consulta-de-dados-de-cadastro-de-pessoa-fisica-cpf). É paga por consulta.
3. Preencha `SERPRO_CONSUMER_KEY` e `SERPRO_CONSUMER_SECRET` no servidor.
4. Teste com o seu próprio CPF: `python -m app.cpf`. **O endereço final da consulta ainda não foi testado com uma chave real.** Se falhar, compare `app/cpf.py` com a documentação do contrato.
5. Leve ao advogado: este arquivo, `docs/legal` e a [página da ANPD](https://www.gov.br/anpd).
6. Peça ao advogado o relatório de impacto (RIPD). Ele é recomendado para dados de adolescentes.
7. Na Apple, ative a permissão "Declared Age Range" no identificador do app. No Google Play, revise "Público-alvo e conteúdo".
8. Coloque `MINORS_ENABLED=true`.
