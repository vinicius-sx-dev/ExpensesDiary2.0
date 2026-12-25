import { Platform } from "react-native";
import * as Crypto from "expo-crypto";
import { Directory, File, Paths } from "expo-file-system";
import * as Sharing from "expo-sharing";
import { stepOutside } from "./lock";

export type ExportFile = { filename: string; mime: string; content: string };
export type ArchivePage = {
  section: string;
  items: unknown[];
  next_cursor: string | null;
};

export async function saveExport(data: ExportFile) {
  if (Platform.OS === "web") {
    const url = URL.createObjectURL(
      new Blob([data.content], { type: data.mime }),
    );
    const link = document.createElement("a");
    link.href = url;
    link.download = data.filename;
    link.click();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
    return;
  }
  if (!(await Sharing.isAvailableAsync()))
    throw new Error("Compartilhamento indisponível neste aparelho.");
  const folder = new Directory(Paths.cache, "exports-" + Crypto.randomUUID());
  folder.create();
  try {
    const file = new File(folder, data.filename);
    file.create();
    file.write(data.content);
    await stepOutside(() =>
      Sharing.shareAsync(file.uri, { mimeType: data.mime }),
    );
  } finally {
    folder.delete();
  }
}

/** Reads every page of a complete copy and hands over one file. */
export async function saveArchive(
  read: (cursor: string | null) => Promise<ArchivePage>,
  filename: string,
) {
  const data: Record<string, unknown[]> = {};
  let cursor: string | null = null;
  do {
    const page: ArchivePage = await read(cursor);
    (data[page.section] ??= []).push(...page.items);
    cursor = page.next_cursor;
  } while (cursor);
  await saveExport({
    filename,
    mime: "application/json",
    content: JSON.stringify(data),
  });
}
