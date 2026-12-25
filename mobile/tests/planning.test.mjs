import { test } from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import vm from 'node:vm';
import ts from 'typescript';
import { create } from 'zustand';

function moduleAt(path, imports = {}, globals = {}) {
  const code = ts.transpileModule(fs.readFileSync(new URL(path, import.meta.url), 'utf8'), {
    compilerOptions: { module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2022, jsx: ts.JsxEmit.React },
  }).outputText;
  const exports = {};
  vm.runInNewContext(code, { exports, require: (name) => {
    if (!(name in imports)) throw Error(`Unexpected import ${name}`);
    return imports[name];
  }, setTimeout, clearTimeout, Date, Intl, ...globals });
  return exports;
}
const plain = (value) => JSON.parse(JSON.stringify(value));
const types = moduleAt('../src/lib/types.ts');
const planning = moduleAt('../src/lib/planning.ts', { './types': types });

test('hidden values disappear from the screen and from sentences, never from files', () => {
  assert.equal(types.money(4590).replace(/\s/g, ' '), 'R$ 45,90');
  types.setVeiled(true);
  assert.equal(types.money(4590), 'R$ ••••');
  assert.equal(types.veil('Gasta R$ 1.254,90 e R$\u00a013,00. Em 2 vezes.'), 'Gasta R$ •••• e R$ ••••. Em 2 vezes.');
  assert.equal(types.plainMoney(4590).replace(/\s/g, ' '), 'R$ 45,90');
  types.setVeiled(false);
});

test('dates of bills read naturally', () => {
  const today = '2026-12-25';
  assert.deepEqual(['2026-12-25', '2026-12-26', '2026-12-24', '2026-12-20', '2027-01-05'].map((d) => planning.dueTitle(d, today)),
    ['Hoje', 'Amanhã', 'Venceu ontem', 'Venceu há 5 dias', 'terça, 05/01']);
  assert.equal(planning.nextMonthDay(25, today), '2026-12-25');
  assert.equal(planning.nextMonthDay(5, today), '2027-01-05');
  assert.equal(planning.nextMonthDay(31, '2027-02-10'), '2027-02-28');
  assert.equal(planning.nextMonthDay(31, '2027-01-31'), '2027-01-31');
});

test('the calendar has complete weeks starting on Sunday', () => {
  const grid = plain(planning.monthGrid('2026-12'));
  assert.ok(grid.every((week) => week.length === 7));
  assert.equal(grid[0][2], '2026-12-01'); // A Tuesday.
  assert.equal(grid.flat().filter(Boolean).length, 31);
  assert.equal(plain(planning.monthGrid('2028-02')).flat().filter(Boolean).length, 29);
});

test('bill reminders come once per date, before it, without paid or discreet details', () => {
  const { billPlan } = moduleAt('../src/lib/alerts.ts');
  const bill = (title, due_on, extra = {}) => ({ title, due_on, kind: 'expense', status: 'open', amount_cents: 1000, ...extra });
  const bills = [bill('Aluguel', '2026-12-28'), bill('Luz', '2026-12-28'), bill('Água', '2026-12-26'), bill('Internet', '2027-01-10'),
    bill('Pago', '2026-12-29', { status: 'paid' }), bill('Salário', '2026-12-30', { kind: 'income' })];
  const now = new Date('2026-12-25T10:00:00-03:00');
  const plan = (discreet) => plain(billPlan(bills, 1, 9, discreet, now, (c) => `R$ ${c / 100}`));
  assert.deepEqual(plan(false).map((a) => [a.key, a.title, a.body, a.date]), [
    ['2026-12-28', '2 contas vencem amanhã', 'Aluguel, Luz. Total de R$ 20.', '2026-12-27T12:00:00.000Z'],
    ['2027-01-10', 'Internet vence amanhã', 'R$ 10', '2027-01-09T12:00:00.000Z']]);
  assert.ok(!JSON.stringify(plan(true)).match(/Internet|Aluguel|R\$/));
});

