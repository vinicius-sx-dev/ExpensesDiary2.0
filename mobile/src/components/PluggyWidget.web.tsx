import { useEffect, useRef } from "react";
import type { WidgetProps } from "./PluggyWidget";

export function PluggyWidget(props: WidgetProps) {
  const latest = useRef(props);
  latest.current = props;
  const { token, sandbox, updateItem } = props;
  useEffect(() => {
    let live = true;
    let close: (() => unknown) | undefined;
    void import("pluggy-connect-sdk")
      .then(async ({ PluggyConnect }) => {
        if (!live) return;
        const widget = new PluggyConnect({
          connectToken: token,
          includeSandbox: sandbox,
          ...(updateItem ? { updateItem } : {}),
          onSuccess: ({ item }: { item: { id: string } }) =>
            latest.current.onSuccess(item.id),
          onError: () =>
            latest.current.onError(
              "O banco não concluiu a conexão. Tente novamente.",
            ),
          onClose: () => latest.current.onClose(),
        });
        close = () => widget.destroy();
        await widget.init();
      })
      .catch(() =>
        latest.current.onError("Não foi possível abrir a conexão bancária."),
      );
    return () => {
      live = false;
      void close?.();
    };
  }, [token, sandbox, updateItem]);
  return null;
}
