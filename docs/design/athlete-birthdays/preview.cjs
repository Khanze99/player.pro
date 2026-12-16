// Isolated render of the real PlayerRow/BirthdayBadge/Icons with synthetic data.
// Does not start Expo, access accounts or call an API. Temporary server closes in finally.
const fs = require('node:fs');
const http = require('node:http');
const path = require('node:path');
const { createRequire } = require('node:module');
const root = path.resolve(__dirname, '../../..');
const mobileRequire = createRequire(path.join(root, 'mobile/package.json'));
const ts = mobileRequire('typescript');
const React = mobileRequire('react');
const { renderToStaticMarkup } = mobileRequire('react-dom/server');
const RN = mobileRequire('react-native-web');
const { chromium } = mobileRequire('playwright');
const h = React.createElement;
const cache = new Map();
const svg = { __esModule: true };
for (const name of ['Svg', 'Circle', 'Defs', 'Line', 'Path', 'Rect', 'Polyline', 'Polygon', 'Ellipse']) {
  const tag = name === 'Svg' ? 'svg' : name.toLowerCase();
  svg[name === 'Svg' ? 'default' : name] = ({ children, ...props }) => h(tag, props, children);
}
let themeModule;
let labels;
function load(relative) {
  const file = path.join(root, relative);
  if (cache.has(file)) return cache.get(file).exports;
  const module = { exports: {} };
  cache.set(file, module);
  const requireSource = (name) => {
    if (name === 'react') return React;
    if (name === 'react/jsx-runtime') return mobileRequire(name);
    if (name === 'react-native') return RN;
    if (name === 'react-native-svg') return svg;
    if (name === '@/theme') return themeModule;
    if (name === 'expo-router') return { useRouter: () => ({ push() {} }) };
    if (name === 'react-i18next') return { useTranslation: () => ({
      t: (key) => key.split('.').reduce((value, part) => value?.[part], labels) ?? key,
      i18n: { language: 'ru' },
    }) };
    if (['@tanstack/react-query', '@/api/hooks', '@/auth/activeTeam'].includes(name)) return {};
    if (name.startsWith('@/components/')) {
      const component = name.slice('@/components/'.length);
      if (['BirthdayBadge', 'Icons'].includes(component)) return load(`mobile/src/components/${component}.tsx`);
      // CoachHome itself is not mounted: these siblings are unused by PlayerRow.
      return {};
    }
    throw new Error(`Unexpected dependency: ${name}`);
  };
  const js = ts.transpileModule(fs.readFileSync(file, 'utf8'), { compilerOptions: {
    jsx: ts.JsxEmit.ReactJSX, module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2020, esModuleInterop: true,
  } }).outputText;
  new Function('module', 'exports', 'require', js)(module, module.exports, requireSource);
  return module.exports;
}
const tokens = load('mobile/src/theme/tokens.ts');
const theme = tokens.defaultTheme;
themeModule = { ...tokens, useTheme: () => theme, useStyles: (factory) => RN.StyleSheet.create(factory(theme)) };
labels = load('mobile/src/i18n/ru.ts').default;
const { PlayerRow } = load('mobile/src/components/CoachHome.tsx');
const base = {
  position: null, readiness: 82, readiness_zone: 'green', acwr: 1.02, load_zone: 'optimal',
  daily_load: 0, load_7d: 100, performance_7d: null, availability: 'full', availability_percent: 100,
  wellness_filled: true, active_injury: false, hr_flag: false, has_pain_points: false, on_period: false,
};
const players = [
  { ...base, athlete_id: 'demo-01', name: 'Демо Игрок 01', readiness: 48, readiness_zone: 'red', active_injury: true, availability: 'unavailable', acwr: 1.57, load_zone: 'high_risk' },
  { ...base, athlete_id: 'demo-02', name: 'Демо Игрок 02', is_birthday: true },
  { ...base, athlete_id: 'demo-03', name: 'Демонстрационный Игрок с длинным именем', is_birthday: true, has_pain_points: true },
];
function Preview() {
  return h(RN.View, { style: { backgroundColor: theme.bg, padding: 20, minHeight: 470, gap: 20 } },
    h(RN.View, { style: { gap: 8 } },
      h(RN.Text, { style: { color: theme.brandOn, fontFamily: theme.font.semibold, fontSize: 11, letterSpacing: 1.4 } }, 'PLAYERPRO · ПРЕВЬЮ'),
      h(RN.Text, { style: { color: theme.text, fontFamily: theme.font.bold, fontSize: 24 } }, 'Состояние состава'),
      h(RN.Text, { style: { color: theme.textMuted, fontFamily: theme.font.regular, fontSize: 12 } }, 'Понедельник, 14 декабря')),
    h(RN.View, { style: { backgroundColor: theme.surface, borderRadius: theme.radius.card, borderWidth: 1, borderColor: theme.border } },
      ...players.map((player, index) => h(PlayerRow, { key: player.athlete_id, player, last: index === players.length - 1, isToday: true }))),
    h(RN.Text, { style: { color: theme.textMuted, fontFamily: theme.font.regular, fontSize: 11, lineHeight: 17 } },
      'Превью реального компонента состава.\nВсе имена и показатели вымышлены.'));
}
RN.AppRegistry.registerComponent('BirthdayPreview', () => Preview);
const app = RN.AppRegistry.getApplication('BirthdayPreview');
// Render before collecting RNW style sheet to include the actual row styles.
const body = renderToStaticMarkup(app.element);
const allStyles = renderToStaticMarkup(app.getStyleElement());
const aliases = Object.entries({ Inter_400Regular: ['inter', 400], Inter_500Medium: ['inter', 500], Inter_600SemiBold: ['inter', 600], Inter_700Bold: ['inter', 700], Unbounded_600SemiBold: ['unbounded', 600] }).map(([alias, [font, weight]]) =>
  ['cyrillic', 'latin'].map((subset) => `@font-face{font-family:"${alias}";src:url(/fonts/${font}-${subset}-wght-normal.woff2);font-weight:400;font-variation-settings:"wght" ${weight};unicode-range:${subset === 'cyrillic' ? 'U+0301,U+0400-045F,U+0490-0491,U+04B0-04B1,U+2116' : 'U+0000-00FF,U+2000-206F,U+2116,U+2212'};}`).join('')).join('');
