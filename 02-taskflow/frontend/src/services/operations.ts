import type { TaskInput } from '../types.ts';
export const createStorageKey = 'taskflow.create.v1';
export const replayWindow = 24 * 60 * 60 * 1000;
export type CreateOperation = { key: string; payload: TaskInput; startedAt: number };
export function loadOperation(storage: Pick<Storage, 'getItem'>): CreateOperation | null {
  const raw = storage.getItem(createStorageKey);
  if (!raw) return null;
  try {
    const value = JSON.parse(raw);
    return typeof value.key === 'string' && typeof value.payload?.title === 'string' &&
      typeof value.startedAt === 'number' ? value : null;
  } catch { return null; }
}
export function startOperation(payload: TaskInput, key: string, startedAt: number): CreateOperation {
  return { key, payload, startedAt };
}
export function canReplay(operation: CreateOperation, now: number) {
  return now >= operation.startedAt && now - operation.startedAt < replayWindow;
}
