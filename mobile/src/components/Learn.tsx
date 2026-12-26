import React, { useState } from "react";
import { Linking, Text, View } from "react-native";
import { useCached } from "../lib/cache";
import { day } from "../lib/family";
import { Icon } from "./Icon";
import { Tap } from "./Tap";
import { Button, Card, Placeholder, Sheet, colors, styles } from "./ui";

type Lesson = {
  id: string;
  title: string;
  text: string;
  action: string;
  source: string;
};
type News = {
  source: string;
  results: {
    title: string;
    url: string;
    section: string;
    published_at: number;
  }[];
};

/** One short idea per day. */
export function DailyLesson() {
  const { data } = useCached<Lesson>("/lessons/today", 3_600_000);
  if (!data?.title) return null;
  return (
    <Card color={colors.meadow}>
      <Text style={styles.muted}>Ensinamento de hoje</Text>
      <Text accessibilityRole="header" style={styles.h2}>
        {data.title}
      </Text>
      <Text style={styles.body}>{data.text}</Text>
      {data.action ? (
        <Text style={[styles.body, { fontWeight: "600" }]}>{data.action}</Text>
      ) : null}
      {data.source ? (
        <Text style={styles.muted}>Fonte: {data.source}</Text>
      ) : null}
    </Card>
  );
}

function Headlines({ onClose }: { onClose: () => void }) {
  const { data, error, reload } = useCached<News>("/news", 1_800_000);
  return (
    <Sheet title="Notícias de economia" onClose={onClose}>
      {data?.results.length ? (
        <>
          <Text style={styles.muted}>
            Da {data.source}, agência pública de notícias. Toque para ler a
            matéria no site.
          </Text>
          {data.results.map((item) => (
            <Tap
              key={item.url}
              accessibilityRole="link"
              accessibilityLabel={`${item.title}. ${data.source}, ${day(item.published_at)}`}
              onPress={() => {
                if (item.url.startsWith("https://"))
                  void Linking.openURL(item.url);
              }}
              sink={0.985}
              style={{
                gap: 6,
                paddingVertical: 14,
                borderBottomWidth: 1,
                borderBottomColor: colors.track,
              }}
            >
              <Text style={[styles.body, { fontWeight: "700" }]}>
                {item.title}
              </Text>
              <Text style={styles.muted}>
                {data.source}, {day(item.published_at)}
              </Text>
            </Tap>
          ))}
        </>
      ) : data || error ? (
        <>
          <Text style={styles.body}>
            {error ?? "Nenhuma notícia nos últimos dias. Volte mais tarde."}
          </Text>
          <Button
            label="Tentar de novo"
            icon="undo"
            secondary
            onPress={() => void reload()}
          />
        </>
      ) : (
        <Placeholder lines={1} />
      )}
    </Sheet>
  );
}

/** A quiet line at the end of the screen. The list is only loaded when opened. */
export function NewsEntry() {
  const [open, setOpen] = useState(false);
  return (
    <View>
      <Tap
        accessibilityRole="button"
        accessibilityLabel="Notícias de economia"
        onPress={() => setOpen(true)}
        style={{
          flexDirection: "row",
          alignItems: "center",
          gap: 10,
          minHeight: 48,
        }}
      >
        <Text style={[styles.body, { flex: 1, color: colors.muted }]}>
          Notícias de economia
        </Text>
        <Icon name="right" size={18} color={colors.muted} />
      </Tap>
      {open ? <Headlines onClose={() => setOpen(false)} /> : null}
    </View>
  );
}
