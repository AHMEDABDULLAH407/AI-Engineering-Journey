import { expect, test } from '@playwright/test';
import type { Page } from '@playwright/test';
import { connect } from 'node:net';
import type { Task, Stats } from '../../src/types.ts';

const task: Task = {
  id: 'aaaaaaaa-aaaa-4aaa-aaaa-aaaaaaaaaaaa', title: 'مراجعة TaskFlow', priority: 'medium',
  due_date: '2026-12-15', due_time: null, due_time_zone: null, due_at: null, reminder: null,
  completed: false, completed_at: null, created_at: '2026-12-10T06:00:00Z', updated_at: '2026-12-10T06:00:00Z',
};
type Scenario = { tasks: Task[]; claims: number; failCreate?: boolean; offline?: boolean; keys: string[]; alert?: boolean };
async function fakeApi(page: Page, scenario: Scenario) {
  let removed: Task | undefined;
  await page.route('**/api/v1/**', async route => {
    const request = route.request();
    const url = new URL(request.url());
    const method = request.method();
    const path = url.pathname.slice('/api/v1'.length);
    const list = (items: unknown[]) => ({ items, total: items.length, offset: 0, limit: 25 });
    if (scenario.offline) return route.abort();
    if (path === '/stats') {
      const totals: Stats = { total: scenario.tasks.length, pending: scenario.tasks.filter(row => !row.completed).length,
        completed: scenario.tasks.filter(row => row.completed).length, overdue: 0, time_zone: 'Asia/Riyadh' };
      return route.fulfill({ json: totals });
    }
    if (path === '/tasks' && method === 'GET') return route.fulfill({ json: list(scenario.tasks) });
    if (path === '/tasks' && method === 'POST') {
      scenario.keys.push(request.headers()['idempotency-key']);
      if (scenario.failCreate) { scenario.failCreate = false; return route.abort(); }
      const newTask = { ...task, ...request.postDataJSON() } as Task;
      scenario.tasks = [newTask];
      return route.fulfill({ status: 201, json: newTask });
    }
    if (path.endsWith('/completion')) {
      scenario.tasks[0].completed = true;
      return route.fulfill({ json: scenario.tasks[0] });
    }
    if (path.endsWith('/restoration')) {
      if (removed) scenario.tasks = [removed];
      return route.fulfill({ json: removed });
    }
    if (method === 'PATCH' && path.startsWith('/tasks/')) {
      scenario.tasks[0] = { ...scenario.tasks[0], ...request.postDataJSON() };
      return route.fulfill({ json: scenario.tasks[0] });
    }
    if (method === 'DELETE' && path.startsWith('/tasks/')) {
      removed = scenario.tasks[0];
      scenario.tasks = [];
      return route.fulfill({ status: 204, headers: { 'Undo-Token': task.id, 'Undo-Until': new Date(Date.now() + 30000).toISOString() } });
    }
    if (path === '/reminders/claim') {
      scenario.claims++;
      return route.fulfill({ json: { items: scenario.alert && scenario.claims === 1 ?
        [{ id: task.id, task_id: task.id, scheduled_at: task.created_at }] : [] } });
    }
    if (path.endsWith('/snooze')) return route.fulfill({ json: { id: task.id, task_id: task.id, scheduled_at: task.created_at } });
    if (path === '/reminders') return route.fulfill({ json: list([{ id: task.id, task_id: task.id, scheduled_at: task.created_at, state: 'missed' }]) });
    return route.fulfill({ status: 404, json: { code: 'route_not_found', details: [] } });
  });
}

