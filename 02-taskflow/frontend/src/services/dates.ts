export const dateFormat = (date: Date, zone = 'UTC', options: Intl.DateTimeFormatOptions = {}) =>
  new Intl.DateTimeFormat('ar-SA-u-ca-gregory', { timeZone: zone, ...options }).format(date);

export function calendarDate(day: string) {
  return new Date(day + 'T12:00:00Z');
}
export function recordedDate(day: string) {
  return dateFormat(calendarDate(day), 'UTC', { dateStyle: 'long' });
}
export function monthWindow(date: Date) {
  const first = new Date(date);
  first.setUTCDate(1);
  const last = new Date(first);
  last.setUTCMonth(last.getUTCMonth() + 1);
  last.setUTCDate(0);
  return { first, last, from: first.toISOString().slice(0, 10), to: last.toISOString().slice(0, 10) };
}

let zoneOptions: readonly string[] | undefined;
export function supportedZones() {
  return zoneOptions ??= [...new Set(['Asia/Riyadh', 'UTC', ...(Intl.supportedValuesOf?.('timeZone') ?? [])])];
}
export function offsets(day: string, clock: string, zone: string): string[] {
  const wall = Date.parse(day + 'T' + clock + ':00Z');
  if (!Number.isFinite(wall)) return [];
  try {
    const formatter = new Intl.DateTimeFormat('en-GB', {
      timeZone: zone, timeZoneName: 'longOffset', hour: '2-digit',
    });
    return [...new Set([-36, -12, 0, 12, 36].map(hours => {
      const label = formatter.formatToParts(new Date(wall + hours * 3600000)).find(part => part.type === 'timeZoneName')?.value;
      return label === 'GMT' ? '+00:00' : label?.replace(/^GMT/, '') ?? '';
    }).filter(offset => /^[+-]\d{2}:\d{2}$/.test(offset)))];
  } catch { return []; }
}
