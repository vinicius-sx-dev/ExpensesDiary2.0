# Notificações

Envio real permanece sob `ADVISOR_PUSH_ENABLED`, desligada por padrão, com token Expo no servidor. O scheduler existente passa a permitir, por preferência separada, lembretes no dia mensal escolhido para a meta, respeitando hora local e período silencioso. A chave de deduplicação identifica meta, titular e mês. O motor reconsulta disponibilidade e prazo antes de enviar. O payload usa texto genérico e uma rota autorizada (Planos ou Dicas). Logout e recuperação de senha revogam sessões e removem registros de aparelhos. Há tickets e conferência de recibos Expo. Entrega ambígua fica sem retry automático.

O config dinâmico Expo agora preserva EAS, plugins, configuração Android e credencial FCM referenciada por variável. Use development build, credenciais de um ambiente autorizado e aparelho; Expo Go e o teste com substituto de transporte não comprovam entrega. Configure APNs/FCM antes de ativar a flag. Execute `python -m app.advisor.notifications` periodicamente, por exemplo a cada 15 minutos.

Limiar de orçamento 80%/100%, notificações de importação, resumo semanal, regras granulares, múltiplos aparelhos por evento e prova de entrega foreground/background/encerrado permanecem pendentes. O fluxo existente usa um aparelho por envio, com política de no máximo dois alertas por semana.
