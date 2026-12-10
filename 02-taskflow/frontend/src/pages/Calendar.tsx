import { useEffect, useState } from 'react';
import { api } from '../services/api.ts';
import { dateFormat, monthWindow, recordedDate } from '../services/dates.ts';
import type { Task } from '../types.ts';
import { Icon } from '../components/Icon.tsx';

export default function Calendar({ revision, zone, edit }: { revision: number; zone: string; edit: (task: Task) => void }) {
  const [month, setMonth] = useState(() => {
    const iso = new Intl.DateTimeFormat('sv-SE', { timeZone: zone, year: 'numeric', month: '2-digit', day: '2-digit' }).format(new Date());
    return new Date(iso.slice(0, 7) + '-01T12:00:00Z');
  });
  const [selected, setSelected] = useState('');
  const [tasks, setTasks] = useState<Task[]>([]);
  const [status, setStatus] = useState('loading');
  const { first, last, from, to } = monthWindow(month);
  useEffect(() => {
    const controller = new AbortController();
    setStatus('loading');
    async function load() {
      try {
        const items: Task[] = [];
        let total: number;
        do {
          const page = await api.list({ due_from: from, due_to: to }, items.length, controller.signal, 100);
          if (!page.items.length) break;
          items.push(...page.items);
          total = page.total;
        } while (items.length < total);
        if (!controller.signal.aborted) { setTasks(items); setStatus('ready'); }
      } catch { if (!controller.signal.aborted) setStatus('error'); }
    }
    void load();
    return () => controller.abort();
  }, [from, to, revision]);
  function shift(step: number) {
    const date = new Date(first);
    date.setUTCMonth(date.getUTCMonth() + step);
    setSelected('');
    setMonth(date);
  }
  const days = Array.from({ length: last.getUTCDate() }, (_, i) => from.slice(0, 8) + String(i + 1).padStart(2, '0'));
  const shown = tasks.filter(task => !selected || task.due_date === selected).sort((a, b) =>
    String(a.due_date).localeCompare(String(b.due_date)) || String(a.due_time ?? '').localeCompare(String(b.due_time ?? '')));
  return <section className="stack">
    <div className="page-heading"><span className="heading-icon"><Icon name="calendar"/></span><div><h1>التقويم</h1><p>مهامك حسب تاريخها المسجّل</p></div></div>
    <div className="panel stack">
      <div className="section-heading"><h2>{dateFormat(first, 'UTC', { month: 'long', year: 'numeric' })}</h2>
        <div className="actions"><button onClick={() => shift(-1)} aria-label="الشهر السابق">→</button><button onClick={() => shift(1)} aria-label="الشهر التالي">←</button></div></div>
      <div className="calendar-grid">
        {['أحد', 'اثن', 'ثلا', 'أرب', 'خمي', 'جمع', 'سبت'].map(day => <span className="weekday" key={day}>{day}</span>)}
        {Array.from({ length: first.getUTCDay() }, (_, index) => <span key={index}/>)}
        {days.map((day, index) => <button key={day} aria-label={recordedDate(day)} aria-pressed={selected === day}
          onClick={() => setSelected(current => current === day ? '' : day)}>{(index + 1).toLocaleString('ar')}
          {status === 'ready' && tasks.some(task => task.due_date === day) && <span className="calendar-dot" aria-label=" توجد مهام"/>}</button>)}
      </div>
    </div>
    <div className="panel stack"><h2>{selected ? recordedDate(selected) : 'جدول الشهر'}</h2>
      {status === 'loading' && <p role="status">جارٍ جلب المواعيد…</p>}
      {status === 'error' && <p role="alert">تعذّر جلب المواعيد. تحقّق من اتصال الخدمة المحلية.</p>}
      {status === 'ready' && (shown.length ? <ul className="agenda">{shown.map(task => <li key={task.id}>
        <button onClick={() => edit(task)}><bdi>{task.title}</bdi></button>
        <span>{recordedDate(task.due_date!)} · {task.due_time ? <bdi>{task.due_time} · {task.due_time_zone}</bdi> : 'دون وقت محدد'}</span>
      </li>)}</ul> : <p>لا توجد مهام في هذه الفترة.</p>)}
    </div>
  </section>;
}