test('Arabic RTL, no splash progress, keyboard dialog focus, mixed-script editor and persisted theme', async ({ page }) => {
  // An unavailable WAN must not disable the loopback API.
  await page.addInitScript(() => Object.defineProperty(navigator, 'onLine', { value: false }));
  const dashboard = page.waitForResponse('**/api/v1/stats');
  await fakeApi(page, { tasks: [{ ...task }], claims: 0, keys: [] });
  await page.setViewportSize({ width: 320, height: 700 });
  await page.goto('/');
  await dashboard;
  await expect(page.locator('html')).toHaveAttribute('lang', 'ar');
  await expect(page.locator('html')).toHaveAttribute('dir', 'rtl');
  await expect(page.getByRole('progressbar')).toHaveCount(0);
  const add = page.getByRole('button', { name: 'إضافة مهمة' });
  await add.focus();
  await page.keyboard.press('Enter');
  await expect(page.getByLabel('عنوان المهمة')).toBeFocused();
  await page.keyboard.press('Escape');
  await expect(add).toBeFocused();
  await expect(page.locator('bdi').filter({ hasText: task.title })).toHaveCount(1);
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBe(320);
  await page.getByRole('button', { name: 'الإعدادات', exact: true }).click();
  await page.getByRole('radio', { name: 'داكن' }).check();
  await page.getByRole('radio', { name: 'فيروزي' }).check();
  await page.reload();
  await expect(page.locator('html')).toHaveAttribute('data-mode', 'dark');
  await expect(page.locator('html')).toHaveAttribute('data-accent', 'teal');
});

test('failed create preserves draft and key, then edit, complete, delete and undo', async ({ page }) => {
  const scenario: Scenario = { tasks: [], claims: 0, keys: [], failCreate: true };
  await fakeApi(page, scenario);
  await page.goto('/');
  await page.getByRole('button', { name: 'إضافة مهمة' }).click();
  await page.getByLabel('عنوان المهمة').fill('مهمة API');
  await page.getByLabel('نوع الموعد').selectOption('date');
  await page.getByLabel('تاريخ المهمة').fill('2026-12-15');
  await page.getByRole('button', { name: 'حفظ المهمة' }).click();
  const dialog = page.getByRole('dialog');
  await expect(dialog.getByLabel('عنوان المهمة')).toHaveValue('مهمة API');
  await dialog.getByRole('button', { name: 'إعادة الاتصال' }).click();
  await dialog.getByRole('button', { name: 'إعادة محاولة الطلب نفسه' }).click();
  await expect(dialog).toHaveCount(0);
  expect(scenario.keys).toHaveLength(2);
  expect(scenario.keys[0]).toBe(scenario.keys[1]);
  await page.getByRole('button', { name: 'تعديل المهمة' }).click();
  await page.getByLabel('عنوان المهمة').fill('مهمة API محدّثة');
  await page.getByRole('button', { name: 'حفظ المهمة' }).click();
  await expect(page.getByText('مهمة API محدّثة', { exact: true })).toBeVisible();
  await page.getByRole('button', { name: 'إكمال المهمة' }).click();
  await expect(page.getByRole('button', { name: 'مهمة مكتملة' })).toBeDisabled();
  const remove = page.getByRole('button', { name: 'حذف المهمة' });
  await remove.focus();
  await page.keyboard.press('Enter');
  await expect(page.getByRole('dialog', { name: 'حذف المهمة؟' })).toBeVisible();
  await page.keyboard.press('Escape');
  await expect(remove).toBeFocused();
  await page.keyboard.press('Enter');
  await page.getByRole('button', { name: 'تأكيد الحذف' }).click();
  await expect(page.getByText('مهمة API محدّثة', { exact: true })).toHaveCount(0);
  await expect(page.getByRole('main')).toBeFocused();
  await page.getByRole('button', { name: 'تراجع', exact: true }).click();
  await expect(page.getByText('مهمة API محدّثة', { exact: true })).toBeVisible();
});

