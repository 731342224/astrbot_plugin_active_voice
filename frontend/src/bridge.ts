import type { BridgeContext } from "./types";

interface AstrBotBridge {
  ready?: () => Promise<BridgeContext>;
  getContext?: () => BridgeContext | Promise<BridgeContext>;
  onContext?: (cb: (ctx: BridgeContext) => void) => (() => void) | void;
  apiGet: (endpoint: string, params?: Record<string, string | number | boolean>) => Promise<unknown>;
  apiPost: (endpoint: string, data?: unknown) => Promise<unknown>;
}

declare global {
  interface Window {
    AstrBotPluginView?: AstrBotBridge;
    AstrBotPluginPage?: AstrBotBridge;
  }
}

const DEFAULT_LIGHT_ACCENT = "#4F46E5";
const DEFAULT_DARK_ACCENT = "#818CF8";

function getBridge(): AstrBotBridge | null {
  return window.AstrBotPluginView ?? window.AstrBotPluginPage ?? null;
}

function normalizeHexColor(value: string | undefined): string | null {
  if (!value || typeof value !== "string") return null;
  const trimmed = value.trim();
  if (/^#[0-9a-fA-F]{6}$/.test(trimmed)) return trimmed;
  if (/^#[0-9a-fA-F]{3}$/.test(trimmed)) {
    return (
      "#" +
      trimmed
        .slice(1)
        .split("")
        .map((c) => c + c)
        .join("")
    );
  }
  return null;
}

function hexToRgbTuple(hex: string): string {
  const clean = hex.replace("#", "");
  const r = parseInt(clean.slice(0, 2), 16);
  const g = parseInt(clean.slice(2, 4), 16);
  const b = parseInt(clean.slice(4, 6), 16);
  return `${r} ${g} ${b}`;
}

export function applyThemeContext(ctx: BridgeContext): void {
  const root = document.documentElement;
  const prefersDark =
    typeof window !== "undefined" &&
    window.matchMedia?.("(prefers-color-scheme: dark)")?.matches;
  const isDark = typeof ctx.isDark === "boolean" ? ctx.isDark : Boolean(prefersDark);

  root.setAttribute("data-theme", isDark ? "dark" : "light");
  root.classList.toggle("dark", isDark);

  const hostPrimary =
    normalizeHexColor(ctx.themeColors?.primary) ||
    normalizeHexColor(ctx.themeColors?.accent);
  const accent = hostPrimary ?? (isDark ? DEFAULT_DARK_ACCENT : DEFAULT_LIGHT_ACCENT);
  root.style.setProperty("--accent", accent);
  root.style.setProperty("--accent-rgb", hexToRgbTuple(accent));

  if (isDark) {
    root.style.setProperty("--bg-canvas", "#0B0D12");
    root.style.setProperty("--bg-card", "#12161F");
    root.style.setProperty("--bg-subtle", "#191E2A");
    root.style.setProperty("--bg-elevated", "#1F2635");
    root.style.setProperty("--border-hairline", "rgba(255, 255, 255, 0.08)");
    root.style.setProperty("--border-strong", "rgba(255, 255, 255, 0.14)");
    root.style.setProperty("--text-primary", "#F3F5F8");
    root.style.setProperty("--text-secondary", "#A6B0C2");
    root.style.setProperty("--text-muted", "#6F7B91");
  } else {
    root.style.setProperty("--bg-canvas", "#F6F7FA");
    root.style.setProperty("--bg-card", "#FFFFFF");
    root.style.setProperty("--bg-subtle", "#F1F3F7");
    root.style.setProperty("--bg-elevated", "#E9EDF4");
    root.style.setProperty("--border-hairline", "rgba(15, 23, 42, 0.08)");
    root.style.setProperty("--border-strong", "rgba(15, 23, 42, 0.14)");
    root.style.setProperty("--text-primary", "#0F172A");
    root.style.setProperty("--text-secondary", "#475569");
    root.style.setProperty("--text-muted", "#8B95A7");
  }
}

export async function initBridge(
  onUpdate: (ctx: BridgeContext) => void
): Promise<() => void> {
  const bridge = getBridge();
  if (!bridge) {
    const fallbackCtx: BridgeContext = {
      isDark: window.matchMedia?.("(prefers-color-scheme: dark)")?.matches ?? false,
      locale: "zh-CN",
    };
    applyThemeContext(fallbackCtx);
    onUpdate(fallbackCtx);
    return () => {};
  }

  let initialCtx: BridgeContext = {};
  if (typeof bridge.ready === "function") {
    initialCtx = (await bridge.ready()) || {};
  } else if (typeof bridge.getContext === "function") {
    initialCtx = (await bridge.getContext()) || {};
  }
  applyThemeContext(initialCtx);
  onUpdate(initialCtx);

  let unsub: (() => void) | undefined;
  if (typeof bridge.onContext === "function") {
    const res = bridge.onContext((nextCtx) => {
      const ctx = nextCtx || {};
      applyThemeContext(ctx);
      onUpdate(ctx);
    });
    if (typeof res === "function") {
      unsub = res;
    }
  }

  return () => {
    unsub?.();
  };
}

function unwrapApiPayload<T>(raw: unknown): T {
  if (raw && typeof raw === "object") {
    const record = raw as Record<string, unknown>;
    if ("data" in record && record.data && typeof record.data === "object" && !("ok" in record)) {
      return unwrapApiPayload<T>(record.data);
    }
    if (record.ok === false && typeof record.error === "string") {
      throw new Error(record.error);
    }
    if (typeof record.status === "string" && record.status === "error" && typeof record.message === "string") {
      throw new Error(record.message);
    }
  }
  return raw as T;
}

export async function apiGet<T>(
  endpoint: string,
  params?: Record<string, string | number | boolean>
): Promise<T> {
  const bridge = getBridge();
  if (!bridge) {
    throw new Error("未检测到 AstrBotPluginView Bridge 环境，请在 AstrBot 控制台中打开此页面。");
  }
  const stripped = endpoint.replace(/^\/+/, "");
  const [cleanEndpoint, rawQuery] = stripped.split("?", 2);
  const mergedParams: Record<string, string | number | boolean> = {};
  if (rawQuery) {
    const search = new URLSearchParams(rawQuery);
    search.forEach((value, key) => {
      mergedParams[key] = value;
    });
  }
  if (params) {
    Object.entries(params).forEach(([key, value]) => {
      mergedParams[key] = value;
    });
  }
  const hasParams = Object.keys(mergedParams).length > 0;
  const raw = hasParams
    ? await bridge.apiGet(cleanEndpoint, mergedParams)
    : await bridge.apiGet(cleanEndpoint);
  return unwrapApiPayload<T>(raw);
}

export async function apiPost<T>(endpoint: string, body?: unknown): Promise<T> {
  const bridge = getBridge();
  if (!bridge) {
    throw new Error("未检测到 AstrBotPluginView Bridge 环境，请在 AstrBot 控制台中打开此页面。");
  }
  const cleanEndpoint = endpoint.replace(/^\/+/, "");
  const raw = await bridge.apiPost(cleanEndpoint, body ?? {});
  return unwrapApiPayload<T>(raw);
}
