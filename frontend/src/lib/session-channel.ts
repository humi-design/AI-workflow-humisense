const CHANNEL_NAME = "humisense-session";

type SessionMessage = { type: "logout" };

function channel(): BroadcastChannel | null {
  if (typeof window === "undefined" || typeof BroadcastChannel === "undefined") {
    return null;
  }
  return new BroadcastChannel(CHANNEL_NAME);
}

/** Notify other tabs that the session ended. Tokens are never broadcast. */
export function publishLogout(): void {
  const bus = channel();
  if (!bus) return;
  bus.postMessage({ type: "logout" } satisfies SessionMessage);
  bus.close();
}

export function subscribeToLogout(handler: () => void): () => void {
  const bus = channel();
  if (!bus) return () => undefined;
  bus.onmessage = (event: MessageEvent<SessionMessage>) => {
    if (event.data?.type === "logout") handler();
  };
  return () => bus.close();
}
