import { useState } from 'react';
import type { FormEvent } from 'react';
import { ApiError } from '../services/api.ts';
import { offsets, supportedZones } from '../services/dates.ts';
import type { Priority, Task, TaskInput } from '../types.ts';
import { priorities } from '../types.ts';
import { Dialog } from './Dialog.tsx';

export default function TaskEditor({ task, zone, close, save, disabled, reconnect, retry }: {
  task?: Task; zone: string; close: () => void; save: (payload: TaskInput) => Promise<void>; disabled: boolean;
  reconnect?: () => void; retry?: { run: () => void; disabled: boolean };
}) {
  const existing = task?.reminder;
  const [title, setTitle] = useState(task?.title ?? '');
  const [priority, setPriority] = useState<Priority>(task?.priority ?? 'medium');
  const [precision, setPrecision] = useState(task?.due_time ? 'time' : task?.due_date ? 'date' : 'none');
  const [day, setDay] = useState(task?.due_date ?? '');
  const [time, setTime] = useState(task?.due_time ?? '');
  const [dueZone, setDueZone] = useState(task?.due_time_zone ?? zone);
  const [offset, setOffset] = useState('');
  const [mode, setMode] = useState(existing?.mode ?? 'none');
  const [minutes, setMinutes] = useState(existing?.mode === 'relative' ? existing.offset_minutes : 15);
  const [reminderDay, setReminderDay] = useState(existing?.mode === 'explicit' ? existing.date : '');
  const [reminderTime, setReminderTime] = useState(existing?.mode === 'explicit' ? existing.time : '');
  const [reminderZone, setReminderZone] = useState(existing?.mode === 'explicit' ? existing.time_zone : zone);
  const [reminderOffset, setReminderOffset] = useState(existing?.mode === 'explicit' ? existing.utc_offset ?? '' : '');
  const [error, setError] = useState<ApiError>();
  const [busy, setBusy] = useState(false);
  const [zones] = useState(supportedZones);
  const fields = error?.fields ?? {};
  const relativeValues = [[0, 'عند الموعد'], [5, 'قبل ٥ دقائق'], [15, 'قبل ١٥ دقيقة'], [30, 'قبل ٣٠ دقيقة'],
    [60, 'قبل ساعة'], [1440, 'قبل يوم']] as const;

  function attrs(id: string, path: string) {
    return { id, 'aria-invalid': Boolean(fields[path]), 'aria-describedby': fields[path] ? id + '-error' : undefined };
  }
  function feedback(id: string, path: string) {
    return fields[path] && <small className="field-error" id={id + '-error'}>{fields[path]}</small>;
  }
  async function submit(event: FormEvent) {
    event.preventDefault();
    if (busy || disabled) return;
    setBusy(true);
    setError(undefined);
    try {
      await save({ title, priority, due_date: precision === 'none' ? null : day,
        ...(precision === 'time' ? { due_time: time, due_time_zone: dueZone, ...(offset ? { due_utc_offset: offset } : {}) } : {}),
        reminder: mode === 'relative' ? { mode, offset_minutes: minutes } :
          mode === 'explicit' ? { mode, date: reminderDay, time: reminderTime, time_zone: reminderZone,
            ...(reminderOffset ? { utc_offset: reminderOffset } : {}) } : null,
      });
    } catch (failure) {
      setError(failure instanceof ApiError ? failure : new ApiError(0, 'unexpected'));
    } finally { setBusy(false); }
  }

  return <Dialog title={task ? 'تعديل المهمة' : 'إضافة مهمة'} onClose={() => { if (!busy) close(); }}>
    <form className="stack" onSubmit={submit}>
      <datalist id="editor-zones">{zones.map(zone => <option key={zone} value={zone}/>)}</datalist>
      <label>عنوان المهمة<input {...attrs('title', '/body/title')} value={title} onChange={e => setTitle(e.target.value)} required maxLength={200} data-initial-focus dir="auto"/>
        {feedback('title', '/body/title')}</label>
      <div className="form-grid">
        <label>الأولوية<select value={priority} onChange={e => setPriority(e.target.value as Priority)}>
          {Object.entries(priorities).map(([value, label]) => <option value={value} key={value}>{label}</option>)}
        </select></label>
        <label>نوع الموعد<select value={precision} onChange={e => { setPrecision(e.target.value); setOffset(''); }}>
          <option value="none">دون موعد</option><option value="date">تاريخ فقط</option><option value="time">تاريخ ووقت</option>
        </select></label>
      </div>
      {precision !== 'none' && <label>تاريخ المهمة<input type="date" {...attrs('due-date', '/body/due_date')} value={day}
        onChange={e => { setDay(e.target.value); setOffset(''); }} required/>
        {feedback('due-date', '/body/due_date')}</label>}
      {precision === 'time' && <div className="form-grid">
        <label>وقت المهمة<input type="time" {...attrs('due-time', '/body/due_time')} value={time}
          onChange={e => { setTime(e.target.value); setOffset(''); }} required/>{feedback('due-time', '/body/due_time')}</label>
        <label>المنطقة الزمنية<input list="editor-zones" dir="ltr" {...attrs('due-zone', '/body/due_time_zone')} value={dueZone}
          onChange={e => { setDueZone(e.target.value); setOffset(''); }} required/>{feedback('due-zone', '/body/due_time_zone')}</label>
        {(fields['/body/due_utc_offset'] || offset) && <label>فرق التوقيت
          <select dir="ltr" {...attrs('due-offset', '/body/due_utc_offset')} value={offset} onChange={e => setOffset(e.target.value)}>
            <option value="">اختر فرق التوقيت</option>{offsets(day, time, dueZone).map(value => <option key={value}>{value}</option>)}
          </select>{feedback('due-offset', '/body/due_utc_offset')}</label>}
      </div>}
      <label>التذكير<select value={mode} onChange={e => setMode(e.target.value as typeof mode)}>
        <option value="none">دون تذكير</option><option value="relative" disabled={precision !== 'time' || task?.completed}>مرتبط بوقت المهمة</option>
        <option value="explicit" disabled={task?.completed}>تاريخ ووقت مستقلان</option>
      </select>{feedback('reminder', '/body/reminder')}</label>
      {mode === 'relative' && <label>وقت التذكير<select value={minutes} onChange={e => setMinutes(Number(e.target.value))}>
        {relativeValues.map(([value, label]) => <option value={value} key={value}>{label}</option>)}</select></label>}
      {mode === 'explicit' && <div className="form-grid">
        <label>تاريخ التذكير<input type="date" {...attrs('reminder-date', '/body/reminder/date')} value={reminderDay}
          onChange={e => { setReminderDay(e.target.value); setReminderOffset(''); }} required/>{feedback('reminder-date', '/body/reminder/date')}</label>
        <label>وقت التذكير<input type="time" {...attrs('reminder-time', '/body/reminder/time')} value={reminderTime}
          onChange={e => { setReminderTime(e.target.value); setReminderOffset(''); }} required/>{feedback('reminder-time', '/body/reminder/time')}</label>
        <label>منطقة التذكير<input dir="ltr" list="editor-zones" {...attrs('reminder-zone', '/body/reminder/time_zone')} value={reminderZone}
          onChange={e => { setReminderZone(e.target.value); setReminderOffset(''); }} required/>{feedback('reminder-zone', '/body/reminder/time_zone')}</label>
        {(fields['/body/reminder/utc_offset'] || reminderOffset) && <label>فرق توقيت التذكير
          <select dir="ltr" {...attrs('reminder-offset', '/body/reminder/utc_offset')} value={reminderOffset} onChange={e => setReminderOffset(e.target.value)}>
            <option value="">اختر فرق التوقيت</option>{offsets(reminderDay, reminderTime, reminderZone).map(value => <option key={value}>{value}</option>)}
          </select>{feedback('reminder-offset', '/body/reminder/utc_offset')}</label>}
      </div>}
      {error && <p className="field-error" role="alert">{error.message}{error.reference && <> مرجع الطلب <bdi>{error.reference}</bdi></>}</p>}
      {reconnect && <button type="button" onClick={reconnect}>إعادة الاتصال</button>}
      {retry && <button type="button" disabled={retry.disabled} onClick={retry.run}>إعادة محاولة الطلب نفسه</button>}
      <div className="actions"><button className="primary" disabled={busy || disabled}>{busy ? 'جارٍ الحفظ…' : 'حفظ المهمة'}</button>
        <button type="button" onClick={close} disabled={busy}>إلغاء</button></div>
    </form>
  </Dialog>;
}
