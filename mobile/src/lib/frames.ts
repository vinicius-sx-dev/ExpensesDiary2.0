/**
 * Keeps only "function@file:line:column" from a stack. The message is never read:
 * it may repeat what the person typed.
 */
export function framesOf(stack: unknown): string[] {
  if (typeof stack !== "string") return [];
  const result: string[] = [];
  for (const line of stack.split("\n")) {
    // Only real frames: the message can be any text, even one with numbers.
    if (!/^\s*at |^[\w$.<>]*@.*(?:\.js|bundle|native)/.test(line)) continue;
    const place =
      /(?:^|[/\\(@ ])([^/\\()@\s]*):(\d{1,7}):(\d{1,7})\)?\s*$/.exec(line);
    if (!place) continue;
    const named =
      /^\s*at (?:async )?(?:new )?([\w$.<>]+) \(/.exec(line) ??
      /^([\w$.<>]*)@/.exec(line);
    const name = named?.[1]?.replace(/^[^A-Za-z_$]+/, "").slice(0, 60);
    const file = place[1] === "native" ? "native" : "bundle";
    result.push(`${name || "anonymous"}@${file}:${place[2]}:${place[3]}`);
    if (result.length === 12) break;
  }
  return result;
}
