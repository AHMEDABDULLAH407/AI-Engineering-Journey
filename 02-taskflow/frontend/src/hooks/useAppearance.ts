import { useEffect, useState } from 'react';
export const modes = { system: 'حسب الجهاز', light: 'فاتح', dark: 'داكن' } as const;
export const accents = { purple: 'بنفسجي', indigo: 'نيلي', teal: 'فيروزي', green: 'أخضر', rose: 'وردي', amber: 'كهرماني' } as const;
type Appearance = { mode: keyof typeof modes; accent: keyof typeof accents; sound: boolean };
export const appearanceKey = 'taskflow.appearance.v1';

export function readAppearance(storage: Pick<Storage, 'getItem'>): Appearance {
  const defaults: Appearance = { mode: 'system', accent: 'purple', sound: false };
  try {
    const value = JSON.parse(storage.getItem(appearanceKey) ?? '{}');
    return {
      mode: typeof value.mode === 'string' && Object.hasOwn(modes, value.mode) ? value.mode : defaults.mode,
      accent: typeof value.accent === 'string' && Object.hasOwn(accents, value.accent) ? value.accent : defaults.accent,
      sound: value.sound === true,
    };
  } catch { return defaults; }
}

export function useAppearance() {
  const [appearance, setAppearance] = useState(() => readAppearance({
    getItem: key => window.localStorage.getItem(key),
  }));
  useEffect(() => {
    document.documentElement.dataset.mode = appearance.mode;
    document.documentElement.dataset.accent = appearance.accent;
    try { localStorage.setItem(appearanceKey, JSON.stringify(appearance)); } catch { /* Session-only fallback. */ }
  }, [appearance]);
  return [appearance, setAppearance] as const;
}
