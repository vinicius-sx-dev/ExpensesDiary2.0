# Regras financeiras

- Receita, despesa, estorno de compra, transferência e reserva têm efeitos distintos. Saldo inicial afeta o saldo registrado. Aporte e resgate alteram a reserva e a disponibilidade, preservando o total registrado. Estorno de compra reduz consumo no período do crédito.
- Um resgate tem valor em centavos estritamente positivo, dono, meta, data e identificador idempotente. O serviço verifica a sequência de dias afetados sob lock de carteira. Uma exclusão de aporte não pode invalidar resgate registrado. O saldo de resgate volta à carteira padrão.
- Revisão de conta exige versão atual e chave de operação. A trilha de auditoria cifra estados anterior e posterior. Abertura editada não pode deteriorar a cobertura de aportes passados. Arquivamento preserva saldo e histórico. Movimentos novos exigem conta ativa.
- Duas pontas documentadas de uma transferência podem apontar para o mesmo movimento. Cada ponta tem um recibo único. A sugestão exige lado compatível, conta, valor e uma janela de três dias. O titular escolhe o vínculo ou confirma que a transação parecida é outra. A confirmação grava vínculo e recibo juntos. A rotina não une registros automaticamente.
- A análise personalizada compara a janela solicitada a outra com o mesmo número de dias. Os totais oficiais são calculados no servidor. Consumo líquido negativo por estorno tardio é possível.
- A projeção usa datas mensais reais entre o dia de consulta e o prazo. O valor mensal necessário arredonda para cima em centavos. Sem aporte planejado não há data finita. Metas sem alvo ou prazo ficam em planejamento e podem acumular reserva real.
- Limites de resgate, limites de estorno e datas não inferidas continuam aplicados. Déficit de saldo por histórico incompleto não bloqueia o registro de despesa comum.

Pendentes: cobertura de layouts adicionais para faturas, correção auditável de transferências e estornos já gravados, conta financiadora por aporte/resgate, subcategorias pessoais e taxonomias editáveis.
