import React, { useEffect, useState } from "react";
import { Text } from "react-native";
import { api } from "../lib/api";
import { Photo } from "./Photo";
import { Button, Card, Choices, ErrorBox, Sheet, styles } from "./ui";

type Recipe = {
  id: string;
  name: string;
  kind: string;
  portions: number;
  minutes: number;
  allergens: string[];
  ingredients: { name: string; quantity: number; unit: string }[];
  steps: string;
};

const categories = [
  { id: "sandwich", label: "Sanduíches" },
  { id: "burger", label: "Hambúrgueres" },
  { id: "snack", label: "Lanches" },
  { id: "baked", label: "Assados" },
  { id: "breakfast", label: "Café da manhã" },
  { id: "drink", label: "Bebidas" },
  { id: "quick", label: "Refeições rápidas" },
  { id: "lunchbox", label: "Marmitas" },
  { id: "dessert", label: "Sobremesas" },
];

function Recipes({ close }: { close: () => void }) {
  const [kind, setKind] = useState("sandwich");
  const [items, setItems] = useState<Recipe[] | null>(null);
  const [selected, setSelected] = useState<Recipe | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [retry, setRetry] = useState(0);

  useEffect(() => {
    let live = true;
    api<{ results: Recipe[] }>("/advisor/recipes")
      .then((data) => {
        if (live) setItems(data.results);
      })
      .catch((cause) => {
        if (live) setError((cause as Error).message);
      });
    return () => {
      live = false;
    };
  }, [retry]);

  return (
    <Sheet
      title={selected?.name ?? "Receitas para preparar em casa"}
      onClose={close}
    >
      {selected ? (
        <>
          <Button
            label="Voltar para receitas"
            secondary
            onPress={() => setSelected(null)}
          />
          <Text style={styles.body}>
            {selected.portions} porções · {selected.minutes} min de preparo
          </Text>
          {selected.ingredients.map((ingredient) => (
            <Text key={ingredient.name} style={styles.body}>
              {ingredient.quantity} {ingredient.unit} · {ingredient.name}
            </Text>
          ))}
          <Text style={styles.h2}>Preparo</Text>
          <Text style={styles.body}>{selected.steps}</Text>
          {selected.allergens.length > 0 ? (
            <Text style={styles.muted}>
              Ingredientes a conferir: {selected.allergens.join(", ")}.
            </Text>
          ) : null}
          <Text style={styles.muted}>
            Confira ingredientes, rótulos e risco de contato cruzado conforme
            suas restrições.
          </Text>
        </>
      ) : (
        <>
          <Text style={styles.muted}>
            O acervo ainda não tem preços de referência. Escolha pelo tipo de
            preparo.
          </Text>
          <Choices items={categories} value={kind} onChange={setKind} />
          <ErrorBox message={error} />
          {error ? (
            <Button
              label="Tentar novamente"
              secondary
              onPress={() => {
                setError(null);
                setRetry(retry + 1);
              }}
            />
          ) : null}
          {!items && !error ? (
            <Text accessibilityRole="alert" style={styles.muted}>
              Carregando receitas…
            </Text>
          ) : null}
          {items
            ?.filter((item) => item.kind === kind)
            .map((item) => (
              <Button
                key={item.id}
                label={item.name}
                secondary
                onPress={() => setSelected(item)}
              />
            ))}
        </>
      )}
    </Sheet>
  );
}

export function RecipeCatalog() {
  const [open, setOpen] = useState(false);
  return (
    <Card>
      <Text style={styles.h2}>Receitas</Text>
      <Button
        label="Explorar receitas"
        secondary
        onPress={() => setOpen(true)}
      />
      <Photo name="produce" height={120} radius={14} />
      {open ? <Recipes close={() => setOpen(false)} /> : null}
    </Card>
  );
}