test('startup recovery, calendar recorded display, timed editor, snooze and missed reminders', async ({ page }) => {
  const scenario: Scenario = { tasks: [], claims: 0, keys: [], offline: true, alert: true };
  await page.emulateMedia({ reducedMotion: 'reduce' });
  await fakeApi(page, scenario);
  await page.goto('/');
  await expect(page.getByText('نظّم وقتك، وحقق أهدافك.', { exact: true })).toBeVisible();
  await expect(page.locator('.splash .brand')).toHaveCSS('animation-name', 'none');
  await expect(page.getByRole('progressbar')).toHaveCount(0);
  scenario.offline = false;
  const now = new Intl.DateTimeFormat('sv-SE', { timeZone: 'Asia/Riyadh', dateStyle: 'short' }).format(new Date());
  scenario.tasks = [{ ...task, due_date: now, due_time: '11:30', due_time_zone: 'Asia/Riyadh' }];
  await page.getByRole('button', { name: 'إعادة المحاولة' }).click();
  await page.getByRole('button', { name: 'تأجيل لمدة ١٠ دقائق' }).click();
  await expect(page.getByText('أُجّل التذكير لمدة ١٠ دقائق.')).toBeVisible();
  await page.getByRole('button', { name: 'التقويم', exact: true }).click();
  await expect(page.getByText('11:30 · Asia/Riyadh')).toBeVisible();
  await page.getByRole('button', { name: task.title }).click();
  await expect(page.getByLabel('وقت المهمة', { exact: true })).toHaveValue('11:30');
  await page.keyboard.press('Escape');
  await page.getByRole('button', { name: 'التذكيرات', exact: true }).click();
  await expect(page.getByText(/تذكير فائت ·/)).toBeVisible();
});

test('foreground polling pauses when hidden and server claim results deduplicate two tabs', async ({ page, context }) => {
  const scenario: Scenario = { tasks: [{ ...task }], claims: 0, keys: [], alert: true };
  await fakeApi(page, scenario);
  await page.clock.install();
  await page.goto('/');
  await expect(page.getByText('حان موعد إحدى مهامك.')).toBeVisible();
  const other = await context.newPage();
  await fakeApi(other, scenario);
  await other.goto('/');
  await expect(other.getByRole('heading', { name: 'لوحة التحكم' })).toBeVisible();
  await expect.poll(() => scenario.claims).toBe(2);
  await expect(other.getByText('حان موعد إحدى مهامك.')).toHaveCount(0);
  await other.close();
  await page.evaluate(() => {
    Object.defineProperty(document, 'visibilityState', { configurable: true, value: 'hidden' });
    document.dispatchEvent(new Event('visibilitychange'));
  });
  await page.clock.runFor(31000);
  expect(scenario.claims).toBe(2);
  await page.evaluate(() => {
    Object.defineProperty(document, 'visibilityState', { configurable: true, value: 'visible' });
    document.dispatchEvent(new Event('visibilitychange'));
  });
  await expect.poll(() => scenario.claims).toBe(3);
  await page.clock.runFor(15000);
  await expect.poll(() => scenario.claims).toBe(4);
});

function contrast(first: number[], second: number[]) {
    function luminance(color: number[]) {
      return color.slice(0, 3).reduce((total, value, index) => {
        const raw = value / 255;
        return total + [0.2126, 0.7152, 0.0722][index] * (raw <= 0.04045 ? raw / 12.92 : ((raw + 0.055) / 1.055) ** 2.4);
      }, 0);
    }
    const values = [luminance(first), luminance(second)].sort((a, b) => b - a);
    return (values[0] + 0.05) / (values[1] + 0.05);
}

