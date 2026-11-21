// Browser checks for the web app, run by tests/test_ui_browser.py (needs Node and Playwright; skipped otherwise).
// Usage: node checks.js <app url> <direct|iframe> <host.html path>. Prints one JSON object of findings.
const { chromium } = require('playwright');
const [url, mode, host] = process.argv.slice(2);
(async () => {
  const b = await chromium.launch();
  const page = await b.newPage({ viewport: { width: 960, height: 430 } });   // VS Code with its terminal open
  const R = { errors: [] };
  page.on('pageerror', (e) => R.errors.push('pageerror: ' + e.message));
  page.on('console', (m) => { if (m.type() === 'error' && !/404|Clipboard API|Blocked opening|Failed to load resource/.test(m.text())) R.errors.push(m.text().slice(0, 160)); });
  page.on('dialog', (d) => d.accept());
  await page.addInitScript(() => { window.__raf = 0; const r = window.requestAnimationFrame.bind(window); window.requestAnimationFrame = (f) => { window.__raf++; return r(f); }; });
  await page.goto(mode === 'iframe' ? `file://${host}#${url}` : url);
  await page.waitForTimeout(2000);
  const F = mode === 'iframe' ? page.frames().find((f) => f.url().startsWith(url)) : page.mainFrame();
  const raf0 = await F.evaluate(() => window.__raf); await page.waitForTimeout(1500);
  R.idleFrames = (await F.evaluate(() => window.__raf)) - raf0;
  R.composerVisible = await F.$eval('#composer', (e) => e.getBoundingClientRect().bottom <= innerHeight + 1);
  // a run: follows while at the bottom, respects scrolling up, shows "Latest", approve resumes
  await F.click('#demos .li >> nth=0'); await page.waitForTimeout(300); await F.focus('#input'); await page.keyboard.press('Enter');
  for (let i = 0; i < 60 && (await F.$$eval('.step', (n) => n.length)) < 7; i++) await page.waitForTimeout(200);
  R.userBubbleShown = await F.$$eval('.msg.user', (n) => n.length) === 1;
  R.followsAtBottom = await F.$eval('#scroll', (s) => s.scrollHeight - s.scrollTop - s.clientHeight < 30);
  R.scrollable = await F.$eval('#scroll', (s) => s.scrollHeight - s.clientHeight);
  await F.$eval('#scroll', (s) => s.scrollTo({ top: 0, behavior: 'instant' })); await page.waitForTimeout(1000);
  R.scrollUpKept = await F.$eval('#scroll', (s) => s.scrollTop < 5) || !!(await F.$('.perm'));   // an approval prompt may scroll itself into view
  R.latestShown = await F.$eval('#jump', (x) => !x.hidden);
  for (let i = 0; i < 80 && !(await F.$('.perm')); i++) await page.waitForTimeout(250);
  R.approvalShown = !!(await F.$('.perm'));
  await page.waitForTimeout(500);
  R.diffColoured = (await F.$$eval('.diff .tk-k, .diff .tk-n, .diff .tk-s', (n) => n.length)) > 0;
  R.phaseAtApproval = await F.$eval('#phases .on', (x) => x.textContent).catch(() => '');
  await page.keyboard.press('1');
  for (let i = 0; i < 120 && !(await F.$('.result')); i++) await page.waitForTimeout(250);
  await page.waitForTimeout(600);
  R.result = await F.$eval('.result .r-title', (x) => x.textContent).catch(() => '');
  R.resultInView = await F.$eval('.result', (e) => { const s = document.querySelector('#scroll').getBoundingClientRect(), r = e.getBoundingClientRect(); return r.top < s.bottom && r.bottom > s.top; });
  // result buttons
  await F.click('.result .btn:has-text("Copy diff")'); await page.waitForTimeout(300);
  R.copy = await F.$eval('.result .btn:has-text("Cop")', (x) => x.textContent.trim());
  await F.hover('.msg.user .bubble'); await F.click('.msg.user .rewind'); await page.waitForTimeout(200);
  R.rewindAsksTwice = (await F.$eval('.msg.user .rewind', (x) => x.textContent.trim())) === 'Click again to rewind';
  const steps = await F.$$eval('.step', (n) => n.length); await F.click('.msg.user .rewind'); await page.waitForTimeout(1200);
  R.rewindWorked = (await F.$$eval('.step', (n) => n.length)) > steps;
  await F.click('#pv-open'); await page.waitForTimeout(400); R.previewOpens = await F.$eval('#pv', (x) => !x.hidden);
  await F.click('#pv-tab'); await page.waitForTimeout(300);
  R.newTabHandled = mode === 'iframe' ? /copied/.test(await F.$eval('#err', (x) => x.textContent)) : true;
  await F.click('#pv-close');
  const m0 = await F.$eval('#mode', (x) => x.textContent); await F.click('#mode'); R.modeCycles = m0 !== await F.$eval('#mode', (x) => x.textContent);
  await F.focus('#input'); await page.keyboard.press('Control+k'); await page.waitForTimeout(300); R.paletteOpens = await F.$eval('#palette', (x) => !x.hidden); await page.keyboard.press('Escape');
  await F.click('#plugins-open'); await page.waitForTimeout(400); R.pluginsOpen = await F.$eval('#pc', (x) => !x.hidden); await F.click('#pc-close');
  // a second demo in the same page starts a clean conversation that shows its own message
  await F.click('#demos .li >> nth=1'); await page.waitForTimeout(300); const task = await F.inputValue('#input'); await page.keyboard.press('Enter');
  await page.waitForTimeout(1500);
  R.secondDemoShown = await F.$$eval('.msg.user .bubble', (n, t) => n.length === 1 && n[0].textContent.includes(t.slice(0, 20)), task);
  await F.focus('#input'); await page.keyboard.press('Escape');   // stop it: New session is refused while a turn runs
  for (let i = 0; i < 80 && !(await F.$('.result')); i++) await page.waitForTimeout(250);
  await page.waitForTimeout(400);
  await F.click('#new'); await page.waitForTimeout(400); R.newSessionHome = await F.$eval('#hero', (x) => !x.hidden);
  R.newSessionError = await F.$eval('#err', (x) => x.textContent);
  console.log(JSON.stringify(R)); await b.close();
})().catch((e) => { console.log(JSON.stringify({ crashed: String(e).slice(0, 400) })); process.exit(0); });
