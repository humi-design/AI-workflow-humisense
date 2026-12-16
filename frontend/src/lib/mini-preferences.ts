import type { MiniSourceKey } from "@/lib/api/mini";

export interface MiniPreferences {
  expanded: boolean;
  shortcut: string;
  defaultSource: MiniSourceKey;
  showBadge: boolean;
}

export const DEFAULT_MINI_PREFERENCES: MiniPreferences = {
  expanded: false,
  shortcut: "alt+m",
  defaultSource: "all",
  showBadge: true,
};

const PREFIX = "humisense:mini";

function storageKey(organizationId: string, userId: string): string {
  return `${PREFIX}:${organizationId}:${userId}`;
}

export function loadMiniPreferences(
  organizationId: string,
  userId: string,
): MiniPreferences {
  if (!organizationId || !userId || typeof window === "undefined") {
    return DEFAULT_MINI_PREFERENCES;
  }
  try {
    const raw = window.localStorage.getItem(storageKey(organizationId, userId));
    if (!raw) return DEFAULT_MINI_PREFERENCES;
    const parsed = JSON.parse(raw) as Partial<MiniPreferences>;
    return {
      expanded: typeof parsed.expanded === "boolean" ? parsed.expanded : false,
      shortcut: normalizeShortcut(parsed.shortcut ?? "") ?? DEFAULT_MINI_PREFERENCES.shortcut,
      defaultSource: isMiniSourceKey(parsed.defaultSource)
        ? parsed.defaultSource
        : DEFAULT_MINI_PREFERENCES.defaultSource,
      showBadge:
        typeof parsed.showBadge === "boolean" ? parsed.showBadge : DEFAULT_MINI_PREFERENCES.showBadge,
    };
  } catch {
    return DEFAULT_MINI_PREFERENCES;
  }
}

export function saveMiniPreferences(
  organizationId: string,
  userId: string,
  preferences: MiniPreferences,
): void {
  if (!organizationId || !userId || typeof window === "undefined") return;
  try {
    window.localStorage.setItem(storageKey(organizationId, userId), JSON.stringify(preferences));
  } catch {
    // Preference persistence is best-effort in restricted browsers.
  }
}

export function isMiniSourceKey(value: unknown): value is MiniSourceKey {
  return (
    value === "all" ||
    value === "email" ||
    value === "teams" ||
    value === "slack" ||
    value === "whatsapp" ||
    value === "production" ||
    value === "ai_workforce"
  );
}

export function normalizeShortcut(value: string): string | null {
  const parts = value
    .toLowerCase()
    .split("+")
    .map((part) => part.trim())
    .filter(Boolean);
  if (parts.length < 2) return null;
  const modifiers = new Set(parts.slice(0, -1));
  const key = parts[parts.length - 1];
  const allowed = new Set(["mod", "ctrl", "meta", "alt", "shift"]);
  if (![...modifiers].every((modifier) => allowed.has(modifier))) return null;
  if (!modifiers.has("mod") && !modifiers.has("ctrl") && !modifiers.has("meta") && !modifiers.has("alt")) {
    return null;
  }
  if (!key || key.length > 12) return null;
  return [...modifiers, key].join("+");
}

export function shortcutFromEvent(event: KeyboardEvent): string | null {
  const key = event.key.toLowerCase();
  if (["control", "meta", "alt", "shift"].includes(key)) return null;
  const parts: string[] = [];
  if (event.ctrlKey || event.metaKey) parts.push("mod");
  if (event.altKey) parts.push("alt");
  if (event.shiftKey) parts.push("shift");
  if (parts.length === 0) return null;
  const normalizedKey = key === " " ? "space" : key;
  return normalizeShortcut([...parts, normalizedKey].join("+"));
}

export function matchesShortcut(event: KeyboardEvent, shortcut: string): boolean {
  const normalized = normalizeShortcut(shortcut);
  if (!normalized) return false;
  const parts = normalized.split("+");
  const key = parts[parts.length - 1];
  const modifiers = new Set(parts.slice(0, -1));
  const eventKey = event.key.toLowerCase() === " " ? "space" : event.key.toLowerCase();
  if (eventKey !== key) return false;
  if (modifiers.has("mod")) {
    if (!event.ctrlKey && !event.metaKey) return false;
  } else {
    if (event.ctrlKey !== modifiers.has("ctrl")) return false;
    if (event.metaKey !== modifiers.has("meta")) return false;
  }
  if (event.altKey !== modifiers.has("alt")) return false;
  if (event.shiftKey !== modifiers.has("shift")) return false;
  return true;
}

export function shortcutLabel(shortcut: string): string {
  const normalized = normalizeShortcut(shortcut) ?? DEFAULT_MINI_PREFERENCES.shortcut;
  return normalized
    .split("+")
    .map((part) => {
      if (part === "mod") return "Ctrl/⌘";
      if (part === "alt") return "Alt";
      if (part === "shift") return "Shift";
      if (part === "ctrl") return "Ctrl";
      if (part === "meta") return "⌘";
      if (part === "space") return "Space";
      return part.toUpperCase();
    })
    .join(" + ");
}
