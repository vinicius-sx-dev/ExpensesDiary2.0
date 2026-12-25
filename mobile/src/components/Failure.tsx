import React from "react";
import { Text, View } from "react-native";
import { reportFailure } from "../lib/crash";
import { Button, colors, styles } from "./ui";

/** A broken screen explains itself instead of closing the app. */
export class Failure extends React.Component<
  { children: React.ReactNode },
  { broken: boolean }
> {
  state = { broken: false };
  static getDerivedStateFromError() {
    return { broken: true };
  }
  componentDidCatch(error: Error) {
    reportFailure(error);
  }
  render() {
    if (!this.state.broken) return this.props.children;
    return (
      <View
        accessibilityRole="alert"
        style={{
          flex: 1,
          justifyContent: "center",
          padding: 24,
          gap: 16,
          backgroundColor: colors.paper,
        }}
      >
        <Text style={styles.title}>Esta tela falhou</Text>
        <Text style={styles.body}>
          Seus dados estão salvos. Avisamos nossa equipe onde o código falhou,
          sem enviar nenhuma informação sua.
        </Text>
        <Button
          label="Abrir de novo"
          icon="undo"
          onPress={() => this.setState({ broken: false })}
        />
      </View>
    );
  }
}
