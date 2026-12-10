import { useEffect, useRef, useState } from 'react';
import { api } from '../services/api.ts';
import type { Occurrence } from '../types.ts';

const interval = 15000;
const claimLifetime = 24 * 60 * 60 * 1000;
export function useReminders(enabled: boolean, sound: boolean, missedChanged: () => void) {
  const [alerts, setAlerts] = useState<Occurrence[]>([]);
  const audio = useRef<AudioContext | null>(null);
  const allowed = useRef(false);
  const soundRef = useRef(sound);
  const refresh = useRef(missedChanged);
  const claim = useRef<{ id: string; start: number } | null>(null);
  soundRef.current = sound;
  refresh.current = missedChanged;

  async function activateSound() {
    try {
      audio.current ??= new AudioContext();
      await audio.current.resume();
    } catch { /* In-app alert is sufficient when sound is blocked. */ }
  }

  async function enableNotifications() {
    if (!('Notification' in window)) return false;
    try {
      allowed.current = await Notification.requestPermission() === 'granted';
      return allowed.current;
    } catch { return false; }
  }

  useEffect(() => {
    if (!enabled) return;
    let stopped = false;
    let active = false;
    let timer: ReturnType<typeof setTimeout> | undefined;
    let controller: AbortController | undefined;
    let delay = interval;
    const seen = new Set<string>();
    async function poll() {
      if (stopped || active || document.visibilityState !== 'visible') return;
      active = true;
      controller = new AbortController();
      if (!claim.current || Date.now() - claim.current.start >= claimLifetime)
        claim.current = { id: crypto.randomUUID(), start: Date.now() };
      try {
        const { items } = await api.claim(claim.current.id, controller.signal);
        claim.current = null;
        delay = interval;
        if (stopped || document.visibilityState !== 'visible') return;
        const fresh = items.filter(item => !seen.has(item.id));
        fresh.forEach(item => seen.add(item.id));
        if (fresh.length) {
          setAlerts(current => [...current, ...fresh]);
          if (allowed.current && Notification.permission === 'granted') {
            try { new Notification('تذكير من TaskFlow', { body: 'حان موعد إحدى مهامك.', tag: fresh[0].id }); } catch { /* Platform fallback. */ }
          }
          const context = audio.current;
          if (soundRef.current && context?.state === 'running') {
            const tone = context.createOscillator();
            const volume = context.createGain();
            volume.gain.value = 0.08;
            tone.connect(volume).connect(context.destination);
            tone.start();
            tone.stop(context.currentTime + 0.18);
          }
        }
        refresh.current();
      } catch {
        if (!controller.signal.aborted) delay = Math.min(delay * 2, 60000);
      } finally {
        active = false;
        if (!stopped && document.visibilityState === 'visible')
          timer = setTimeout(poll, controller.signal.aborted ? 0 : delay);
      }
    }
    function visibility() {
      clearTimeout(timer);
      if (document.visibilityState === 'visible') void poll();
      else controller?.abort();
    }
    document.addEventListener('visibilitychange', visibility);
    void poll();
    return () => {
      stopped = true;
      clearTimeout(timer);
      controller?.abort();
      document.removeEventListener('visibilitychange', visibility);
    };
  }, [enabled]);

  const dismiss = (id: string) => setAlerts(current => current.filter(item => item.id !== id));
  const clearTask = (id: string) => setAlerts(current => current.filter(item => item.task_id !== id));
  return { alerts, dismiss, clearTask, activateSound, enableNotifications };
}
