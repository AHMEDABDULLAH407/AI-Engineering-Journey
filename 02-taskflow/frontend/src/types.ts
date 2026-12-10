export type Priority = 'low' | 'medium' | 'high';
export const priorities = { low: 'منخفضة', medium: 'متوسطة', high: 'عالية' };
export type ReminderConfig = { mode: 'relative'; offset_minutes: number } |
  { mode: 'explicit'; date: string; time: string; time_zone: string; utc_offset?: string };
export type TaskInput = {
  title: string; priority: Priority; due_date: string | null; due_time?: string;
  due_time_zone?: string; due_utc_offset?: string; reminder: ReminderConfig | null;
};
export type Task = Omit<TaskInput, 'due_time' | 'due_time_zone'> & {
  id: string; completed: boolean; due_time: string | null; due_time_zone: string | null;
  due_at: string | null; completed_at: string | null; created_at: string; updated_at: string;
};
export type Page<T> = { items: T[]; total: number; limit: number; offset: number };
export type Stats = { total: number; pending: number; completed: number; overdue: number; time_zone: string };
export type Occurrence = { id: string; task_id: string; scheduled_at: string; state?: string };
export type Undo = { taskId: string; token: string; until: string };
export type Filters = Partial<Record<'q' | 'status' | 'priority' | 'due_from' | 'due_to', string>>;
export type Preferences = { display_time_zone: string };
