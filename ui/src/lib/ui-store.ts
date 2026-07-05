import { create } from "zustand";

export type ThemeMode = "auto" | "dark" | "light";
export type ResolvedTheme = "dark" | "light";

interface UiPrefsState {
  theme: ThemeMode;
  setTheme: (theme: ThemeMode) => void;
}

const THEME_KEY = "tracelens.theme";

function normalizeThemeMode(value: string | null): ThemeMode {
  return value === "dark" || value === "light" || value === "auto" ? value : "auto";
}

function loadTheme(): ThemeMode {
  if (typeof window === "undefined") return "auto";
  try {
    return normalizeThemeMode(window.localStorage.getItem(THEME_KEY));
  } catch {
    return "auto";
  }
}

function saveTheme(theme: ThemeMode): void {
  if (typeof window === "undefined") return;
  try {
    window.localStorage.setItem(THEME_KEY, theme);
  } catch {
    // Preference persistence must not break the trace viewer.
  }
}

export function resolveThemeMode(theme: ThemeMode, prefersLight: boolean): ResolvedTheme {
  if (theme === "auto") return prefersLight ? "light" : "dark";
  return theme;
}

export const useUiPrefs = create<UiPrefsState>((set) => ({
  theme: loadTheme(),
  setTheme: (theme) => {
    saveTheme(theme);
    set({ theme });
  },
}));
