import { lazy, Suspense, useEffect, useRef, useState } from 'react';
import { Brand, Icon } from './components/Icon.tsx';
import { Dialog } from './components/Dialog.tsx';
import TaskEditor from './components/TaskEditor.tsx';
import { priorities } from './types.ts';
import { accents, modes, useAppearance } from './hooks/useAppearance.ts';
import { useReminders } from './hooks/useReminders.ts';
import { api, ApiError } from './services/api.ts';
import { dateFormat, recordedDate, supportedZones } from './services/dates.ts';
import { canReplay, createStorageKey, loadOperation, startOperation } from './services/operations.ts';
import type { Filters, Occurrence, Page, Stats, Task, TaskInput, Undo } from './types.ts';

const Calendar = lazy(() => import('./pages/Calendar.tsx'));
const cards = [
  ['total', 'إجمالي المهام', 'list', 'purple'],
  ['pending', 'قيد الانتظار', 'clock', 'amber'],
  ['completed', 'المهام المكتملة', 'check', 'green'],
  ['overdue', 'المهام المتأخرة', 'bell', 'rose'],
] as const;
const nav = [['dashboard', 'لوحة التحكم'], ['calendar', 'التقويم'], ['bell', 'التذكيرات'], ['settings', 'الإعدادات']] as const;
type View = typeof nav[number][0];
const number = (value: number) => value.toLocaleString('ar');

function toPatch(original: Task, input: TaskInput): Partial<TaskInput> {
  const patch: Partial<TaskInput> = {};
  if (input.title !== original.title) patch.title = input.title;
  if (input.priority !== original.priority) patch.priority = input.priority;
  if (input.due_date !== original.due_date || (input.due_time ?? null) !== original.due_time ||
      (input.due_time_zone ?? null) !== original.due_time_zone || input.due_utc_offset) {
    patch.due_date = input.due_date;
    patch.due_time = input.due_time;
    patch.due_time_zone = input.due_time_zone;
    patch.due_utc_offset = input.due_utc_offset;
  }
  if (JSON.stringify(input.reminder) !== JSON.stringify(original.reminder)) patch.reminder = input.reminder;
  return patch;
}

