import assert from 'node:assert/strict';
import { test } from 'node:test';
import { api, ApiError } from '../src/services/api.ts';
import { canReplay, createStorageKey, loadOperation, replayWindow, startOperation } from '../src/services/operations.ts';
import { monthWindow, offsets, recordedDate } from '../src/services/dates.ts';

const draft = { title: 'اختبار TaskFlow', priority: 'medium', due_date: null, reminder: null } as const;
test('unresolved creates retain the canonical key and draft with a bounded lifetime', () => {
  const operation = startOperation(draft, '3066ab04-94ab-4b45-8956-cebc10e7f47d', 5000);
  const storage = { getItem: (key: string) => key === createStorageKey ? JSON.stringify(operation) : null };
  assert.deepEqual(loadOperation(storage), operation);
  assert.equal(canReplay(operation, 5000 + replayWindow - 1), true);
  assert.equal(canReplay(operation, 5000 + replayWindow), false);
  assert.equal(canReplay(operation, 4000), false);
});
test('browser-local API serializes stable key and payload and never invents Origin', async t => {
  const fetcher = t.mock.method(globalThis, 'fetch', async (path: string, init: RequestInit) => {
    assert.equal(path, '/api/v1/tasks');
    const headers = new Headers(init.headers);
    assert.equal(headers.get('Origin'), null);
    assert.equal(headers.get('Idempotency-Key'), '3066ab04-94ab-4b45-8956-cebc10e7f47d');
    assert.deepEqual(JSON.parse(String(init.body)), draft);
    return Response.json({ id: 'task-id' }, { status: 201 });
  });
  for (let attempt = 0; attempt < 2; attempt++) assert.equal((await api.create(draft, '3066ab04-94ab-4b45-8956-cebc10e7f47d')).id, 'task-id');
  assert.equal(fetcher.mock.callCount(), 2);
});
test('raw server errors are excluded, including unsafe request references', async t => {
  t.mock.method(globalThis, 'fetch', async () => Response.json({
    code: 'validation_error', message: 'PRIVATE_RAW',
    details: [{ path: '/body/due_utc_offset', code: 'ambiguous_local_time', message: 'PRIVATE_RAW' }],
  }, { status: 422, headers: { 'X-Request-ID': 'PRIVATE_RAW' } }));
  await assert.rejects(api.create(draft, 'key'), error => {
    assert.ok(error instanceof ApiError);
    assert.match(error.fields['/body/due_utc_offset'], /فرق التوقيت/);
    assert.equal(error.reference, undefined);
    assert.doesNotMatch(error.message, /PRIVATE_RAW/);
    return true;
  });
});
test('deletion consumes the server receipt, and calendar ranges use recorded Gregorian dates', async t => {
  t.mock.method(globalThis, 'fetch', async () => new Response(null, { status: 204,
    headers: { 'Undo-Token': 'token', 'Undo-Until': '2026-12-10T10:00:30Z' } }));
  assert.deepEqual(await api.delete('task'), { taskId: 'task', token: 'token', until: '2026-12-10T10:00:30Z' });
  assert.equal(monthWindow(new Date('2028-02-17T12:00:00Z')).to, '2028-02-29');
  assert.match(recordedDate('2028-02-29'), /فبراير/);
  assert.deepEqual(new Set(offsets('2026-11-01', '01:30', 'America/New_York')), new Set(['-04:00', '-05:00']));
});