const html = `<!doctype html><html lang="ru"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>PlayerPro — birthday component preview</title>${allStyles}<style>${aliases}html,body,#root{margin:0;background:${theme.bg}}</style></head><body>${body}</body></html>`;
fs.writeFileSync(path.join(__dirname, 'preview.html'), html);
const fonts = path.join(root, 'landing/fonts');
const server = http.createServer((req, res) => {
  const url = new URL(req.url, 'http://localhost');
  if (url.pathname === '/preview.html') {
    res.writeHead(200, { 'Content-Type': 'text/html; charset=utf-8' }); res.end(html); return;
  }
  if (/^\/fonts\/[a-z-]+\.woff2$/.test(url.pathname)) {
    const file = path.join(fonts, path.basename(url.pathname));
    if (fs.existsSync(file)) { res.writeHead(200, { 'Content-Type': 'font/woff2' }); fs.createReadStream(file).pipe(res); return; }
  }
  res.writeHead(404); res.end();
});
async function main() {
  let browser;
  try {
    await new Promise((resolve) => server.listen(0, '127.0.0.1', resolve));
    const origin = `http://127.0.0.1:${server.address().port}`;
    browser = await chromium.launch({ channel: 'chrome', headless: true });
    for (const width of [390, 320]) {
      const context = await browser.newContext({ viewport: { width, height: 490 }, deviceScaleFactor: 2, locale: 'ru-RU' });
      try {
        await context.route('**/*', (route) => route.request().url().startsWith(origin + '/') ? route.continue() : route.abort());
        const page = await context.newPage();
        await page.goto(`${origin}/preview.html`, { waitUntil: 'networkidle', timeout: 15000 });
        await page.evaluate(async () => { await document.fonts.ready; });
        const chips = page.getByRole('img', { name: 'Сегодня день рождения' });
        if (await chips.count() !== 2) throw new Error('Missing birthday chip');
        for (const chip of await chips.all()) {
          const box = await chip.boundingBox();
          if (box.width !== 24 || box.height !== 24) throw new Error('Birthday chip shrank');
        }
        if (await page.evaluate(() => document.documentElement.scrollWidth > innerWidth)) throw new Error('Horizontal overflow');
        const loaded = await page.evaluate(async () => (await document.fonts.load('16px Inter_600SemiBold', 'Игрок')).length);
        if (!loaded) throw new Error('Inter font did not load');
        await page.screenshot({ path: path.join(__dirname, `squad-${width}.png`), fullPage: true });
        console.log(`PASS ${width}px: 2 birthday chips, fixed 24px, no horizontal overflow; screenshot captured`);
      } finally { await context.close(); }
    }
  } finally { if (browser) await browser.close(); await new Promise((resolve) => server.close(resolve)); }
}
main().catch((error) => { console.error(error); process.exitCode = 1; });
