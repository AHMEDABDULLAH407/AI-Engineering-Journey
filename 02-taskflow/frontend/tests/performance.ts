import { chromium, type Locator, type Page } from '@playwright/test';
import { writeFile } from 'node:fs/promises';
import { setTimeout as wait } from 'node:timers/promises';

const base = 'http://127.0.0.1:5173';
const prefix = '[TF4BENCH] ';
const count = 20;
const flags = process.argv.slice(2);
const throttled = flags.includes('--throttle');
const resourcesOnly = flags.includes('--resources-only');
const actionsOnly = flags.includes('--actions-only');
const log = flags.find(flag => !flag.startsWith('--')) ?? '.npm-cache/phase4-performance.json';
const claims = new Set<string>();

function summarize(values: number[]) {
  const sorted = [...values].sort((a, b) => a - b);
  return { count: values.length, median: sorted[Math.ceil(values.length / 2) - 1], p75: sorted[Math.ceil(values.length * 0.75) - 1] };
}

async function painted(page: Page) {
  return page.evaluate(() => new Promise<number>(resolve =>
    requestAnimationFrame(() => requestAnimationFrame(() => resolve(performance.now())))));
}

async function action(page: Page, target: Locator, execute: () => Promise<void>, settled: () => Promise<unknown>) {
  await target.evaluate(element => {
    const record = () => {
      const time = performance.now();
      performance.clearMarks('taskflow-input');
      performance.mark('taskflow-input', { startTime: time });
      requestAnimationFrame(() => requestAnimationFrame(() => {
        performance.clearMarks('taskflow-feedback');
        performance.mark('taskflow-feedback');
      }));
    };
    element.addEventListener(element instanceof HTMLSelectElement ? 'change' : 'click', record, { once: true, capture: true });
  });
  await execute();
  await settled();
  await page.waitForFunction(() => performance.getEntriesByName('taskflow-feedback').length > 0);
  const end = await painted(page);
  return page.evaluate(end => {
    const input = performance.getEntriesByName('taskflow-input').at(-1)!.startTime;
    const feedback = performance.getEntriesByName('taskflow-feedback').at(-1)!.startTime;
    performance.clearMarks('taskflow-feedback');
    return { feedback: feedback - input, settled: end - input };
  }, end);
}

async function pageFor(mode: string, target = browser) {
  const context = await target.newContext({ colorScheme: mode === 'dark' ? 'dark' : 'light' });
  const page = await context.newPage();
  page.on('request', request => {
    if (request.url() === base + '/api/v1/reminders/claim' && request.method() === 'POST') {
      claims.add(request.postDataJSON().claim_id);
    }
  });
  await page.addInitScript(() => {
    const measure = { shift: 0 };
    Object.defineProperty(window, 'taskflowMeasure', { value: measure });
    new PerformanceObserver(list => {
      for (const entry of list.getEntries() as (PerformanceEntry & { hadRecentInput: boolean; value: number })[]) {
        if (!entry.hadRecentInput) measure.shift += entry.value;
      }
    }).observe({ type: 'layout-shift', buffered: true });
  });
  const cdp = await context.newCDPSession(page);
  await cdp.send('Network.enable');
  await cdp.send('Network.setCacheDisabled', { cacheDisabled: true });
  await cdp.send('Performance.enable');
  if (throttled) {
    await cdp.send('Emulation.setCPUThrottlingRate', { rate: 4 });
    await cdp.send('Network.emulateNetworkConditions', {
      offline: false, latency: 40, downloadThroughput: 1250000, uploadThroughput: 250000,
    });
  }
  return { context, page, cdp };
}