test('six accents across both themes preserve text contrast in the touch layout', async ({ browser }) => {
  const context = await browser.newContext({ viewport: { width: 768, height: 980 }, hasTouch: true, reducedMotion: 'reduce' });
  const page = await context.newPage();
  await fakeApi(page, { tasks: [{ ...task }], claims: 0, keys: [] });
  await page.goto('/');
  await page.getByRole('button', { name: 'الإعدادات', exact: true }).tap();
  for (const mode of ['فاتح', 'داكن']) {
    await page.getByRole('radio', { name: mode, exact: true }).check();
    for (const accent of ['بنفسجي', 'نيلي', 'فيروزي', 'أخضر', 'وردي', 'كهرماني']) {
      await page.getByRole('radio', { name: accent, exact: true }).check();
      const colors = await page.getByRole('button', { name: 'حفظ منطقة العرض' }).evaluate(button => {
        const style = getComputedStyle(button);
        const color = (value: string) => value.match(/\d+(?:\.\d+)?/g)?.map(Number) ?? [];
        return [color(style.color), color(style.backgroundColor)];
      });
      expect(contrast(colors[0], colors[1])).toBeGreaterThanOrEqual(4.5);
      const control = await page.getByLabel('المنطقة الزمنية للعرض', { exact: true }).evaluate(input => {
        const style = getComputedStyle(input);
        const color = (value: string) => value.match(/\d+(?:\.\d+)?/g)?.map(Number) ?? [];
        return [color(style.color), color(style.backgroundColor), color(style.borderTopColor)];
      });
      expect(contrast(control[0], control[1])).toBeGreaterThanOrEqual(4.5);
      expect(contrast(control[2], control[1])).toBeGreaterThanOrEqual(3);
    }
  }
  await page.emulateMedia({ colorScheme: 'dark' });
  await page.getByRole('radio', { name: 'حسب الجهاز' }).check();
  await expect.poll(() => page.locator('html').evaluate(html => getComputedStyle(html).colorScheme)).toBe('dark');
  for (const width of [320, 768, 1280]) {
    await page.setViewportSize({ width, height: 980 });
    expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBe(width);
  }
  await context.close();
});

for (const mode of ['light', 'dark']) {
  test(`keyboard, RTL, reduced motion and responsive coverage across all accents in ${mode}`, async ({ page }) => {
    const scenario: Scenario = { tasks: [{ ...task }], claims: 0, keys: [] };
    await fakeApi(page, scenario);
    await page.emulateMedia({ reducedMotion: 'reduce' });
    await page.goto('/');
    await expect(page.getByRole('heading', { name: 'لوحة التحكم' })).toBeVisible();
    for (const accent of ['purple', 'indigo', 'teal', 'green', 'rose', 'amber']) {
      await test.step(accent, async () => {
        await page.evaluate(preferences => localStorage.setItem('taskflow.appearance.v1', JSON.stringify(preferences)),
          { mode, accent, sound: false });
        scenario.offline = true;
        await page.reload();
        const retry = page.getByRole('button', { name: 'إعادة المحاولة' });
        await expect(retry).toBeVisible();
        await expect(page.locator('.splash .brand')).toHaveCSS('animation-name', 'none');
        scenario.offline = false;
        await retry.click();

        const html = page.locator('html');
        await expect(html).toHaveAttribute('lang', 'ar');
        await expect(html).toHaveAttribute('dir', 'rtl');
        await expect(html).toHaveAttribute('data-accent', accent);
        await expect(html).toHaveCSS('color-scheme', mode);
        const heading = page.getByRole('heading', { name: 'لوحة التحكم' });
        await expect(heading).toBeVisible();
        const title = page.locator('bdi').filter({ hasText: task.title });
        await expect(title).toHaveText(task.title);
        await expect(title).toHaveCSS('unicode-bidi', 'isolate');
        await expect(page.getByRole('navigation', { name: 'التنقل الرئيسي' })).toBeVisible();
        await expect(page.getByRole('combobox', { name: 'الحالة', exact: true })).toBeVisible();
        const panelHeading = await page.getByRole('heading', { name: 'مهامي' }).evaluate(element => {
          const style = getComputedStyle(element);
          const rgb = (value: string) => value.match(/\d+(?:\.\d+)?/g)?.map(Number) ?? [];
          return { color: rgb(style.color), surface: rgb(getComputedStyle(element.closest('.panel')!).backgroundColor),
            size: parseFloat(style.fontSize), weight: Number(style.fontWeight) };
        });
        expect(panelHeading.size).toBeGreaterThanOrEqual(18.67);
        expect(panelHeading.weight).toBeGreaterThanOrEqual(700);
        expect(contrast(panelHeading.color, panelHeading.surface)).toBeGreaterThanOrEqual(3);
        for (const width of [320, 768, 1280]) {
          await page.setViewportSize({ width, height: 980 });
          expect(await html.evaluate(node => node.scrollWidth)).toBe(width);
        }

        const complete = page.getByRole('button', { name: 'إكمال المهمة' });
        const edit = page.getByRole('button', { name: 'تعديل المهمة' });
        await complete.focus();
        await page.keyboard.press('Tab');
        await expect(edit).toBeFocused();
        const focus = await edit.evaluate(button => {
          const style = getComputedStyle(button);
          const panel = button.closest('.panel');
          const rgb = (value: string) => value.match(/\d+(?:\.\d+)?/g)?.map(Number) ?? [];
          return {
            outline: rgb(style.outlineColor), surface: rgb(getComputedStyle(panel!).backgroundColor),
            width: parseFloat(style.outlineWidth), style: style.outlineStyle,
          };
        });
        expect(focus.style).toBe('solid');
        expect(focus.width).toBeGreaterThanOrEqual(2);
        expect(contrast(focus.outline, focus.surface)).toBeGreaterThanOrEqual(3);
        await page.keyboard.press('Enter');
        const dialog = page.getByRole('dialog', { name: 'تعديل المهمة' });
        await expect(dialog.getByRole('textbox', { name: 'عنوان المهمة' })).toBeFocused();
        await page.keyboard.press('Escape');
        await expect(dialog).toHaveCount(0);
        await expect(edit).toBeFocused();
      });
    }
  });
}

