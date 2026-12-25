import React, { useEffect } from "react";
import { Modal } from "react-native";
import { SafeAreaView } from "react-native-safe-area-context";
import { PluggyConnect } from "react-native-pluggy-connect";
import { holdForBank } from "../lib/lock";
import { colors } from "./ui";

export type WidgetProps = {
  token: string;
  sandbox: boolean;
  updateItem?: string;
  onSuccess: (itemId: string) => void;
  onClose: () => void;
  onError: (message: string) => void;
};

export function PluggyWidget({
  token,
  sandbox,
  updateItem,
  onSuccess,
  onClose,
  onError,
}: WidgetProps) {
  useEffect(holdForBank, []);
  return (
    <Modal animationType="slide" onRequestClose={onClose}>
      <SafeAreaView style={{ flex: 1, backgroundColor: colors.surface }}>
        <PluggyConnect
          connectToken={token}
          includeSandbox={sandbox}
          {...(updateItem ? { updateItem } : {})}
          onSuccess={({ item }) => onSuccess(item.id)}
          onError={() =>
            onError("O banco não concluiu a conexão. Tente novamente.")
          }
          onClose={onClose}
        />
      </SafeAreaView>
    </Modal>
  );
}
