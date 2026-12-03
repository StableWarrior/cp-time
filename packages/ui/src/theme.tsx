'use client';
import { useEffect, useState } from 'react';
import { Monitor, Moon, Sun } from 'lucide-react';
import { DropdownMenu } from './primitives/overlays';
import { Button } from './primitives/button';
import { RadioGroup, RadioItem } from './primitives/fields';
import { Toaster as Sonner } from 'sonner';
export { toast } from 'sonner';
export type Theme = 'light' | 'dark' | 'system';
export function useTheme() {
  const [theme, setTheme] = useState<Theme>('system');
  const [ready, setReady] = useState(false);
  useEffect(() => {
    const sync = () => {
      try {
        const stored = localStorage.getItem('cp-time.theme');
        setTheme(stored === 'light' || stored === 'dark' ? stored : 'system');
      } catch {}
      setReady(true);
    };
    sync();
    window.addEventListener('storage', sync);
    window.addEventListener('cp-time:theme', sync);
    return () => {
      window.removeEventListener('storage', sync);
      window.removeEventListener('cp-time:theme', sync);
    };
  }, []);
  useEffect(() => {
    if (!ready) return;
    const media = matchMedia('(prefers-color-scheme: dark)');
    const apply = () => {
      document.documentElement.dataset.theme =
        theme === 'system' ? (media.matches ? 'dark' : 'light') : theme;
    };
    apply();
    media.addEventListener('change', apply);
    return () => media.removeEventListener('change', apply);
  }, [theme, ready]);
  const selectTheme = (value: Theme) => {
    try {
      localStorage.setItem('cp-time.theme', value);
    } catch {}
    setTheme(value);
    window.dispatchEvent(new Event('cp-time:theme'));
  };
  return { theme, selectTheme };
}
const themes = [
  { value: 'light', label: 'Светлая' },
  { value: 'dark', label: 'Тёмная' },
  { value: 'system', label: 'Как в системе' },
] as const;
export function ThemeControl({ compact = false }: { compact?: boolean }) {
  const { theme, selectTheme } = useTheme();
  const Icon = theme === 'light' ? Sun : theme === 'dark' ? Moon : Monitor;
  return (
    <DropdownMenu
      label="Тема оформления"
      trigger={
        <Button variant="ghost" aria-label="Тема оформления">
          <Icon size={18} />
          {!compact && <span>Тема оформления</span>}
        </Button>
      }
      items={themes.map((item) => ({
        label: item.label,
        selected: theme === item.value,
        onSelect: () => selectTheme(item.value),
      }))}
    />
  );
}
export function ThemeChoice() {
  const { theme, selectTheme } = useTheme();
  return (
    <RadioGroup
      className="ui-theme-choice"
      aria-label="Тема оформления"
      value={theme}
      onValueChange={(value) => selectTheme(value as Theme)}
    >
      {themes.map((item) => (
        <RadioItem key={item.value} label={item.label} value={item.value} />
      ))}
    </RadioGroup>
  );
}
export function Toaster() {
  const { theme } = useTheme();
  return (
    <Sonner
      theme={theme}
      position="bottom-right"
      closeButton
      toastOptions={{ className: 'ui-toast' }}
    />
  );
}