test('built UI reaches isolated PostgreSQL through the actual loopback proxy', async ({ page, request }) => {
  test.skip(process.env.TASKFLOW_REAL_API !== '1', 'Requires a migrated TaskFlow test database');
  // This smoke test uses real API reads and rejected writes. Claiming is
  // covered separately by the PostgreSQL suite.
  await page.route('**/api/v1/reminders/claim', route => route.fulfill({ json: { items: [] } }));
  const external: string[] = [];
  page.on('request', outgoing => {
    if (!outgoing.url().startsWith('http://127.0.0.1:5173/')) external.push(outgoing.url());
  });
  const statistics = page.waitForResponse('**/api/v1/stats');
  const document = await page.goto('/');
  expect(document?.headers()['content-security-policy']).toContain("script-src 'self'");
  expect(document?.headers()['x-content-type-options']).toBe('nosniff');
  expect(document?.headers()['x-frame-options']).toBe('DENY');
  expect(document?.headers()['content-encoding']).toBe('gzip');
  expect((await statistics).status()).toBe(200);
  await expect(page.getByRole('heading', { name: 'لوحة التحكم' })).toBeVisible();
  const accepted = await page.evaluate(async () => {
    const response = await fetch('/api/v1/tasks', {
      method: 'POST', headers: { 'Content-Type': 'application/json', 'Idempotency-Key': crypto.randomUUID() },
      body: '{}',
    });
    return { status: response.status, code: (await response.json()).code, id: response.headers.get('X-Request-ID') };
  });
  expect(accepted).toMatchObject({ status: 422, code: 'validation_error' });
  expect(accepted.id).toMatch(/^[a-f0-9-]{36}$/);
  const foreignOrigin = await request.post('/api/v1/tasks', { headers: {
    Origin: 'http://127.0.0.1:9999', 'X-Forwarded-Host': '127.0.0.1:5173',
  }, data: {} });
  expect(foreignOrigin.status()).toBe(403);
  expect(foreignOrigin.headers()['access-control-allow-origin']).toBeUndefined();
  const foreignHost = await request.get('/api/v1/stats', { headers: { Host: 'invalid.test' } });
  expect(foreignHost.status()).toBe(400);
  const invalidOrigin = await request.post('/api/v1/tasks', { data: {} });
  expect(invalidOrigin.status()).toBe(403);
  const preflight = await request.fetch('/api/v1/tasks', { method: 'OPTIONS', headers: {
    Origin: 'http://127.0.0.1:9999', 'Access-Control-Request-Method': 'POST',
  } });
  expect(preflight.headers()['access-control-allow-origin']).toBeUndefined();
  expect((await request.get('/package-lock.json')).status()).toBe(404);
  async function rawStatus(rawHeaders: string) {
    return new Promise<string>((resolve, reject) => {
      const socket = connect(5173, '127.0.0.1', () => {
        socket.write('GET /api/v1/stats HTTP/1.0\r\n' + rawHeaders + '\r\n');
      });
      socket.setTimeout(3000, () => socket.destroy(new Error('Proxy response timed out')));
      socket.on('error', reject);
      socket.once('data', data => { resolve(String(data).split('\r\n')[0]); socket.destroy(); });
    });
  }
  expect(await rawStatus('')).toContain('400');
  expect(await rawStatus('Host: 127.0.0.1:5173\r\nHost: 127.0.0.1:5173\r\n')).toContain('400');
  expect(external).toEqual([]);
});