test('a failure report keeps places and never words', () => {
  const { framesOf } = moduleAt('../src/lib/frames.ts');
  const hermes = 'TypeError: Pix para Maria 123.456.789-00\n    at render (address at index.android.bundle:1:23456)\n    at anonymous (native)\n    at Home (address at index.android.bundle:1:999)';
  const chrome = 'Error: maria@example.com:80:90 falhou\n    at a.b (https://app.example/_expo/entry-1a.js:2:33)\n    at https://app.example/x.js:4:5';
  const safari = 'save@https://app.example/x.js:7:8\n@https://app.example/x.js:9:10';
  assert.deepEqual(plain(framesOf(hermes)), ['render@bundle:1:23456', 'Home@bundle:1:999']);
  assert.deepEqual(plain(framesOf(chrome)), ['a.b@bundle:2:33', 'anonymous@bundle:4:5']);
  assert.deepEqual(plain(framesOf(safari)), ['save@bundle:7:8', 'anonymous@bundle:9:10']);
  assert.deepEqual(plain(framesOf('Error: a Maria deve 10:20:30')), []);
  assert.deepEqual(plain(framesOf(undefined)), []);
});

test('text is readable in both themes', () => {
  const { palettes } = moduleAt('../src/components/theme.ts', { 'react-native': { StyleSheet: { create: (s) => s } } });
  const light = (hex) => [1, 3, 5].map((i) => parseInt(hex.slice(i, i + 2), 16) / 255)
    .map((c) => (c <= 0.04045 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4)).reduce((sum, c, i) => sum + c * [0.2126, 0.7152, 0.0722][i], 0);
  const ratio = (a, b) => { const [x, y] = [light(a), light(b)].sort((m, n) => n - m); return (x + 0.05) / (y + 0.05); };
  for (const [name, c] of Object.entries(palettes)) {
    const check = (text, back, least) => assert.ok(ratio(c[text], c[back]) >= least, `${name}: ${text} em ${back} ${ratio(c[text], c[back]).toFixed(2)}`);
    for (const back of ['paper', 'surface', 'soft', 'lime', 'pink', 'peach', 'meadow', 'lilac', 'alert']) check('ink', back, 4.5);
    for (const back of ['paper', 'surface', 'soft', 'lime', 'meadow']) check('muted', back, 4.5);
    for (const back of ['paper', 'surface']) for (const text of ['green', 'greenDark', 'danger']) check(text, back, 4.5);
    check('danger', 'alert', 4.5); check('danger', 'lime', 4.5); check('greenDark', 'lime', 4.5);
    for (const back of ['accent', 'dangerFill', 'shade', 'toast']) check('white', back, 4.5);
    check('onAccent', 'accent', 4.5); check('outline', 'surface', 3); check('green', 'track', 3);
  }
});

function lockWith({ success = true, saved = { lock: true, lockAfter: 60 } } = {}) {
  let change; let now = 1_000_000; let ask;
  const imports = {
    react: { useEffect: () => {} }, zustand: { create }, './look': { useLook: { getState: () => saved } }, 'expo-screen-capture': {},
    'react-native': { AppState: { addEventListener: (_, f) => { change = f; return { remove: () => {} }; } }, Platform: { OS: 'android' } },
    'expo-local-authentication': { SecurityLevel: { NONE: 0 }, getEnrolledLevelAsync: async () => 1,
      authenticateAsync: () => new Promise((done) => { ask = () => done({ success }); }) },
  };
  const module = moduleAt('../src/lib/lock.ts', imports, { Date: { now: () => now } });
  module.watchLock();
  return { ...module, go: (state, seconds = 0) => { now += seconds * 1000; change(state); }, answer: () => ask(),
    closed: () => module.useLock.getState().closed };
}

test('the app asks again only after the chosen time away', () => {
  const lock = lockWith();
  lock.go('background'); lock.go('active', 59);
  assert.equal(lock.closed(), false);
  lock.go('background', 5); lock.go('active', 60);
  assert.equal(lock.closed(), true);
  const back = lockWith();
  back.go('background'); back.go('active', -500); // Clock moved back.
  assert.equal(back.closed(), true);
  const off = lockWith({ saved: { lock: false, lockAfter: 0 } });
  off.go('background'); off.go('active', 9999);
  assert.equal(off.closed(), false);
});

test('the camera and the finger prompt do not lock the app by themselves', async () => {
  const lock = lockWith();
  await lock.stepOutside(async () => { lock.go('background'); lock.go('active', 120); });
  assert.equal(lock.closed(), false);
  const pending = lock.confirmOwner('teste');
  lock.go('background'); lock.go('active', 200);
  lock.answer();
  assert.equal(await pending, true);
  assert.equal(lock.closed(), false);
  const long = lockWith();
  await long.stepOutside(async () => { long.go('background'); long.go('active', 301); });
  assert.equal(long.closed(), true);
});

test('a refused finger never opens', async () => {
  const lock = lockWith({ success: false });
  const pending = lock.confirmOwner('teste');
  lock.answer();
  assert.equal(await pending, false);
});
