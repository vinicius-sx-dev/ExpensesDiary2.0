"""Statement structures seen in real exports, rebuilt with invented names and values.

Column names, order, date and sign styles follow published samples of each bank.
Each entry: institution, lines, expected (day, signed cents), balances must be proven.
"""

LAYOUTS = {
    "btg_por_dia": ("BTG", """
Conta corrente
CNPJ                  Razão social                                Banco       Agência     Conta
Extrato - 01/10/2025 - 31/10/2025
Lançamentos
Sexta, 31 de Outubro de 2025                                      Saldo do dia: R$ 8.270,01
Descrição                                                              Débito / Crédito
Pagamento de utilities enviado para DARF/DARF-SIMPLES 0385             -  R$ 330,00
Segunda, 27 de Outubro de 2025                                    Saldo do dia: R$ 8.600,01
Descrição                                                              Débito / Crédito
Pix recebido de Fulano de Tal                                          R$ 600,01
Pix enviado para Mercado Exemplo Ltda                                  -  R$ 100,00
Quinta, 23 de Outubro de 2025                                     Saldo do dia: R$ 8.100,00
""", [("2025-10-31", -33000), ("2025-10-27", 60001), ("2025-10-27", -10000)], True),
    "btg_tabela": ("BTG", """
Razão social                                CNPJ              Banco     Agência     Conta
Período do extrato: 01/09/2025 - 30/09/2025
01. Conta corrente e Aplicações Remunera+
Saldo de abertura em                    Saldo de fechamento em
01/09/2025:                             30/09/2025:
R$ 7.707,18                             R$ 8.206,65
Total de entradas                       R$ 700,47
Outros              56.37%              R$ 0,47
PIX                 43.63%              R$ 700,00
Total de saídas                         R$ 201,00
02. Lançamentos
Data lançamento     Descrição do lançamento          Entradas / Saídas (R$)     Saldo (R$)
30/09/2025          Saldo de fechamento                                         8.206,65
30/09/2025          Valor de Rendimento Remunera+    0,47                       8.206,65
29/09/2025          Pix recebido                     700,00                     8.206,18
28/09/2025          Boleto pago                      -201,00                    7.506,18
""", [("2025-09-30", 47), ("2025-09-29", 70000), ("2025-09-28", -20100)], True),
    "picpay_antigo": ("PICPAY", """
1 de 63
CPF:                Agência:          Conta:
Cliente desde: 18/08/2022
MOVIMENTAÇÕES              18 DE AGOSTO DE 2025 A 31 DE OUTUBRO DE 2025
Data/Hora      Descrição das Movimentações          Valor          Saldo         Saldo Sacável
31/10/2025
19:21:54       Pix Enviado                          - R$ 30,00     R$ 996,87     R$ 996,87
30/10/2025
08:01:10       Compra realizada PADARIA MODELO      - R$ 12,50     R$ 1.026,87   R$ 1.026,87
29/10/2025
10:00:00       Pix Recebido                         R$ 500,00      R$ 1.039,37   R$ 1.039,37
""", [("2025-10-31", -3000), ("2025-10-30", -1250), ("2025-10-29", 50000)], True),
    "picpay_negocios": ("PICPAY", """
CNPJ:
Extrato bancário                                          Emitido em: 09/10/2025 10:47:27
Saldo atual: R$ 7.800,40
Período de exportação: 01/09/2025 até 30/09/2025
Saldo inicial: 01/09/2025        R$ 712,40
Entradas                         R$ 9.300,00
Saídas                           -R$ 623,00
Saldo final: 30/09/2025          R$ 9.389,40
Data          Movimentação                  Tipo de movimento                Valor
30/09/2025                                                                   R$ 9.389,40
30/09/2025    Pix enviado                   Saída                            -R$ 623,00
30/09/2025    Pix recebido                  Entrada                          R$ 4.300,00
30/09/2025    Pix recebido                  Entrada                          R$ 5.000,00
""", [("2025-09-30", -62300), ("2025-09-30", 430000), ("2025-09-30", 500000)], True),
    "inter_ponto_decimal": ("INTER", """
Extrato Conta Corrente PJ
03/11/2025 - 15:51
Nome: Fulano de Tal                   Cnpj:
Saldo Total (bloq + disp):            R$ R$ 29.843,39
Saldo Bloqueado:                      R$ R$ 0,00
Os dados a seguir têm como base 03/11/2025 às 15:51 e estão sujeitos a alterações.
Data Lançamento   Lançamentos                          Valor             Saldo
10/10/2025        PIX ENVIADO INTERNO -                -R$ 1,078.68      R$ 30,856.71
10/10/2025        PAGAMENTO DE TITULO INTER -          -R$ 470.00        R$ 30,386.71
20/10/2025        PIX RECEBIDO INTERNO -               R$ 100.00         R$ 30,486.71
""", [("2025-10-10", -107868), ("2025-10-10", -47000), ("2025-10-20", 10000)], True),
    "inter_por_dia": ("INTER", """
Solicitado em: 19/10/2025 - 10h35
CPF/CNPJ:           , Instituição: Banco Inter, Agência:       , Conta:
Tipo: Conta Corrente, Saldo atual: R$ 13.695,67
Período: 01/09/2025 a 30/09/2025
20 de Setembro de 2025
Transferência recebida                                  R$ 3.310,00
15 de Setembro de 2025
Pagamento de Convênio      SIMPLES NACIONAL             -R$ 166,80
Pix enviado                                             -R$ 1.174,80
""", [("2025-09-20", 331000), ("2025-09-15", -16680), ("2025-09-15", -117480)], None),
    "inter_com_saldo": ("INTER", """
Solicitado em: 12/09/2025 - 15h56
Instituição: Banco Inter
Período: 01/09/2025 a 12/09/2025
Saldo total      Saldo disponível:      Saldo bloqueado:
R$ 2.085,00      R$ 2.085,00            R$ 0,00
5 de Setembro de 2025 Saldo do dia: R$ 220,00            Valor        Saldo por transação
PIX RECEBIDO -                                           R$ 220,00    R$ 220,00
6 de Setembro de 2025 Saldo do dia: R$ 430,00
PIX RECEBIDO -                                           R$ 260,00    R$ 480,00
COMPRA NO DEBITO - Padaria Modelo                        -R$ 50,00    R$ 430,00
""", [("2025-09-05", 22000), ("2025-09-06", 26000), ("2025-09-06", -5000)], True),
    "c6_periodico": ("C6", """
Sistema de Conta Corrente                                             Pág. 1
REL. DE EXTRATO PERIÓDICO
BANCO C6 S.A.          ABERTO          DR: 11/06/2025          DP: 11/06/2025 16:48:36
Data Inicial: 01/05/2025
Data Final: 31/05/2025
DATA         DESCRIÇÃO                        DOC              VALOR    D/C      VALOR
30/04/2025   SALDO DISPONIVEL INICIAL                                             0,90
30/04/2025   SALDO VINCULADO INICIAL                                              0,00
30/04/2025   SALDO BLOQUEADO INICIAL                                              0,00
06/05/2025   PIX RECEBIDO                     000000000000     80,00     C
06/05/2025   SALDO DISPONIVEL                                                    80,90
07/05/2025   EMISSAO DE CDB                   000000000000     80,00     D
07/05/2025   SALDO DISPONIVEL                                                     0,90
09/05/2025   PIX RECEBIDO                     000000000000     10,00     C
09/05/2025   SALDO DISPONIVEL                                                    10,90
""", [("2025-05-06", 8000), ("2025-05-07", -8000), ("2025-05-09", 1000)], True),
    "sicoob": ("SICOOB", """
SICOOB - Sistema de Cooperativas de Crédito do Brasil
Plataforma de Serviços Financeiros do Sicoob - SISBR
01/12/2025               EXTRATO CONTA CORRENTE               10:47:35
COOP.:
CONTA:
DATA          DOCUMENTO      HISTÓRICO                         VALOR
28/10/2025                   SALDO ANTERIOR                    5.622,47C
28/10/2025                   SALDO BLOQUEADO ANTERIOR          0,00*
01/11/2025    129            DÉBITO PACOTE SERVIÇOS            54,85D
                             SALDO DO DIA ===== >              5.567,62C
08/11/2025    19953954       DÉB.TRANSF.CONTAS                 5.500,00D
                             FAV.: Fulano de Tal
                             SALDO DO DIA ===== >              67,62C
""", [("2025-11-01", -5485), ("2025-11-08", -550000)], True),
    "pan_garantida": ("PAN", """
Extrato de Conta Garantida
Período:         de 01/06/2025 a 30/06/2025
A - Saldo anterior R$:                -105.608,68
E - Limite R$:                         153.000,00
F - Valor bloqueado( - ) R$:           136.404,60
Data          Histórico            Documento     Débitos R$     Créditos R$     Saldo R$
04/06/2025    IOF                  9902376       134,07                         -105.742,75
04/06/2025    IOF ADICIONAL        9900410       3,27                           -105.746,02
04/06/2025    CRED. PAGTO SERV.    CE803         14,08                          -105.731,94
""".replace("CE803         14,08 ", "CE803                        14,08 "),
        [("2025-06-04", -13407), ("2025-06-04", -327), ("2025-06-04", 1408)], True),
    "pan_simples": ("PAN", """
BANCO PAN S/A
Extrato de C/C para Simples Conferência
Período de: 01/01/2025 à 08/08/2025          Dt.Vencto:07/04/2026
Saldo Anterior:     -106.717,17
Data de Lançto     Documento     Histórico                              Débito       Crédito        Saldo
03/01/2025                       02376 IOF                              135,84
                                 00410 IOF ADICIONAL                    0,31
                                 SALDO                                                              -106.853,32
08/01/2025                       02372 Encargos Remuneratórios          762,08
                                 00328 CRED. PAGTO SERV. PRESTADOS                   98,52
                                 SALDO                                                              -107.516,88
""", [("2025-01-03", -13584), ("2025-01-03", -31), ("2025-01-08", -76208), ("2025-01-08", 9852)], True),
    "stone": ("STONE", """
Extrato de conta corrente
Emitido no dia 25 de Outubro de 2025 às 16:19:13
Titular                                  Instituição   Stone Instituição de Pagamento S.A.
Período 01/07/2025 até 30/09/2025
DATA          TIPO        LANÇAMENTO               VALOR (R$)     SALDO (R$)     CONTRAPARTE
29/09/2025    Débito      Transferência            216,84         0,00           Fulano de Tal
29/09/2025    Crédito     Stone Pagamentos S.A.    47,79          216,84
28/09/2025    Crédito     Stone Pagamentos S.A.    169,05         169,05
27/09/2025    Débito      Pagamento                1.667,54       0,00
27/09/2025    Crédito     Stone Pagamentos S.A.    158,00         1.667,54
""", [("2025-09-29", -21684), ("2025-09-29", 4779), ("2025-09-28", 16905), ("2025-09-27", -166754), ("2025-09-27", 15800)], True),
    "infinitepay": ("INFINITEPAY", """
Relatório de movimentações
Período de 22 de novembro de 2024 a 22 de novembro de 2025
Data            Tipo de transação       Detalhe                Moeda     Valor
21/11/2025      Boleto bancário         Pagamento realizado    R$        -89,32
21/11/2025      Pix                                            R$        -1600,00
20/11/2025      Depósito de vendas      Depósito InfinitePay   R$        +1707,98
""", [("2025-11-21", -8932), ("2025-11-21", -160000), ("2025-11-20", 170798)], None),
    "banrisul": ("BANRISUL", """
26/12/25, 15:47                       Impressão - Banrisul
B A N R I S U L
AGENCIA:
CONTA..:
PERIODO: AGOSTO/2025
-----------------------     PARA SIMPLES CONFERENCIA     -----------------------
DIA HISTORICO                                      DOCUMENTO         V A L O R
----------------------- MOVIMENTOS DA CONTA CORRENTE -----------------------
    SALDO ANT EM 27/07/2025                                            78,51
++  MOVIMENTOS AGO/2025
01  PIX RECEBIDO                                   000000             100,00
    CEEE                                                               25,14-
    SALDO NA DATA                                                     153,37
05  COMPRA BANRICOMPRAS PADARIA MODELO             000000              53,37-
    SALDO NA DATA                                                     100,00
""", [("2025-08-01", 10000), ("2025-08-01", -2514), ("2025-08-05", -5337)], True),
    "itau_mes_curto": ("ITAU", """
Saldo resumido
descrição                                         saldo (R$)
saldo em conta corrente                           101.928,75
LIMITE (SUJ. A ENCARGOS)                          10.000,00
total para saque                                  111.928,75
Extrato conta corrente / Lançamentos
período: 01/01/2025 até 31/01/2025
data        lançamentos                   ag/origem      valor (R$)      saldo (R$)
04 / jan    SALDO INICIAL                                10,00
04 / jan    PIX RECEBIDO LOJA             9935           516,72
05 / jan    PAGAMENTO BOLETO              9935           -339,66
05 / jan    SALDO DO DIA                                                 187,06
""", [("2025-01-04", 51672), ("2025-01-05", -33966)], True),
    "itau_30_horas": ("ITAU", """
Nome:                                 Agência/Conta:
Data: 25/08/2025                      Horário: 10:12:31
Extrato de 01/07/2025 até 25/08/2025
Data        Lançamento                 Ag./Origem     Valor (R$)      Saldo (R$)
30/06       SALDO ANTERIOR                                            -2.866,74
03/07       SISPAG FORNECEDORES        9327           -160,00
03/07       SISPAG      00000000       5605           14.600,00
03/07       SDO CTA/APL AUTOMATICAS                                   11.573,26
04/07       IOF                                       -100,21
04/07       PIX TRANSF                 9132           148,00
04/07       SDO CTA/APL AUTOMATICAS                                   11.621,05
""", [("2025-07-03", -16000), ("2025-07-03", 1460000), ("2025-07-04", -10021), ("2025-07-04", 14800)], True),
    "nubank_pdf": ("NUBANK", """
CNPJ             Agência      Conta
01 DE JULHO DE 2025 a 31 DE JULHO DE 2025                       VALORES EM R$
Saldo final do período             Saldo inicial                 1.893,48
R$ 3.723,70                        Total de entradas             +1.944,10
                                   Total de saídas               -113,88
                                   Saldo final do período        3.723,70
Movimentações
03 JUL 2025    Total de saídas                                   - 107,88
               Pagamento de boleto efetuado                      107,88
               Saldo do dia                                      1.785,60
04 JUL 2025    Total de entradas                                 + 1.944,10
               Pagamento Recebido                                1.619,10
               Pagamento Recebido                                325,00
               Total de saídas                                   - 6,00
               Tarifa                                            3,00
               Tarifa                                            3,00
               Saldo do dia                                      3.723,70
""", [("2025-07-03", -10788), ("2025-07-04", 161910), ("2025-07-04", 32500), ("2025-07-04", -300), ("2025-07-04", -300)], True),
    "mercado_pago_pdf": ("MERCADO_PAGO", """
EXTRATO DE CONTA
CPF/CNPJ:              Agência:1  Conta:
Período:01-09-2025 a 30-09-2025
Saldo inicial: R$ 1.572,21        Entradas: R$ 100,00          Saldo final: R$ 1.531,24
Saidas: R$ -140,97
DETALHE DOS MOVIMENTOS
Data          Descrição                              ID da operação     Valor          Saldo
01-09-2025    Pagamento Panificadora Prim            1234567            R$ -12,96      R$ 1.559,25
              Compra de Papel Fotográfico Adesivo
01-09-2025    130g A4 Glossy Masterprint 100 Fls     1234568            R$ -128,01     R$ 1.431,24
              Mercado Liv...
02-09-2025    Transferência Pix recebida Fulano      1234569            R$ 100,00      R$ 1.531,24
""", [("2025-09-01", -1296), ("2025-09-01", -12801), ("2025-09-02", 10000)], True),
    "mercado_pago_total_dia": ("MERCADO_PAGO", """
Extrato Mercado Pago do período de 01/09/2025 a 31/12/2025
Saldo Inicial (R$): R$ 8.255,69
Data          Lançamento                         Documento        Crédito (R$)    Débito (R$)    Saldo (R$)
01/09/2025    Transferencia Pix recebida Fulano  PIX              R$ 400,00
              Total do dia                                        R$ 400,00                      R$ 8.655,69
03/09/2025    Transferencia Pix recebida Fulano  PIX              R$ 50,00
03/09/2025    Pagamento conta de luz             PIX                              R$ 10,00
              Total do dia                                        R$ 50,00        R$ 10,00       R$ 8.695,69
""", [("2025-09-01", 40000), ("2025-09-03", 5000), ("2025-09-03", -1000)], True),
    "santander": ("SANTANDER", """
Internet Banking Empresarial
Agência:       Conta:
Conta Corrente  >  Extrato  >
Opção de Pesquisa: Todos
Períodos: 22/06/2025 a 28/06/2025                    Data/Hora: 28/06/2025 às 15h38
Saldo disponível para uso: R$70.211,91
Data          Histórico                                   Documento     Valor (R$)     Saldo (R$)
22/06/2025    SALDO ANTERIOR                                                           0,00
22/06/2025    TRANSF VALOR P/ CONTA                                     -12.927,86
22/06/2025    DEBITO VISA ELECTRON BRASIL 22/06 GREEN FRUIT             -12,98
22/06/2025    RESGATE CONTAMAX AUTOMATICO                               12.940,84      0,00
23/06/2025    PAGAMENTO DARF EM CANAIS INTERNET                         -1.494,36      -1.494,36
""", [("2025-06-22", -1292786), ("2025-06-22", -1298), ("2025-06-23", -149436)], True),
    "bradesco": ("BRADESCO", """
Extrato Mensal / Por Período
Data da operação: 10/11/2025 - 09h43
Agência | Conta          Total Disponível (R$)          Total (R$)
                         8.801,45                       8.801,45
Extrato de: Ag:       | CC:             | Entre 01/10/2025 e 31/10/2025
Data          Lançamento               Dcto.       Crédito (R$)     Débito (R$)     Saldo (R$)
30/09/2025    SALDO ANTERIOR                                                        1,00
03/10/2025    TRANSFERENCIA PIX        1025169     25.000,00                        25.001,00
              CARTAO VISA ELECTRON     653659                       -100,00         24.901,00
              APLIC.INVEST FACIL       3364750                      -18.550,00      6.351,00
              TRANSFERENCIA PIX        913515                       -1.700,00       4.651,00
""", [("2025-10-03", 2500000), ("2025-10-03", -10000), ("2025-10-03", -170000)], True),
    "bradesco_duas_linhas": ("BRADESCO", """
Bradesco Celular
Data: 14/08/2025 - 15h19
Extrato de: Agência:      | Conta:         | Movimentações entre: 01/07/2025 e 31/07/2025
Data          Histórico                     Docto.     Crédito (R$)    Débito (R$)    Saldo (R$)
30/06/2025    SALDO ANTERIOR                                                          6,48
              TRANSFERENCIA PIX
03/07/2025    REM: Fulano de Tal   03/07    1234567    150,00                         156,48
              COMPRA ELO DEBITO VISTA
              PADARIA MODELO                1234568                    -7,53          148,95
              COMPRA ELO DEBITO VISTA
              MERCADO MODELO                1234569                    -20,00         128,95
""", [("2025-07-03", 15000), ("2025-07-03", -753), ("2025-07-03", -2000)], True),
}


def lines_of(name):
    return [line for line in LAYOUTS[name][1].splitlines() if line.strip()]