test('timed scheduling offers DST disambiguation without losing the draft', async ({ page }) => {
  const scenario: Scenario = { tasks: [], claims: 0, keys: [] };
  await fakeApi(page, scenario);
  await page.route('**/api/v1/tasks', async route => {
    if (route.request().method() !== 'POST') return route.fallback();
    const payload = route.request().postDataJSON();
    if (!payload.due_utc_offset) return route.fulfill({ status: 422, json: {
      code: 'validation_error', message: 'Internal details must never be shown',
      details: [{ path: '/body/due_utc_offset', code: 'ambiguous_local_time' }],
    } });
    expect(payload.due_utc_offset).toBe('-05:00');
    return route.fallback();
  });
  await page.goto('/');
  await page.getByRole('button', { name: 'إضافة مهمة' }).click();
  await page.getByLabel('عنوان المهمة').fill('اختبار الموعد الملتبس');
  await page.getByLabel('نوع الموعد').selectOption('time');
  await page.getByLabel('تاريخ المهمة').fill('2026-11-01');
  await page.getByLabel('وقت المهمة', { exact: true }).fill('01:30');
  await page.getByLabel('المنطقة الزمنية', { exact: true }).fill('America/New_York');
  await page.getByRole('button', { name: 'حفظ المهمة' }).click();
  await expect(page.getByText(/يقع الوقت مرتين/)).toBeVisible();
  await page.locator('#due-offset').selectOption('-05:00');
  await page.getByRole('button', { name: 'حفظ المهمة' }).click();
  await expect(page.getByText('اختبار الموعد الملتبس', { exact: true })).toBeVisible();
  await expect(page.getByText('Internal details must never be shown')).toHaveCount(0);
});

test('lost response after commit replays across reload and user-entered markup remains text', async ({ page }) => {
  const scenario: Scenario = { tasks: [], claims: 0, keys: [] };
  const title = 'مهمة <img src=x onerror=alert(1)>';
  await fakeApi(page, scenario);
  await page.route('**/api/v1/tasks', async route => {
    const request = route.request();
    if (request.method() !== 'POST') return route.fallback();
    scenario.keys.push(request.headers()['idempotency-key']);
    if (scenario.keys.length === 1) {
      scenario.tasks = [{ ...task, ...request.postDataJSON() }];
      return route.abort();
    }
    expect(scenario.keys[1]).toBe(scenario.keys[0]);
    expect(request.postDataJSON().title).toBe(title);
    return route.fulfill({ status: 201, json: scenario.tasks[0] });
  });
  await page.goto('/');
  await page.getByRole('button', { name: 'إضافة مهمة' }).click();
  await page.getByLabel('عنوان المهمة').fill(title);
  await page.getByRole('button', { name: 'حفظ المهمة' }).click();
  await expect(page.getByRole('dialog').getByText(/تعذّر الاتصال/)).toBeVisible();
  await page.reload();
  await expect(page.getByText('طلب إنشاء قيد التحقق')).toBeVisible();
  await page.getByRole('button', { name: 'إعادة محاولة الطلب نفسه' }).click();
  await expect(page.getByText('طلب إنشاء قيد التحقق')).toHaveCount(0);
  await expect(page.locator('bdi').filter({ hasText: title })).toHaveCount(1);
  await expect(page.locator('img[src="x"]')).toHaveCount(0);
  expect(scenario.keys).toHaveLength(2);
});
