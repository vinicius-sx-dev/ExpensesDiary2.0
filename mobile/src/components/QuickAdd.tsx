import React, { useState } from "react";
import { useFinance } from "../stores/finance";
import { Goal } from "../lib/types";
import { AccountManager } from "./AccountManager";
import { ContributionForm, EntryForm } from "./FinanceForms";
import { Button, Sheet } from "./ui";

/** Everything that can be recorded, from any screen, in at most two touches. */
export function QuickAdd({
  onClose,
  onPlans,
  onPhotograph,
}: {
  onClose: () => void;
  onPlans: () => void;
  onPhotograph: () => void;
}) {
  const goals = useFinance((s) => s.goals);
  const [kind, setKind] = useState<
    "expense" | "income" | "reserve" | "transfer" | null
  >(null);
  const [goal, setGoal] = useState<Goal | null>(null);
  if (goal) return <ContributionForm goal={goal} onClose={onClose} />;
  if (kind === "expense" || kind === "income")
    return <EntryForm initialKind={kind} onClose={onClose} />;
  if (kind === "transfer")
    return (
      <Sheet title="Transferir entre contas" onClose={onClose}>
        <AccountManager quickTransfer onComplete={onClose} />
      </Sheet>
    );
  if (kind === "reserve")
    return (
      <Sheet title="Guardar dinheiro" onClose={onClose}>
        {goals.map((item) => (
          <Button
            key={item.id}
            label={item.title}
            icon="plans"
            onPress={() => setGoal(item)}
          />
        ))}
        {!goals.length ? (
          <Button
            label="Criar objetivo em Planos"
            onPress={() => {
              onClose();
              onPlans();
            }}
          />
        ) : null}
      </Sheet>
    );
  return (
    <Sheet title="O que você quer registrar?" onClose={onClose}>
      <Button label="Gasto" icon="expense" onPress={() => setKind("expense")} />
      <Button label="Entrada" icon="income" onPress={() => setKind("income")} />
      <Button
        label="Fotografar nota"
        icon="camera"
        secondary
        onPress={() => {
          onClose();
          onPhotograph();
        }}
      />
      <Button
        label="Guardar dinheiro"
        icon="saving"
        secondary
        onPress={() => setKind("reserve")}
      />
      <Button
        label="Transferir"
        icon="transfer"
        secondary
        onPress={() => setKind("transfer")}
      />
    </Sheet>
  );
}
