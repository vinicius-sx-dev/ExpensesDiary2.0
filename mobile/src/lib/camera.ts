import { File } from "expo-file-system";
import { ImageManipulator, SaveFormat } from "expo-image-manipulator";
import * as ImagePicker from "expo-image-picker";
import { Platform } from "react-native";
import { stepOutside } from "./lock";

const MAX_SIDE = 2200;

/** Opens the camera and returns a JPEG small enough for the reader, or null if cancelled. */
export async function photographReceipt(): Promise<Uint8Array<ArrayBuffer> | null> {
  if (Platform.OS !== "web") {
    const permission = await ImagePicker.requestCameraPermissionsAsync();
    if (!permission.granted)
      throw new Error(
        "Permita o uso da câmera nas configurações do aparelho ou envie uma foto já salva.",
      );
  }
  const shot = await stepOutside(() =>
    ImagePicker.launchCameraAsync({
      mediaTypes: ["images"],
      quality: 1,
      exif: false,
    }),
  );
  const photo = shot.canceled ? null : shot.assets[0];
  if (!photo) return null;
  const context = ImageManipulator.manipulate(photo.uri);
  if (Math.max(photo.width, photo.height) > MAX_SIDE)
    context.resize(
      photo.width > photo.height ? { width: MAX_SIDE } : { height: MAX_SIDE },
    );
  // Saving again also removes location and other metadata from the photo.
  const image = await (
    await context.renderAsync()
  ).saveAsync({ format: SaveFormat.JPEG, compress: 0.85 });
  if (Platform.OS === "web") {
    const blob = await (await fetch(image.uri)).arrayBuffer();
    return new Uint8Array(blob);
  }
  const copies = [photo.uri, image.uri].map((uri) => new File(uri));
  try {
    return await copies[1]!.bytes();
  } finally {
    for (const copy of copies) {
      try {
        if (copy.exists) copy.delete();
      } catch {
        /* The system may have already cleaned its cache. */
      }
    }
  }
}
