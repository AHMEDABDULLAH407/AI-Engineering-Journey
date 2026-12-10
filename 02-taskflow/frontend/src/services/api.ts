import type { Filters, Occurrence, Page, Preferences, Stats, Task, TaskInput, Undo } from '../types.ts';

const messages: Record<string, string> = {
  validation_error: 'راجع الحقول المحددة وحاول مرة أخرى.',
  task_not_found: 'هذه المهمة غير متاحة.',
  undo_unavailable: 'انتهت مهلة التراجع أو تغيّرت حالة المهمة.',
  reminder_unavailable: 'لم يعد هذا التذكير متاحًا.',
  idempotency_conflict: 'تعارض طلب الإنشاء مع محاولة سابقة. تحقّق من قائمة المهام أولًا.',
  unavailable: 'تعذّر الاتصال بالخدمة المحلية. تحقّق من تشغيلها وحاول مرة أخرى.',
  unexpected: 'تعذّر إتمام الطلب. حاول مرة أخرى.',
};
const detailMessages: Record<string, string> = {
  missing: 'هذا الحقل مطلوب.',
  invalid_length: 'تحقّق من طول القيمة.',
  invalid_range: 'تحقّق من ترتيب التاريخين.',
  ambiguous_local_time: 'يقع الوقت مرتين بسبب تغيير التوقيت. اختر فرق التوقيت.',
  invalid_utc_offset: 'اختر فرق توقيت يطابق هذا الوقت.',
  nonexistent_local_time: 'هذا الوقت غير موجود بسبب تغيير التوقيت. اختر وقتًا آخر.',
  utc_instant_out_of_range: 'هذا الموعد خارج النطاق المدعوم.',
};

export class ApiError extends Error {
  readonly status: number;
  readonly fields: Record<string, string>;
  readonly reference?: string;

  constructor(status: number, code: string, fields: Record<string, string> = {}, reference?: string) {
    super(Object.hasOwn(messages, code) ? messages[code] : messages.unexpected);
    this.status = status;
    this.fields = fields;
    this.reference = reference;
  }
}

async function request<T>(path: string, init: RequestInit = {}, decode?: (response: Response) => Promise<T>): Promise<T> {
  let response;
  try {
    const timeout = AbortSignal.timeout(12000);
    const signal = init.signal ? AbortSignal.any([init.signal, timeout]) : timeout;
    response = await fetch('/api/v1' + path, { ...init, signal, cache: 'no-store', redirect: 'error' });
  } catch (error) {
    if (init.signal?.aborted) throw error;
    throw new ApiError(0, 'unavailable');
  }
  if (!response.ok) {
    const problem = await response.json().catch(() => null);
    const fields: Record<string, string> = Object.create(null);
    for (const detail of Array.isArray(problem?.details) ? problem.details : []) {
      if (typeof detail?.path === 'string' && typeof detail?.code === 'string') {
        fields[detail.path] = Object.hasOwn(detailMessages, detail.code) ? detailMessages[detail.code] : 'القيمة غير صالحة.';
      }
    }
    const header = response.headers.get('X-Request-ID');
    const reference = header && /^[\da-f-]{36}$/i.test(header) ? header : undefined;
    throw new ApiError(response.status, typeof problem?.code === 'string' ? problem.code : 'unavailable', fields, reference);
  }
  try {
    return await (decode ? decode(response) : response.json());
  } catch {
    throw new ApiError(0, 'unavailable');
  }
}

function write(method: string, body?: unknown, key?: string): RequestInit {
  const headers = new Headers();
  if (body !== undefined) headers.set('Content-Type', 'application/json');
  if (key) headers.set('Idempotency-Key', key);
  return { method, headers, body: body === undefined ? undefined : JSON.stringify(body) };
}

export const api = {
  list(filters: Filters, offset: number, signal?: AbortSignal, limit = 25) {
    const query = new URLSearchParams({ offset: String(offset), limit: String(limit) });
    for (const [key, value] of Object.entries(filters)) if (value) query.set(key, value);
    return request<Page<Task>>('/tasks?' + query, { signal });
  },
  stats: (signal?: AbortSignal) => request<Stats>('/stats', { signal }),
  details: (id: string, signal?: AbortSignal) => request<Task>('/tasks/' + encodeURIComponent(id), { signal }),
  create: (body: TaskInput, key: string) => request<Task>('/tasks', write('POST', body, key)),
  edit: (id: string, body: Partial<TaskInput>) => request<Task>('/tasks/' + encodeURIComponent(id), write('PATCH', body)),
  complete: (id: string) => request<Task>('/tasks/' + encodeURIComponent(id) + '/completion', write('PUT')),
  delete: (id: string) => request<Undo>('/tasks/' + encodeURIComponent(id), write('DELETE'), async response => {
    const token = response.headers.get('Undo-Token');
    const until = response.headers.get('Undo-Until');
    if (!token || !until || !Number.isFinite(Date.parse(until))) throw new Error();
    return { taskId: id, token, until };
  }),
  undo: (undo: Undo) => request<Task>('/tasks/' + encodeURIComponent(undo.taskId) + '/restoration', write('PUT', { deletion_id: undo.token })),
  preferences: (signal?: AbortSignal) => request<Preferences>('/preferences', { signal }),
  setZone: (zone: string) => request<Preferences>('/preferences', write('PATCH', { display_time_zone: zone })),
  missed: (signal?: AbortSignal, offset = 0) => request<Page<Occurrence>>('/reminders?state=missed&offset=' + offset, { signal }),
  claim: (id: string, signal: AbortSignal) => request<{ items: Occurrence[] }>('/reminders/claim', { ...write('POST', { claim_id: id }), signal }),
  snooze: (id: string) => request<Occurrence>('/reminders/' + encodeURIComponent(id) + '/snooze', write('PUT')),
};
