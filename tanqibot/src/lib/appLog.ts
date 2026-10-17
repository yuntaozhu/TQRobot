/** Persist debug lines to Pad C:\\course\\logs (Electron) or console. */

export async function appLog(tag: string, message: string, extra?: unknown): Promise<void> {
  const text = extra === undefined ? message : `${message} ${safeJson(extra)}`;
  try {
    if (window.tanqi?.appendLog) {
      await window.tanqi.appendLog({ tag, message: text });
      return;
    }
  } catch {
    /* fall through */
  }
  // eslint-disable-next-line no-console
  console.log(`[${tag}] ${text}`);
}

function safeJson(v: unknown): string {
  try {
    return JSON.stringify(v);
  } catch {
    return String(v);
  }
}