if (process.env.TASKFLOW_API_TARGET !== 'test') throw new Error('Benchmark requires an isolated API process');
const seed = await fetch(base + '/api/v1/tasks?limit=1');
if (!seed.ok) throw new Error('Isolated test service unavailable');
const fixture = await seed.json();
if (fixture.total !== 500 || fixture.items[0]?.title !== prefix + 'مهمة TaskFlow 000') {
  throw new Error('Unexpected test service fixture');
}
const browser = await chromium.launch({
  executablePath: process.env.TASKFLOW_BROWSER_EXECUTABLE || undefined,
});
const result: Record<string, unknown> = { browser: browser.version(), throttled };
function checkpoint() {
  return writeFile(log, JSON.stringify(result, null, 2) + '\n');
}
async function observeResources(hidden: boolean, target = browser) {
  const { context, page, cdp } = await pageFor('light', target);
  try {
    let polls = 0;
    let blocked = 0;
    await context.route(url => url.origin !== base, route => { blocked++; return route.abort(); });
    page.on('request', request => { if (request.url() === base + '/api/v1/reminders/claim') polls++; });
    await page.goto(base);
    await page.getByRole('button', { name: 'إضافة مهمة' }).waitFor();
    let visibility = await page.evaluate(() => document.visibilityState);
    let simulated = false;
    if (hidden) {
      const foreground = await context.newPage();
      await foreground.bringToFront();
      visibility = await page.evaluate(() => document.visibilityState);
      if (visibility !== 'hidden') {
        simulated = true;
        await page.evaluate(() => {
          Object.defineProperty(document, 'visibilityState', { configurable: true, value: 'hidden' });
          document.dispatchEvent(new Event('visibilitychange'));
        });
      }
    }
    const observations = [];
    const startPolls = polls;
    for (let minute = 0; minute <= 5; minute++) {
      if (minute) await wait(60000);
      await cdp.send('HeapProfiler.collectGarbage');
      const { metrics } = await cdp.send('Performance.getMetrics');
      observations.push({ minute, polls: polls - startPolls, blocked, ...Object.fromEntries(metrics.filter(item =>
        ['JSHeapUsedSize', 'TaskDuration', 'ScriptDuration'].includes(item.name)
      ).map(item => [item.name, item.value])) });
    }
    return { initialVisibility: visibility, simulated, observations };
  } finally { await context.close(); }
}
try {
  if (resourcesOnly) {
    const secondBrowser = await chromium.launch({
      executablePath: process.env.TASKFLOW_BROWSER_EXECUTABLE || undefined,
    });
    try {
      result.resources = await Promise.all([observeResources(false), observeResources(true, secondBrowser)]);
      await checkpoint();
    } finally { await secondBrowser.close(); }
  }
  for (const mode of resourcesOnly || actionsOnly ? [] : ['light', 'dark']) {
    const samples = [];
    for (let index = 0; index < count; index++) {
      const { context, page } = await pageFor(mode);
      try {
        const list = page.waitForResponse(response => response.url().includes('/api/v1/tasks?') && response.ok());
        const stats = page.waitForResponse(response => response.url().endsWith('/api/v1/stats') && response.ok());
        await page.goto(base, { waitUntil: 'domcontentloaded' });
        const first = await (await list).json();
        const totals = await (await stats).json();
        if (first.total !== 500 || totals.total !== 500 || totals.time_zone !== 'Asia/Riyadh' ||
            !first.items.every((task: { title: string }) => task.title.startsWith(prefix))) {
          throw new Error('Unexpected fixture identity; no benchmark writes allowed');
        }
        await page.getByRole('button', { name: 'إضافة مهمة' }).waitFor();
        await page.evaluate(() => document.fonts.ready);
        const ready = await painted(page);
        const transfer = await page.evaluate(() => {
          const navigation = performance.getEntriesByType('navigation')[0] as PerformanceNavigationTiming;
          const entries = performance.getEntriesByType('resource') as PerformanceResourceTiming[];
          const api = entries.filter(entry => entry.name.includes('/api/'));
          return {
            frontend: navigation.encodedBodySize + entries.filter(entry => !entry.name.includes('/api/'))
              .reduce((total, entry) => total + entry.encodedBodySize, 0),
            fonts: entries.filter(entry => entry.name.endsWith('.woff2'))
              .reduce((total, entry) => total + entry.encodedBodySize, 0),
            shift: (window as unknown as { taskflowMeasure: { shift: number } }).taskflowMeasure.shift,
            api: api.reduce((total, entry) => total + entry.encodedBodySize, 0),
            backend: Math.max(...api.filter(entry => entry.name.includes('/tasks?') || entry.name.endsWith('/stats'))
              .map(entry => entry.duration)),
          };
        });
        samples.push({ ready, ...transfer });
      } finally { await context.close(); }
    }
    result[mode] = { startup: summarize(samples.map(x => x.ready)), transfer: samples[0],
      apiLatency: summarize(samples.map(x => x.backend)), samples };
    await checkpoint();
  }

  for (const mode of resourcesOnly || flags.includes('--startup-only') ? [] : ['light', 'dark']) {
    const { context, page, cdp } = await pageFor(mode);
    const actions: Record<string, { feedback: number; settled: number }[]> = {};
    async function sample(name: string, target: Locator, done: () => Promise<unknown>, click = () => target.click()) {
      (actions[name] ??= []).push(await action(page, target, click, done));
    }
    try {
      await page.goto(base);
      for (let index = 0; index < count; index++) {
        const title = prefix + mode + ' run ' + index;
        const dialog = page.getByRole('dialog');
        const list = page.getByRole('list').filter({ has: page.getByText(title, { exact: true }) });
        const row = list.getByRole('listitem').filter({ hasText: title });
        const editor = page.getByRole('button', { name: 'إضافة مهمة' });
        await sample('editor', editor, () => dialog.waitFor());
        await dialog.getByLabel('عنوان المهمة').fill(title);
        await sample('save', dialog.getByRole('button', { name: 'حفظ المهمة' }), () => row.waitFor());
        await sample('complete', row.getByRole('button', { name: 'إكمال المهمة' }), () =>
          row.getByRole('button', { name: 'مهمة مكتملة' }).waitFor());
        await row.getByRole('button', { name: 'حذف المهمة' }).click();
        await sample('delete', dialog.getByRole('button', { name: 'تأكيد الحذف' }), () => row.waitFor({ state: 'detached' }));
        await sample('undo', page.getByRole('button', { name: 'تراجع', exact: true }), () => row.waitFor());
        const filter = page.getByLabel('الحالة', { exact: true });
        await sample('filter', filter, () => row.waitFor({ state: 'detached' }), () => filter.selectOption('pending').then(() => {}));
        await filter.selectOption('');
        await row.waitFor();
      }

      const memory = [];
      for (let index = 0; index <= 3; index++) {
        await cdp.send('HeapProfiler.collectGarbage');
        const metrics = await cdp.send('Performance.getMetrics');
        memory.push(Object.fromEntries(metrics.metrics.filter(item =>
          ['JSHeapUsedSize', 'TaskDuration', 'ScriptDuration'].includes(item.name)
        ).map(item => [item.name, item.value])));
        if (index === 3) break;
        await page.getByRole('button', { name: 'التقويم', exact: true }).click();
        await page.getByRole('heading', { name: 'جدول الشهر' }).waitFor();
        await page.getByRole('button', { name: 'لوحة التحكم', exact: true }).click();
        await page.getByRole('heading', { name: 'لوحة التحكم' }).waitFor();
      }
      result[mode + 'Actions'] = Object.fromEntries(Object.entries(actions).map(([name, values]) => [name, {
        feedback: summarize(values.map(value => value.feedback)), settled: summarize(values.map(value => value.settled)), samples: values,
      }]));
      result[mode + 'Resources'] = memory;
      await checkpoint();
    } finally { await context.close(); }
  }
  console.log('Recorded startup, action, transfer, API latency and renderer metrics');
} finally {
  await browser.close();
  await writeFile(log + '.claims.json', JSON.stringify([...claims]));
}
