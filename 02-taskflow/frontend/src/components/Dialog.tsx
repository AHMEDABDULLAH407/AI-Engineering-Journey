import { useEffect, useRef } from 'react';
import type { ReactNode } from 'react';

export function Dialog({ title, onClose, children, restoreFocus }: {
  title: string; onClose: () => void; children: ReactNode; restoreFocus?: () => HTMLElement | null;
}) {
  const dialog = useRef<HTMLDialogElement>(null);
  useEffect(() => {
    const previous = document.activeElement;
    const element = dialog.current;
    element?.showModal();
    element?.querySelector<HTMLElement>('[data-initial-focus]')?.focus();
    return () => {
      element?.close();
      const target = restoreFocus?.();
      if (target) target.focus();
      else if (previous instanceof HTMLElement && previous.isConnected) previous.focus();
      else document.getElementById('add-task')?.focus();
    };
  }, []);
  return <dialog ref={dialog} aria-labelledby="dialog-title" onCancel={event => { event.preventDefault(); onClose(); }}>
    <div className="dialog-heading"><h2 id="dialog-title">{title}</h2>
      <button type="button" className="icon-button" aria-label="إغلاق النافذة" onClick={onClose}>×</button></div>
    {children}
  </dialog>;
}
