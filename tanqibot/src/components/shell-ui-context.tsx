"use client";

import { createContext, useCallback, useContext, useMemo, useState } from "react";

interface ShellUiValue {
  settingsOpen: boolean;
  setSettingsOpen: (next: boolean) => void;
}

const ShellUiContext = createContext<ShellUiValue>({
  settingsOpen: false,
  setSettingsOpen: () => {},
});

export function ShellUiProvider({ children }: { children: React.ReactNode }) {
  const [settingsOpen, setSettingsOpenState] = useState(false);
  const setSettingsOpen = useCallback((next: boolean) => {
    setSettingsOpenState(next);
  }, []);
  const value = useMemo(() => ({ settingsOpen, setSettingsOpen }), [settingsOpen, setSettingsOpen]);
  return <ShellUiContext.Provider value={value}>{children}</ShellUiContext.Provider>;
}

export function useShellUi(): ShellUiValue {
  return useContext(ShellUiContext);
}
