import type { ComponentRef, RefObject } from "react";
import { Platform, type View } from "react-native";
import { captureRef } from "react-native-view-shot";
import { stepOutside } from "./lock";
import { isVeiled } from "./types";

/** Saves exactly what is on screen as a PNG. */
export async function exportPng(
  target: RefObject<ComponentRef<typeof View> | null>,
  name: string,
) {
  if (isVeiled())
    throw new Error("Mostre os valores antes de salvar a imagem.");
  const filename = `${name}.png`;
  if (Platform.OS === "web") {
    const uri = await captureRef(target, { format: "png", result: "data-uri" });
    const link = document.createElement("a");
    link.href = uri;
    link.download = filename;
    link.click();
    return;
  }
  const [{ File, Paths }, sharing] = await Promise.all([
    import("expo-file-system"),
    import("expo-sharing"),
  ]);
  const uri = await captureRef(target, { format: "png", result: "tmpfile" });
  const image = new File(Paths.cache, filename);
  try {
    if (image.exists) image.delete();
    new File(uri).move(image);
    if (!(await sharing.isAvailableAsync()))
      throw new Error("Este aparelho não permite compartilhar a imagem.");
    await stepOutside(() =>
      sharing.shareAsync(image.uri, {
        mimeType: "image/png",
        UTI: "public.png",
        dialogTitle: "Salvar relatório em imagem",
      }),
    );
  } finally {
    if (image.exists) image.delete();
  }
}