export default function App() {
  const [view, setView] = useState<View>('dashboard');
  const [appearance, setAppearance] = useAppearance();
  const [page, setPage] = useState<Page<Task>>();
  const [stats, setStats] = useState<Stats>();
  const [zone, setZone] = useState('Asia/Riyadh');
  const [draftZone, setDraftZone] = useState('Asia/Riyadh');
  const [filters, setFilters] = useState<Filters>({});
  const [offset, setOffset] = useState(0);
  const [revision, setRevision] = useState(0);
  const [ready, setReady] = useState(false);
  const [readState, setReadState] = useState<'loading' | 'ready' | 'error'>('loading');
  const [readError, setReadError] = useState('');
  const [editor, setEditor] = useState<Task | 'new'>();
  const [deleting, setDeleting] = useState<Task>();
  const [discardDialog, setDiscardDialog] = useState(false);
  const [undo, setUndo] = useState<Undo>();
  const [notice, setNotice] = useState('');
  const [operation, setOperation] = useState(() => {
    try { return loadOperation(sessionStorage); } catch { return null; }
  });
  const [busy, setBusy] = useState(false);
  const locked = useRef(false);
  const deleted = useRef(false);
  const [missed, setMissed] = useState<Page<Occurrence>>();
  const [missedError, setMissedError] = useState(false);
  const [missedOffset, setMissedOffset] = useState(0);
  const [missedRevision, setMissedRevision] = useState(0);
  const [notificationNotice, setNotificationNotice] = useState('');
  const invalidRange = !!(filters.due_from && filters.due_to && filters.due_from > filters.due_to);
  const canWrite = ready && readState !== 'error';
  const reminders = useReminders(canWrite, appearance.sound, () => {
    if (view === 'bell') setMissedRevision(value => value + 1);
  });
  const refresh = () => setRevision(value => value + 1);

  useEffect(() => {
    function updateNetwork() {
      // A disconnected WAN does not imply that the loopback API is unavailable.
      setRevision(value => value + 1);
    }
    window.addEventListener('online', updateNetwork);
    window.addEventListener('offline', updateNetwork);
    return () => { window.removeEventListener('online', updateNetwork); window.removeEventListener('offline', updateNetwork); };
  }, []);

  useEffect(() => {
    if (invalidRange) return;
    const controller = new AbortController();
    setReadState(current => current === 'error' ? current : 'loading');
    const timer = setTimeout(async () => {
      try {
        const [tasks, totals] = await Promise.all([api.list(filters, offset, controller.signal), api.stats(controller.signal)]);
        if (controller.signal.aborted) return;
        if (offset && offset >= tasks.total) {
          setOffset(Math.max(0, Math.ceil(tasks.total / tasks.limit) - 1) * tasks.limit);
          return;
        }
        setPage(tasks);
        setStats(totals);
        setZone(totals.time_zone);
        setDraftZone(current => current === zone ? totals.time_zone : current);
        setReadState('ready');
        setReady(true);
      } catch (error) {
        if (!controller.signal.aborted) {
          setReadState('error');
          setReadError(error instanceof ApiError ? error.message : 'تعذّر الاتصال بالخدمة المحلية.');
        }
      }
    }, filters.q ? 160 : 0);
    return () => { clearTimeout(timer); controller.abort(); };
  }, [filters, offset, revision, invalidRange]);

  useEffect(() => {
    if (view !== 'bell' || !canWrite) return;
    const controller = new AbortController();
    api.missed(controller.signal, missedOffset).then(result => {
      if (!controller.signal.aborted) { setMissed(result); setMissedError(false); }
    }).catch(() => { if (!controller.signal.aborted) setMissedError(true); });
    return () => controller.abort();
  }, [view, canWrite, revision, missedRevision, missedOffset]);

  useEffect(() => {
    if (!undo) return;
    const timer = setTimeout(() => {
      setUndo(undefined);
      setNotice('انتهت مهلة التراجع عن الحذف.');
    }, Math.max(0, Date.parse(undo.until) - Date.now()));
    return () => clearTimeout(timer);
  }, [undo]);

  function updateFilters(update: Filters) {
    setOffset(0);
    setFilters(current => ({ ...current, ...update }));
  }
  function go(next: View) {
    setView(next);
    requestAnimationFrame(() => document.getElementById('main-content')?.focus());
  }
  function remember(next: typeof operation) {
    try {
      if (next) sessionStorage.setItem(createStorageKey, JSON.stringify(next));
      else sessionStorage.removeItem(createStorageKey);
    } catch { if (next) throw new ApiError(0, 'unexpected'); }
    setOperation(next);
  }
  async function execute(action: () => Promise<void>, rethrow = false) {
    if (locked.current || !canWrite) return;
    locked.current = true;
    setBusy(true);
    setNotice('');
    try { await action(); }
    catch (error) {
      if (error instanceof ApiError && (error.status === 0 || error.status === 503)) {
        setReadState('error');
        setReadError('تعذّر الاتصال بالخدمة المحلية. أعد الاتصال قبل متابعة التغييرات.');
      }
      if (rethrow) throw error;
      setNotice(error instanceof ApiError ? error.message : 'تعذّر إتمام العملية.');
    } finally {
      locked.current = false;
      setBusy(false);
    }
  }

  async function sendCreate(pending: NonNullable<typeof operation>) {
    if (!canReplay(pending, Date.now())) throw new ApiError(409, 'idempotency_conflict');
    try {
      await api.create(pending.payload, pending.key);
      remember(null);
    } catch (error) {
      if (error instanceof ApiError && error.status === 422) remember(null);
      throw error;
    }
    setEditor(undefined);
    setOffset(0);
    refresh();
    setNotice('أُضيفت المهمة.');
  }
  async function save(payload: TaskInput) {
    await execute(async () => {
      if (editor && editor !== 'new') {
        const patch = toPatch(editor, payload);
        if (Object.keys(patch).length) await api.edit(editor.id, patch);
        reminders.clearTask(editor.id);
        setEditor(undefined);
        refresh();
        setNotice('حُفظت المهمة.');
      } else {
        if (operation) throw new ApiError(409, 'idempotency_conflict');
        const pending = startOperation(payload, crypto.randomUUID(), Date.now());
        remember(pending);
        await sendCreate(pending);
      }
    }, true);
  }

  if (!ready) return <main className="splash">
    <Brand/><p>نظّم وقتك، وحقق أهدافك.</p>
    {readState === 'error' && <div className="startup-error" role="alert"><p>تعذّر فتح التطبيق. حاول مرة أخرى.</p>
      <button className="primary" onClick={refresh}>إعادة المحاولة</button></div>}
  </main>;

  return <div className="shell">
    <a href="#main-content" className="skip">انتقل إلى المحتوى</a>
    <aside className="sidebar">
      <Brand/>
      <nav aria-label="التنقل الرئيسي">{nav.map(([id, label]) => <button key={id} onClick={() => go(id)}
        aria-current={view === id ? 'page' : undefined}><Icon name={id}/><span>{label}</span></button>)}</nav>
    </aside>
    <div className="workspace">
      <header className="topbar"><div className="mobile-brand"><Brand/></div><span className="top-view">{nav.find(([id]) => id === view)?.[1]}</span>
        <button className="icon-button appearance-button" aria-label="إعدادات المظهر" onClick={() => go('settings')}><Icon name="sun"/></button>
      </header>
      <main className="main" id="main-content" tabIndex={-1}>
        {readState === 'error' && <div className="banner" role="alert">
          <p>{readError}</p><button onClick={refresh}>إعادة الاتصال</button>
        </div>}
        {operation && <div className="banner" role="status"><div><strong>طلب إنشاء قيد التحقق</strong>
          <p><bdi>{operation.payload.title}</bdi> · تحقّق من القائمة قبل بدء طلب جديد.</p></div>
          <div className="actions"><button disabled={!canWrite || busy || !canReplay(operation, Date.now())}
            onClick={() => void execute(() => sendCreate(operation))}>إعادة محاولة الطلب نفسه</button>
            <button disabled={busy} onClick={() => { setEditor(undefined); setDiscardDialog(true); }}>إغلاق الطلب</button></div></div>}
        {notice && <p role="status" className="notice">{notice}</p>}
        {undo && <div className="banner" role="status"><p>يمكن استعادة المهمة خلال مهلة التراجع.</p>
          <button disabled={!canWrite || busy} onClick={() => void execute(async () => {
            await api.undo(undo); setUndo(undefined); refresh(); setNotice('استُعيدت المهمة.');
          })}>تراجع</button></div>}
        {reminders.alerts.map(alert => <div className="banner" role="alert" key={alert.id}>
          <p><Icon name="bell"/> حان موعد إحدى مهامك.</p><div className="actions">
            <button disabled={!canWrite || busy} onClick={() => void execute(async () => {
              await api.snooze(alert.id); reminders.dismiss(alert.id); setNotice('أُجّل التذكير لمدة ١٠ دقائق.');
            })}>تأجيل لمدة ١٠ دقائق</button><button onClick={() => reminders.dismiss(alert.id)}>إغلاق التنبيه</button>
          </div></div>)}
        {view === 'dashboard' && <>
          <section className="hero">
            <div><p className="hero-date">{dateFormat(new Date(), zone, { dateStyle: 'full' })}</p><h1>لوحة التحكم</h1>
              <p>نظّم وقتك، وحقق أهدافك.</p>
              <button className="primary" id="add-task" disabled={!canWrite || busy || !!operation} onClick={() => setEditor('new')}>
                <Icon name="plus"/> إضافة مهمة</button></div>
            <div className="hero-art" aria-hidden="true"><span className="orbit"/><span className="orbit second"/>
              <span className="art-tile"><Icon name="list" size={56}/></span><span className="art-check"><Icon name="check" size={28}/></span>
              <span className="art-star">✦</span><span className="art-dot"/></div>
          </section>
          <section className="stats-grid" aria-label="إحصائيات المهام">
            {cards.map(([key, label, icon, color]) => <div className="stat" key={key}>
              <span className={'stat-icon ' + color}><Icon name={icon}/></span><div><p>{label}</p><strong>{number(stats?.[key] ?? 0)}</strong></div>
            </div>)}
          </section>
          <section className="panel tasks stack" aria-labelledby="tasks-title" aria-busy={readState === 'loading'}>
            <div className="section-heading"><div><h2 id="tasks-title">مهامي</h2><p>{number(page?.total ?? 0)} مهمة في النتائج</p></div>
              <button disabled={Object.values(filters).every(value => !value)} onClick={() => { setFilters({}); setOffset(0); }}>مسح التصفية</button></div>
            <div className="filters">
              <label className="search">البحث <span><Icon name="search"/><input type="search" aria-label="البحث في المهام"
                placeholder="ابحث بعنوان المهمة" value={filters.q ?? ''} maxLength={200} onChange={e => updateFilters({ q: e.target.value })}/></span></label>
              <label>الحالة<select aria-label="الحالة" value={filters.status ?? ''} onChange={e => updateFilters({ status: e.target.value })}>
                <option value="">جميع الحالات</option><option value="pending">قيد الانتظار</option><option value="completed">مكتملة</option></select></label>
              <label>الأولوية<select value={filters.priority ?? ''} onChange={e => updateFilters({ priority: e.target.value })}>
                <option value="">جميع الأولويات</option>{Object.entries(priorities).map(([value, label]) => <option key={value} value={value}>{label}</option>)}</select></label>
              <label>من تاريخ<input type="date" value={filters.due_from ?? ''} onChange={e => updateFilters({ due_from: e.target.value })}/></label>
              <label>إلى تاريخ<input type="date" value={filters.due_to ?? ''} onChange={e => updateFilters({ due_to: e.target.value })}
                aria-invalid={invalidRange} aria-describedby={invalidRange ? 'filter-range-error' : undefined}/></label>
            </div>
            {invalidRange && <p id="filter-range-error" className="field-error" role="alert">يجب ألا يسبق تاريخ النهاية تاريخ البداية.</p>}
            {readState === 'loading' && <p className="muted" role="status">جارٍ تحديث المهام…</p>}
            {page?.items.length ? <ul className="task-list">{page.items.map(task => <li key={task.id}>
              <button className="icon-button task-check" aria-label={task.completed ? 'مهمة مكتملة' : 'إكمال المهمة'}
                disabled={task.completed || busy || !canWrite} onClick={() => void execute(async () => {
                  await api.complete(task.id); reminders.clearTask(task.id); refresh(); setNotice('أُكملت المهمة.');
                })}>{task.completed ? <Icon name="check"/> : <span className="check-ring"/>}</button>
              <div className="task-content"><bdi>{task.title}</bdi><small>{task.completed ? 'مكتملة' : 'قيد الانتظار'} · {
                task.due_at ? dateFormat(new Date(task.due_at), zone, { dateStyle: 'medium', timeStyle: 'short' }) :
                  task.due_date ? recordedDate(task.due_date) : 'دون موعد'
              }{task.due_at && <> · <bdi>{zone}</bdi></>}</small></div>
              <span className={'priority ' + task.priority}>{priorities[task.priority]}</span>
              <button className="icon-button" aria-label="تعديل المهمة" disabled={!canWrite || busy} onClick={() => setEditor(task)}><Icon name="edit"/></button>
              <button className="icon-button" aria-label="حذف المهمة" disabled={!canWrite || busy} onClick={() => setDeleting(task)}><Icon name="trash"/></button>
            </li>)}</ul> : readState === 'ready' && <div className="empty"><span className="heading-icon"><Icon name="list" size={28}/></span>
              <h3>{Object.values(filters).some(Boolean) ? 'لا توجد مهام مطابقة' : 'لا توجد مهام بعد'}</h3>
              <p>{Object.values(filters).some(Boolean) ? 'جرّب تغيير البحث أو التصفية.' : 'أضف مهمتك الأولى لتبدأ تنظيم يومك.'}</p>
            </div>}
            {!!page?.total && <div className="pagination"><button disabled={offset === 0} onClick={() => setOffset(offset - page.limit)}>السابق</button>
              <span>{number(Math.floor(offset / page.limit) + 1)} من {number(Math.ceil(page.total / page.limit))}</span>
              <button disabled={offset + page.limit >= page.total} onClick={() => setOffset(offset + page.limit)}>التالي</button></div>}
          </section>
        </>}
        {view === 'calendar' && <Suspense fallback={<p role="status">جارٍ فتح التقويم…</p>}>
          <Calendar zone={zone} revision={revision} edit={task => { if (canWrite) setEditor(task); }}/>
        </Suspense>}
        {view === 'bell' && <section className="stack">
          <div className="page-heading"><span className="heading-icon"><Icon name="bell"/></span><div><h1>التذكيرات</h1>
            <p>التنبيهات تعمل أثناء استخدام التطبيق. قد يتعذّر تسليمها عند إغلاقه أو توقف الجهاز.</p></div></div>
          <div className="panel stack"><h2>التذكيرات الفائتة</h2>
            {missedError ? <p role="alert">تعذّر جلب التذكيرات.</p> : missed?.items.length ? <ul className="agenda">{missed.items.map(item =>
              <li key={item.id}><span>تذكير فائت · {dateFormat(new Date(item.scheduled_at), zone, { dateStyle: 'medium', timeStyle: 'short' })}</span>
                <button onClick={() => void execute(async () => { setEditor(await api.details(item.task_id)); })}>عرض المهمة</button></li>
            )}</ul> : <p>{missed ? 'لا توجد تذكيرات فائتة.' : 'جارٍ جلب التذكيرات…'}</p>}
            {missed && missed.total > missed.limit && <div className="pagination">
              <button disabled={!missedOffset} onClick={() => setMissedOffset(missedOffset - missed.limit)}>السابق</button>
              <button disabled={missedOffset + missed.limit >= missed.total} onClick={() => setMissedOffset(missedOffset + missed.limit)}>التالي</button>
            </div>}
          </div></section>}
        {view === 'settings' && <section className="stack">
          <div className="page-heading"><span className="heading-icon"><Icon name="settings"/></span><div><h1>الإعدادات</h1><p>خصّص المظهر والتذكيرات وطريقة عرض المواعيد</p></div></div>
          <div className="panel stack"><h2>المظهر</h2>
            <fieldset><legend>وضع العرض</legend><div className="actions">
              {(Object.entries(modes) as [typeof appearance.mode, string][]).map(([value, label]) => <label className="choice" key={value}>
                <input type="radio" name="theme" checked={appearance.mode === value} onChange={() => setAppearance({ ...appearance, mode: value })}/>{label}</label>)}
            </div></fieldset>
            <fieldset><legend>اللون الأساسي</legend><div className="actions">
              {(Object.entries(accents) as [typeof appearance.accent, string][]).map(([value, label]) => <label className="choice" key={value}>
                <input type="radio" name="accent" checked={appearance.accent === value} onChange={() => setAppearance({ ...appearance, accent: value })}/>
                <span className={'swatch ' + value}/>{label}</label>)}
            </div></fieldset>
          </div>
          <form className="panel stack" onSubmit={event => { event.preventDefault(); void execute(async () => {
            const saved = await api.setZone(draftZone); setZone(saved.display_time_zone); refresh(); setNotice('حُفظت منطقة العرض.');
          }); }}>
            <h2>المواعيد</h2><label>المنطقة الزمنية للعرض<input dir="ltr" list="zones" value={draftZone} required onChange={e => setDraftZone(e.target.value)}/></label>
            <datalist id="zones">{supportedZones().map(item => <option key={item} value={item}/>)}</datalist>
            <button className="primary" disabled={!canWrite || busy}>حفظ منطقة العرض</button>
          </form>
          <div className="panel stack"><h2>التنبيهات</h2><label className="choice"><input type="checkbox" checked={appearance.sound} onChange={e => {
            setAppearance({ ...appearance, sound: e.target.checked }); if (e.target.checked) void reminders.activateSound();
          }}/> تشغيل صوت التذكير</label>
            <button onClick={async () => setNotificationNotice(await reminders.enableNotifications() ? 'سُمح بإشعارات النظام لهذه الجلسة.' : 'إشعارات النظام غير متاحة. ستظل التنبيهات داخل التطبيق.')}
            >السماح بإشعارات النظام</button>{notificationNotice && <p role="status">{notificationNotice}</p>}
          </div>
        </section>}
      </main>
    </div>
    {discardDialog && <Dialog title="إغلاق طلب الإنشاء؟" onClose={() => setDiscardDialog(false)}>
      <p>قد تكون المهمة أُضيفت بالفعل. تحقّق من القائمة قبل إغلاق الطلب وبدء عملية جديدة.</p>
      <div className="actions"><button className="danger" onClick={() => { remember(null); setDiscardDialog(false); refresh(); }}>أغلِق الطلب</button>
        <button onClick={() => setDiscardDialog(false)}>احتفظ بالطلب</button></div></Dialog>}
    {editor && <TaskEditor task={editor === 'new' ? undefined : editor} zone={zone} save={save}
      close={() => { if (!busy) setEditor(undefined); }} disabled={!canWrite || busy || (editor === 'new' && !!operation)}
      reconnect={!canWrite ? refresh : undefined}
      retry={editor === 'new' && operation ? {
        disabled: busy || !canWrite || !canReplay(operation, Date.now()),
        run: () => void execute(() => sendCreate(operation)),
      } : undefined}/>}
    {deleting && <Dialog title="حذف المهمة؟" onClose={() => { if (!busy) setDeleting(undefined); }}
      restoreFocus={() => {
        if (!deleted.current) return null;
        deleted.current = false;
        return document.getElementById('main-content');
      }}>
      <p>ستُحذف مهمة <bdi>{deleting.title}</bdi>. يمكنك التراجع خلال ٣٠ ثانية.</p>
      <div className="actions"><button className="danger" disabled={!canWrite || busy} onClick={() => void execute(async () => {
        const receipt = await api.delete(deleting.id);
        deleted.current = true;
        setUndo(receipt); setDeleting(undefined);
        reminders.clearTask(deleting.id); refresh(); setNotice('حُذفت المهمة.');
      })}>تأكيد الحذف</button><button disabled={busy} onClick={() => setDeleting(undefined)}>إلغاء</button></div>
    </Dialog>}
  </div>;
}
