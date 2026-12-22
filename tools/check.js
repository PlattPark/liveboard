#!/usr/bin/env node
// tools/check.js - render the board headless and refuse anything broken.
//
//   node tools/check.js dist/platt-park-live-board-v4.html [--compare platt-park-live-board-v4.html]
//
// Loads the page from file:// with the repo's real beers.json, a fixed clock
// (America/Denver) and a fake weather answer, at six moments that exercise the
// scene logic. Any page error, a wrong tank count or a wrong scene fails the
// build. --compare renders both files at 2pm with animations frozen and fails
// if more than 0.5% of pixels differ - that is how the split proved lossless.
//
// Needs: npm i puppeteer-core pngjs pixelmatch; CHROME_PATH pointing at a Chrome.
const fs = require('fs'), path = require('path');
const puppeteer = require('puppeteer-core');

const args = process.argv.slice(2);
const target = path.resolve(args[0]);
const compareIdx = args.indexOf('--compare');
const compareTo = compareIdx >= 0 ? path.resolve(args[compareIdx + 1]) : null;
const repo = path.resolve(__dirname, '..');
// CHECK_BEERS=/path/to/beers.json runs every scene against another list (unset = the repo's own). Dec 22 2026: the
// check went red the first time the real file held a row marked "out" - run it against such a file before pushing one.
const beersPath = process.env.CHECK_BEERS ? path.resolve(process.env.CHECK_BEERS) : path.join(repo, 'beers.json');
const beers = JSON.parse(fs.readFileSync(beersPath, 'utf8'));
const chrome = process.env.CHROME_PATH || '/usr/bin/google-chrome';
// CHECK_ONLY="no band|card: 12" runs just the scenes whose names match (for working on one thing; unset = everything)
const only = process.env.CHECK_ONLY ? new RegExp(process.env.CHECK_ONLY, 'i') : null;

// moment (Denver local) -> what must be true
const MOMENTS = [
  { at: '2026-09-19T09:00:00-06:00', name: 'sat 9am',    curtain: true,  night: true,  text: /doors/i },   // night runs until the 10:30 open
  { at: '2026-09-19T10:45:00-06:00', name: 'sat 10:45',  curtain: false, night: false },
  { at: '2026-09-19T14:00:00-06:00', name: 'sat 2pm',    curtain: false, night: false },
  { at: '2026-09-21T14:00:00-06:00', name: 'mon 2pm (industry night)', curtain: false, night: false },
  { at: '2026-09-19T21:30:00-06:00', name: 'sat 9:30pm', curtain: false, night: true },
  { at: '2026-09-19T23:30:00-06:00', name: 'sat 11:30pm (late night)', curtain: false, night: true },
  { at: '2026-09-22T23:30:00-06:00', name: 'tue 11:30pm (goodnight)',  curtain: true,  night: true },
];

async function open(browser, file, iso, freeze, opt) {
  opt = opt || {};
  const page = await browser.newPage();
  await page.setViewport({ width: 1920, height: 1080 });
  const errors = [];
  page.on('pageerror', e => errors.push(String(e.message || e)));
  page.on('console', m => { if (m.type() === 'error') errors.push('console: ' + m.text()); });
  await page.setRequestInterception(true);
  page.on('request', r => {
    const u = r.url();
    if (u.includes('open-meteo') && opt.noWx) return r.abort();      // the weather service does not answer
    if (u.includes('open-meteo')) return r.respond({ status: 200, contentType: 'application/json',
      headers: { 'Access-Control-Allow-Origin': '*' },
      body: JSON.stringify({ current: { temperature_2m: opt.temp == null ? 64 : opt.temp, weather_code: opt.code == null ? 1 : opt.code }, daily: { sunset: [iso.slice(0, 10) + 'T19:03'] } }) });
    if (u.includes('beers.json')) return r.respond({ status: 200, contentType: 'application/json',
      body: opt.beers ? JSON.stringify(opt.beers) : fs.readFileSync(beersPath, 'utf8') });
    if (u.includes('menu_state.json')) return r.respond({ status: 200, contentType: 'application/json',
      body: JSON.stringify({ four_packs: '4-packs to go: Chela Morena $15 \u00b7 Pistachio $16 \u00b7 Plattmosphere $18 \u00b7 also at gatesdeli.com for pickup.' }) });
    if (r.method() === 'HEAD') return r.respond({ status: 200, headers: { etag: '"check"' }, body: '' });
    if (u.startsWith('http')) return r.abort();      // nothing else leaves the runner
    return r.continue();
  });
  await page.emulateTimezone('America/Denver');
  await page.evaluateOnNewDocument((iso, freeze) => {
    const fixed = new Date(iso).getTime(); const RD = Date;
    class FD extends RD { constructor(...a) { super(...(a.length ? a : [fixed])); } static now() { return fixed; } }
    window.Date = FD;
    try { localStorage.clear(); } catch (e) {}
    if (freeze) document.addEventListener('DOMContentLoaded', () => {
      const st = document.createElement('style');
      st.textContent = '*,*::before,*::after{animation-play-state:paused!important;transition:none!important}';
      document.head.appendChild(st);
    });
  }, iso, freeze);
  await page.goto('file://' + file, { waitUntil: 'networkidle0' });
  await new Promise(r => setTimeout(r, 2500));
  return { page, errors };
}

(async () => {
  const browser = await puppeteer.launch({ executablePath: chrome, args: ['--no-sandbox', '--disable-gpu', '--allow-file-access-from-files'], headless: true });
  let failed = 0;
  const say = (ok, msg) => { console.log((ok ? '  ok   ' : '  FAIL ') + msg); if (!ok) failed++; };

  for (const m of MOMENTS) {
    if (only && !only.test(m.name)) continue;
    const { page, errors } = await open(browser, target, m.at, false);
    const st = await page.evaluate(() => ({
      units: document.querySelectorAll('.unit').length,
      curtain: document.body.classList.contains('curtained'),
      night: document.body.classList.contains('night'),
      curtainText: (document.querySelector('.curtain, #curtain') || {}).innerText || '',
      temp: (document.querySelector('#wxDeg') || {}).innerText || '',
      word: (document.querySelector('#wxIco') || {}).innerText || '',
    }));
    say(errors.length === 0, `${m.name}: no page errors` + (errors.length ? ' -> ' + errors.slice(0, 2).join(' | ') : ''));
    say(st.units === beers.beers.length, `${m.name}: ${st.units} tanks for ${beers.beers.length} beers`);
    say(st.curtain === m.curtain, `${m.name}: curtain ${st.curtain} (expected ${m.curtain})`);
    say(st.night === m.night, `${m.name}: night ${st.night} (expected ${m.night})`);
    if (m.text) say(m.text.test(st.curtainText), `${m.name}: curtain says "${st.curtainText.replace(/\s+/g, ' ').slice(0, 40)}"`);
    if (!m.curtain) say(/°/.test(st.temp), `${m.name}: weather in the header ("${st.temp}")`);
    // Dec 21 2026: on Mondays the word beside the temperature read NIGHT after every redraw, at any hour
    if (!m.curtain) say(st.word.trim() !== '' && !/^night$/i.test(st.word.trim()), `${m.name}: the word beside it is the weather ("${st.word.trim()}")`);
    await page.close();
  }

  /* ---- LAYOUT: the fixes from Oct 20 2026 hold in every state the wall can be in ----
     (band / no band, snow, heat, dusk, night, each season's map, a full wall, a short wall, sashes, NEW, long names) */
  const base = JSON.parse(fs.readFileSync(beersPath, 'utf8'));
  const clone = o => JSON.parse(JSON.stringify(o));
  const many = clone(base); while (many.beers.length < 16) { const b = clone(base.beers[many.beers.length % base.beers.length]); b.id += '-x' + many.beers.length; b.name += ' ' + many.beers.length; many.beers.push(b); }
  const few = clone(base); few.beers = few.beers.slice(0, 4);
  const eleven = clone(base); while (eleven.beers.length < 11) { const b = clone(base.beers[eleven.beers.length % base.beers.length]); b.id += '-e' + eleven.beers.length; eleven.beers.push(b); } eleven.beers = eleven.beers.slice(0, 11);
  const twelve = clone(eleven); { const b = clone(base.beers[0]); b.id += '-t'; b.name = 'Grandma\u2019s Pumpkin Pie'; twelve.beers.push(b); }
  const odd = clone(base); odd.beers[0].sash = 'last keg'; odd.beers[1].tappedAt = Date.parse('2026-10-19T12:00:00-06:00');
    odd.beers[2].name = 'Grandma\u2019s Extra Long Pumpkin Pie Ale'; delete odd.beers[3].note; odd.beers[4].pick = true;
  // Nov 23 2026: the ranger's seat must not follow what Also Pouring says. The crew shortened two lines on Nov 20 and he
  // stood 16px off the rail for three days. Shorter, taller, and a card grown down into his space (he gets smaller).
  // Dec 22 2026: a row the crew 86'd stays in the file marked "out" and is not drawn. The scenes below are about the
  // panel at its fullest - the wall has to fit on the day the row returns - so each starts with every such row back on,
  // reading the line it held. (Every scene that uses the file as it is checks the panel with the row off.) The first
  // time the real file held such a row, two of these scenes counted it among the rows the wall should draw and the
  // run went red with nothing wrong on the wall.
  const backOn = x => { if (!x || !x.out) return x; const y = Object.assign({}, x); if (y.held) y.sub = y.held; delete y.out; delete y.held; return y; };
  const rows = (Array.isArray(base.also) && base.also.length ? base.also : [{ name: 'Dry Cider', sub: '2 Towns', price: '$9' }, { name: 'Wine', sub: 'red \u00b7 white \u00b7 ros\u00e9', price: '$9\u201311' }]).map(backOn);
  const alsoOf = fn => { const d = clone(base); d.also = fn(clone(rows)); return d; };
  const alsoShort = alsoOf(a => a.slice(0, Math.max(2, a.length - 2)).map(x => Object.assign(x, { sub: 'ask' })));
  const alsoWraps = alsoOf(a => a.map((x, i) => i < 3 ? Object.assign(x, { sub: 'a longer line that wraps to a second row' }) : x));
  const alsoTall  = alsoOf(a => a.concat([{ name: 'Hard Seltzer', sub: 'ask your bartender', price: '$9' }]));
  // Dec 1 2026: Hot Cocktails - four drinks under one row. Run together they wrapped five lines deep and the card grew
  // down until the ranger was at his smallest. Now: one drink to a line, the price beside the first, rows closed up.
  const hotRow = { name: 'Hot Cocktails', sub: 'Hot Honey Toddy \u00b7 Honey Butter Rum \u00b7 Hot Aperol Cider \u00b7 Mexican Hot Chocolate', price: '$11\u201312' };
  const alsoList = alsoOf(a => [hotRow].concat(a.filter(x => x.name !== hotRow.name && !x.na)).slice(0, 8));
  const alsoTwo  = alsoOf(a => [Object.assign({}, hotRow, { sub: 'Hot Honey Toddy \u00b7 Mexican Hot Chocolate' })].concat(a.filter(x => x.name !== hotRow.name && !x.na)).slice(0, 8));
  // Dec 3 2026: a row marked "na" (the N/A kombucha on the draft line) lives on the phone menu, never on the wall
  const naRow = { name: 'N/A Kombucha', sub: 'On draft from On The Fence Kombucha, Englewood', na: true };
  const wallRows = rows.filter(x => !x.na);
  const alsoNA = alsoOf(a => [naRow].concat(a.filter(x => !x.na)).concat([Object.assign({}, naRow, { name: 'N/A Draft Soda' })]));
  // Dec 22 2026: the bar ran out of the seasonal cider, the crew 86'd it, and the wall kept the row with "ask your
  // bartender" under it. A row marked "out" keeps its place in the file and is not drawn until it is back.
  const outAt = Math.min(1, wallRows.length - 1);
  const alsoOut = alsoOf(a => a.map(x => (wallRows[outAt] && x.name === wallRows[outAt].name) ? Object.assign(x, { out: true, held: x.sub, sub: 'ask your bartender' }) : x));
  const SCENES = [
    { name: 'tue 4pm band',            at: '2026-10-20T16:00:00-06:00' },
    { name: 'mon 6pm industry band',   at: '2026-10-19T18:00:00-06:00' },
    { name: 'wed 6pm pitcher band',    at: '2026-10-21T18:00:00-06:00' },
    { name: 'thu 3pm no band',         at: '2026-10-22T15:00:00-06:00' },
    { name: 'sat 10am weekend',        at: '2026-10-24T10:45:00-06:00' },
    { name: 'thu snow day',            at: '2026-10-22T15:00:00-06:00', code: 73, temp: 24 },
    { name: 'thu scorcher',            at: '2026-07-16T15:00:00-06:00', temp: 97 },
    { name: 'thu dusk',                at: '2026-10-22T18:55:00-06:00' },
    { name: 'fri 9:30pm night',        at: '2026-10-23T21:30:00-06:00' },
    { name: 'winter map',              at: '2027-01-14T15:00:00-07:00' },
    { name: 'spring map',              at: '2027-04-15T15:00:00-06:00' },
    { name: 'summer map',              at: '2027-07-15T15:00:00-06:00' },
    { name: '16 taps (dense)',         at: '2026-10-22T15:00:00-06:00', beers: many },
    { name: '4 taps',                  at: '2026-10-22T15:00:00-06:00', beers: few },
    { name: '11 taps (six across)',    at: '2026-10-20T16:00:00-06:00', beers: eleven },
    { name: '12 taps (six across)',    at: '2026-10-22T15:00:00-06:00', beers: twelve },
    { name: 'sash + NEW + long name',  at: '2026-10-20T16:00:00-06:00', beers: odd },
    { name: 'also pouring: short card',         at: '2026-10-22T15:00:00-06:00', beers: alsoShort },
    { name: 'also pouring: three lines wrap',   at: '2026-10-19T18:00:00-06:00', beers: alsoWraps },
    { name: 'also pouring: one more row, lights', at: '2026-12-03T16:00:00-07:00', beers: alsoTall },
    { name: 'also pouring: four under one row',   at: '2026-12-03T16:00:00-07:00', beers: alsoList, list: 4, ranger: 0.8 },
    { name: 'also pouring: four under one row, band day', at: '2026-12-07T17:00:00-07:00', beers: alsoList, list: 4, ranger: 0.8 },
    { name: 'also pouring: two under one row',    at: '2026-12-03T16:00:00-07:00', beers: alsoTwo,  list: 2 },
    { name: 'also pouring: N/A rows in the file', at: '2026-12-03T16:00:00-07:00', beers: alsoNA,   rows: wallRows.map(x => x.name) },
    { name: 'also pouring: a row that is out',    at: '2026-12-03T16:00:00-07:00', beers: alsoOut,  gone: (wallRows[outAt] || {}).name },
  ];
  for (const sc of SCENES) {
    if (only && !only.test(sc.name)) continue;
    const { page, errors } = await open(browser, target, sc.at, true, sc);
    await new Promise(r => setTimeout(r, 1200));
    const L = await page.evaluate(() => {
      const R = e => { if (!e) return null; const r = e.getBoundingClientRect(); return { l: r.left, r: r.right, t: r.top, b: r.bottom, w: r.width, h: r.height }; };
      const vis = e => e && getComputedStyle(e).display !== 'none' && e.getBoundingClientRect().height > 0;
      const rail = R(document.querySelector('.rail'));
      const units = [...document.querySelectorAll('#floor .unit')];
      const prices = units.map(u => R(u.querySelector('.price .tag') || u.querySelector('.price'))).filter(Boolean);
      const rows = {}; units.forEach((u, i) => { const t = Math.round(R(u).t / 40); (rows[t] = rows[t] || []).push(prices[i]); });
      // The gap is measured between the tags as they are drawn. Seven across, 4-fittext.js scales a long tag down to its
      // column and the .price box around it keeps its unscaled width, so the boxes overlap while the tags sit 18px apart.
      // Dec 18 2026, the first day with 13 taps: every scene failed here at -18px and #board was told the layout was broken.
      const priceGap = Math.min(999, ...Object.values((() => { const g = {}; units.forEach(u => { const t = Math.round(R(u).t / 40); (g[t] = g[t] || []).push(R(u.querySelector('.price .tag') || u.querySelector('.price'))); }); return g; })()).map(ps => { ps.sort((a, c) => a.l - c.l); let m = 999; for (let i = 1; i < ps.length; i++) m = Math.min(m, ps[i].l - ps[i - 1].r); return m; }));
      const rowSpread = Math.max(0, ...Object.values(rows).map(ps => { const bs = ps.filter(Boolean).map(p => p.b); return bs.length > 1 ? Math.max(...bs) - Math.min(...bs) : 0; }));
      const lowest = Math.max(...units.map(u => { const p = u.querySelector('.plate'); return Math.max(R(u.querySelector('.price')).b, ...[...p.children].filter(vis).map(c => R(c).b)); }));
      const names = units.map(u => { const n = u.querySelector('.name'), r = R(u); return { over: n.scrollWidth - n.clientWidth, nb: R(n).r - r.r, na: r.l - R(n).l, name: n.textContent }; });
      const qr = document.querySelector('img[src*="qr"]'), qcell = qr && R(qr.closest('.cell'));
      const ranger = R(document.querySelector('.ranger img'));
      const side = R(document.querySelector('.side'));
      // Also Pouring, line by line: nothing past the card's edge, no drink's name under its row's price
      const also = { issues: [], list: 0, tight: document.querySelector('.side').classList.contains('tight'),
                     names: [...document.querySelectorAll('.side .s-item .s-name')].map(e => e.textContent),
                     subs: [...document.querySelectorAll('.side .s-item')].map(e => e.textContent) };
      const rg = document.querySelector('.ranger'); also.ranger = rg && rg.__w0 ? rg.offsetWidth / rg.__w0 : 1;
      document.querySelectorAll('.side .s-item').forEach(it => {
        const nm = it.querySelector('.s-name'), fl = it.querySelector('.s-flavor'), pr = it.querySelector('.s-price'); if (!nm || !fl || !pr) return;
        const g = document.createRange(); g.selectNodeContents(fl); const lines = [...g.getClientRects()].filter(q => q.width > 0);
        const P = pr.getBoundingClientRect();
        if (it.classList.contains('listed')) also.list = new Set(lines.map(q => Math.round(q.top))).size;
        if ([nm.getBoundingClientRect(), P, ...lines].some(q => q.right > side.r - 2 || q.left < side.l + 2)) also.issues.push('past the edge: ' + nm.textContent);
        if (P.width > 0 && lines.some(q => q.right > P.left - 2 && q.left < P.right && q.bottom > P.top + 3 && q.top < P.bottom - 3)) also.issues.push('under its price: ' + nm.textContent);
      });
      const banner = document.getElementById('banner'), band = banner.classList.contains('show') ? R(banner) : null;
      const firstTop = Math.min(...units.map(u => R(u.querySelector('.tankwrap')).t));
      const cells = [['mostK', 'most'], ['railK', 'railMsg']].map(([a, b]) => { const k = document.getElementById(a), v = document.getElementById(b); return k && v && vis(k) && vis(v) ? R(v).l - R(k).r : 99; });
      const before = getComputedStyle(document.body, '::before');
      return { priceGap, rail, lowest, rowSpread, names, qcell, ranger, side, also, band, firstTop, cellGap: Math.min(...cells),
               mapOpacity: +before.opacity, mapImg: before.backgroundImage, dark: document.body.classList.contains('dark'),
               curtained: document.body.classList.contains('curtained'), taste: units.filter(u => (u.querySelector('.taste') || {}).textContent).length };
    });
    const n = sc.name;
    say(errors.length === 0, `${n}: no page errors` + (errors.length ? ' -> ' + errors.slice(0, 2).join(' | ') : ''));
    if (L.curtained) { await page.close(); continue; }
    // 20px, the same floor the card scenes below use: five across (nine or ten taps) sits at 22, six across and up at 24+.
    // At 24 this line failed every scheduled run while ten beers were on (Nov 13-16 and Nov 29-Dec 1 2026) with nothing wrong on the wall.
    say(L.lowest <= L.rail.t - 20, `${n}: every beer card clears the rail by 20px+ (lowest ${Math.round(L.lowest)}, rail ${Math.round(L.rail.t)})`);
    const minGap = (sc.beers && sc.beers.beers.length >= 15) ? 10 : 14;   // a full eight-across wall: the column width sets the gap
    say(L.priceGap >= minGap, `${n}: neighbouring price tags keep ${minGap}px+ apart (${Math.round(L.priceGap)}px)`);
    say(L.rowSpread <= 8, `${n}: price tags line up across each row (spread ${Math.round(L.rowSpread)}px)`);
    const bad = L.names.filter(x => x.over > 2 || x.nb > 6 || x.na > 6);
    say(bad.length === 0, `${n}: every beer name fits its column` + (bad.length ? ' -> ' + bad.map(x => x.name).join(', ') : ''));
    if (L.band) say(L.band.b <= L.firstTop - 4, `${n}: the band clears the top row (band ${Math.round(L.band.b)}, tanks ${Math.round(L.firstTop)})`);
    say(L.side.b <= L.rail.t - 4, `${n}: Also Pouring clears the rail`);
    say(L.also.issues.length === 0, `${n}: every Also Pouring line stays on the card and clear of its price` + (L.also.issues.length ? ' -> ' + L.also.issues.slice(0, 3).join(' | ') : ''));
    if (sc.list) say(L.also.list === sc.list && L.also.tight, `${n}: the drinks under the row sit one to a line (${L.also.list} lines for ${sc.list} drinks, rows closed up: ${L.also.tight})`);
    if (sc.rows) say(sc.rows.length > 0 && L.also.names.length === sc.rows.length && sc.rows.every(r => L.also.names.includes(r)) && !L.also.names.some(r => /^N\/A/.test(r)),
                     `${n}: the wall draws its own ${sc.rows.length} rows and neither N/A row (${L.also.names.length} drawn)`);
    if (sc.gone) say(L.also.names.length === wallRows.length - 1 && !L.also.names.includes(sc.gone) && !/ask your bartender/i.test(L.also.subs.join(' ')),
                     `${n}: "${sc.gone}" is out and is not drawn, and nothing says ask your bartender (${L.also.names.length} of ${wallRows.length} rows drawn)`);
    { // whatever the scene, a row the file marks "out" is never on the wall (said only when the scene's list has one)
      const list = (sc.beers || base).also || [], off = list.filter(x => x.out && !x.na).map(x => x.name);
      const on = list.filter(x => !x.out && !x.na).map(x => x.name);
      if (off.length) say(!L.also.names.some(nm => off.includes(nm) && !on.includes(nm)),
                          `${n}: no row that is off the board is drawn (off: ${off.join(', ')}; ${L.also.names.length} drawn)`);
    }
    if (sc.ranger) say(L.also.ranger >= sc.ranger, `${n}: the ranger keeps ${Math.round(sc.ranger * 100)}% of his size or more under the taller card (${Math.round(L.also.ranger * 100)}%)`);
    if (L.ranger && L.qcell) {
      const cx = (L.ranger.l + L.ranger.r) / 2, qx = (L.qcell.l + L.qcell.r) / 2;
      say(Math.abs(cx - qx) <= 30 && Math.abs(L.ranger.b - L.rail.t) <= 12 && L.ranger.r <= 1915,
          `${n}: ranger stands over the QR code (off by ${Math.round(cx - qx)}px, feet ${Math.round(L.ranger.b - L.rail.t)}px from the rail)`);
      say(L.ranger.t >= L.side.b - 4 || L.ranger.r <= L.side.l || L.ranger.l >= L.side.r, `${n}: ranger and Also Pouring don't overlap`);
    }
    say(L.cellGap >= 6, `${n}: bottom-bar labels keep their space (${Math.round(L.cellGap)}px)`);
    say(/url\(/.test(L.mapImg) && (!L.dark || L.mapOpacity >= 0.75), `${n}: topo map drawn at TV strength (opacity ${L.mapOpacity})`);
    say(L.taste >= 1, `${n}: taste lines showing (${L.taste})`);
    await page.close();
  }

  // ---- Nov 2026: the tap-count sweep. Every tap count 4-16, with the longest names the wall has really poured,
  // drawn normally AND with text forced ~5% wider (stand-in for the ProDesk's Windows Chrome). Nothing may spill
  // out of its card, sit under the ticker or Also Pouring, or crowd the next price tag. This is the test that
  // would have caught every layout break since September.
  {
    const fs = require('fs');
    let live = { beers: [], recent: [], also: [] };
    try { live = JSON.parse(fs.readFileSync(path.join(path.dirname(target), 'beers.json'), 'utf8')); } catch (e) {}
    const fixtures = [
      { name: 'Creature Comforts Tropicalia', style: 'IPA', wall: 'guest tap · IPA · Athens GA', note: 'tropical, bright, bitter finish', abv: 6.6, price: 8.5, price10: 5.25, color: '#d69a2b', vessel: 'keg-half', vesselLabel: '1/2 BBL', capacityOz: 1984, remainingOz: 1500 },
      { name: 'Half Acre Original Reaper', style: 'Stout', wall: 'guest tap · Stout · Chicago', note: 'roast, cocoa, dry', abv: 6, price: 8.5, price10: 5.25, color: '#2a1810', vessel: 'keg-half', vesselLabel: '1/2 BBL', capacityOz: 1984, remainingOz: 1200 },
      { name: "Grandma's Pumpkin Pie", style: 'Spiced Ale', wall: 'Spiced Ale · Nitro', note: 'pumpkin pie spice, contains lactose', abv: 5.5, price: 8, price10: 5, color: '#d9a05a', vessel: 'tank10', vesselLabel: '10 BBL', capacityOz: 39680, remainingOz: 20000 }
    ];
    const pool = [...(live.beers || []), ...(live.recent || []), ...fixtures].filter(b => b && b.name && b.price)
      .sort((a, b) => b.name.length - a.name.length);
    for (const wide of [false, true]) for (let n = 4; n <= 16; n++) {
      if (only && !only.test(`sweep ${wide ? 'wide text ' : ''}${n} taps`)) continue;
      const data = JSON.parse(JSON.stringify(live)); data.beers = [];
      for (let i = 0; i < n; i++) { const b = JSON.parse(JSON.stringify(pool[i % pool.length])); b.id = String(b.id || 'b') + '-s' + i; data.beers.push(b); }
      const page = await browser.newPage(); await page.setViewport({ width: 1920, height: 1080 }); await page.setRequestInterception(true);
      page.on('request', r => { const u = r.url();
        if (u.includes('beers.json')) return r.respond({ status: 200, contentType: 'application/json', body: JSON.stringify(data) });
        if (u.includes('menu_state')) return r.respond({ status: 200, contentType: 'application/json', body: '{}' });
        if (u.startsWith('http')) return r.abort(); r.continue(); });
      await page.goto('file://' + path.resolve(target) + '?preview', { waitUntil: 'networkidle0' }); await new Promise(r => setTimeout(r, 1500));
      if (wide) { await page.addStyleTag({ content: '.plate *{letter-spacing:.045em !important}' }); await page.evaluate(() => window.__fitText && window.__fitText()); await new Promise(r => setTimeout(r, 300)); }
      const L = await page.evaluate(() => { const R = e => e.getBoundingClientRect(); const units = [...document.querySelectorAll('#floor .unit')];
        const rail = R(document.querySelector('.rail')); const sideEl = document.querySelector('.side'); const side = sideEl ? R(sideEl) : null; const issues = []; const rows = {};
        const span = e => { const g = document.createRange(); g.selectNodeContents(e); return g.getBoundingClientRect(); };
        units.forEach(u => { const ur = R(u); const pl = u.querySelector('.plate'); const nm = pl.querySelector('.name'); const tag = pl.querySelector('.price .tag') || pl.querySelector('.price'); const tr = R(tag);
          (rows[Math.round(ur.top / 40)] = rows[Math.round(ur.top / 40)] || []).push(tr);
          const nr = span(nm); if (nr.left < ur.left - 2 || nr.right > ur.right + 2) issues.push('name spills: ' + nm.textContent);
          if (tr.left < ur.left - 2 || tr.right > ur.right + 2) issues.push('price spills: ' + nm.textContent);
          [pl.querySelector('.note'), pl.querySelector('.taste')].forEach(e => { if (!e || !e.textContent.trim()) return; const er = span(e); if (er.left < ur.left - 2 || er.right > ur.right + 2) issues.push('line spills: ' + e.textContent.slice(0, 25)); });
          if (tr.bottom > rail.top - 6) issues.push('price under the ticker: ' + nm.textContent);
          { const last = [pl.querySelector('.taste'), pl.querySelector('.note'), nm].find(e => e && e.textContent.trim()); if (last && span(last).bottom > tr.top - 3) issues.push('text runs into its price: ' + nm.textContent); }
          if (side && ur.right > side.left - 4 && ur.top < side.bottom) issues.push('card under Also Pouring: ' + nm.textContent); });
        Object.values(rows).forEach(ts => { ts.sort((a, b) => a.left - b.left); for (let i = 1; i < ts.length; i++) if (ts[i].left - ts[i - 1].right < 8) issues.push('price tags ' + Math.round(ts[i].left - ts[i - 1].right) + 'px apart'); });
        return { issues: [...new Set(issues)], n: units.length }; });
      say(L.issues.length === 0 && L.n === n, `sweep ${wide ? 'wide text ' : ''}${n} taps: every card fits${L.issues.length ? ' - ' + L.issues.slice(0, 3).join(' | ') : ''}`);
      await page.close();
    }
  }

  /* ---- Nov 18 2026: the header line and THE CARD (beers.json "card", drawn in the tank space an odd count leaves) ----
     "Brewed in house" is only on the header when every tap is. The card appears only inside its dates, only when
     there is a free space, never over a tank, the rail or Also Pouring, and its text never spills.
     Dec 1 2026: an even count (8, 10, 12) used to mean no card - the gift card sign left the wall when eleven taps
     became ten. Now the floor gets one more column while a card is up and the card takes two cells, each offer on one
     line. Outside the card's dates the floor goes back to its own columns. 14 and up, and 6 and under: still no card. */
  {
    const card = { title: 'Gift cards', lines: ['Buy $50, get a $10 bonus card', 'Buy $100, get a $25 bonus card'],
                   foot: 'Through Dec 24 · bonus cards good Jan 2 – Mar 31',
                   wire: 'gift cards · buy $50, get a $10 bonus card · buy $100, get $25 · through Dec 24', from: '2026-11-27', until: '2026-12-24' };
    const plus = (b, extra) => Object.assign(clone(b), extra || {});
    // the live file may carry a card of its own (it does from Nov 19 2026): every case below sets its own or has none
    const house = clone(eleven); delete house.card; house.beers.forEach(b => { delete b.guest; if (b.sash === 'guest tap') delete b.sash; });
    const guest = clone(house); guest.beers[3].guest = true; guest.beers[3].sash = 'guest tap';
    const twelveH = clone(house); { const b = clone(house.beers[0]); b.id += '-t'; twelveH.beers.push(b); }
    const thirteen = clone(twelveH); { const b = clone(house.beers[1]); b.id += '-th'; thirteen.beers.push(b); }
    const nine = clone(house); nine.beers = nine.beers.slice(0, 9);
    const ten = clone(house); ten.beers = ten.beers.slice(0, 10);
    const eight = clone(house); eight.beers = eight.beers.slice(0, 8);
    const fourteen = clone(thirteen); { const b = clone(house.beers[2]); b.id += '-f'; fourteen.beers.push(b); }
    const six = clone(house); six.beers = six.beers.slice(0, 6);
    const longCard = { title: 'New Year’s Eve', lines: ['Tickets $35 at the bar', 'Midnight toast included', 'Doors 8pm'], foot: 'Thursday Dec 31 · 21 and over · limited to 120', from: '2026-11-27', until: '2026-12-31' };
    const CASES = [
      { name: 'card: 11 taps, all house',        at: '2026-12-03T16:00:00-07:00', beers: plus(house, { card }),    card: true,  wire: true,  head: /brewed in house/i },
      { name: 'card: 11 taps, a guest tap on',   at: '2026-12-03T16:00:00-07:00', beers: plus(guest, { card }),    card: true,  wire: true,  head: /^on tap today$/i },
      { name: 'card: 9 taps',                    at: '2026-12-03T16:00:00-07:00', beers: plus(nine, { card }),     card: true,  wire: true, wide: false, cols: 5 },
      { name: 'card: 13 taps (tight)',           at: '2026-12-03T16:00:00-07:00', beers: plus(thirteen, { card }), card: true,  wire: true, wide: false, cols: 7 },
      { name: 'card: 12 taps (two cells, seven across)', at: '2026-12-03T16:00:00-07:00', beers: plus(twelveH, { card }), card: true, wire: true, wide: true, cols: 7 },
      { name: 'card: 10 taps (two cells, six across)',   at: '2026-12-03T16:00:00-07:00', beers: plus(ten, { card }),     card: true,  wire: true, wide: true, cols: 6 },
      { name: 'card: 10 taps, band day (industry night)', at: '2026-12-07T17:00:00-07:00', beers: plus(ten, { card }),    card: true,  wire: true, wide: true, cols: 6 },
      { name: 'card: 10 taps, three lines and a long foot', at: '2026-12-03T16:00:00-07:00', beers: plus(ten, { card: longCard }), card: true, wire: false, wide: true, cols: 6 },
      { name: 'card: 8 taps (two cells, five across)',   at: '2026-12-03T16:00:00-07:00', beers: plus(eight, { card }),   card: true,  wire: true, wide: true, cols: 5 },
      { name: 'card: 10 taps, the day after it ends',    at: '2026-12-26T16:00:00-07:00', beers: plus(ten, { card }),     card: false, wire: false, cols: 5 },
      { name: 'card: 10 taps, none in the file',         at: '2026-12-03T16:00:00-07:00', beers: ten,                     card: false, wire: false, cols: 5 },
      { name: 'card: 14 taps, no room',          at: '2026-12-03T16:00:00-07:00', beers: plus(fourteen, { card }), card: false, wire: true, cols: 7 },
      { name: 'card: 6 taps, one row',           at: '2026-12-03T16:00:00-07:00', beers: plus(six, { card }),      card: false, wire: true, cols: 6 },
      { name: 'card: 16 taps, cells too small',  at: '2026-12-03T16:00:00-07:00', beers: plus(many, { card }),     card: false, wire: true },
      { name: 'card: the day before it starts',  at: '2026-11-25T16:00:00-07:00', beers: plus(house, { card }),    card: false, wire: false },
      { name: 'card: its first day, snow + lights', at: '2026-11-27T18:00:00-07:00', beers: plus(house, { card }), card: true,  wire: true },
      { name: 'card: its last day',              at: '2026-12-24T14:00:00-07:00', beers: plus(house, { card }),    card: true,  wire: true },
      { name: 'card: the day after it ends',     at: '2026-12-26T16:00:00-07:00', beers: plus(house, { card }),    card: false, wire: false },
      { name: 'card: none in the file',          at: '2026-12-03T16:00:00-07:00', beers: house,                    card: false, wire: false, head: /brewed in house/i },
      { name: 'card: three lines and a long foot', at: '2026-12-03T16:00:00-07:00', beers: plus(house, { card: longCard }), card: true, wire: false },
      { name: 'card: band day (trivia)',         at: '2026-12-01T19:30:00-07:00', beers: plus(house, { card }),    card: true,  wire: true },
      // Dec 18 2026: the card was hung by the render the weather answer sets off. No answer, no card (and SUNNY in the header).
      { name: 'card: 11 taps, the weather service is not answering', at: '2026-12-03T16:00:00-07:00', beers: plus(house, { card }),   card: true, wire: true, wide: false, cols: 6, noWx: true },
      { name: 'card: 12 taps, the weather service is not answering', at: '2026-12-03T16:00:00-07:00', beers: plus(twelveH, { card }), card: true, wire: true, wide: true,  cols: 7, noWx: true },
      { name: 'card: a Monday, the weather service is not answering', at: '2026-12-07T16:00:00-07:00', beers: plus(house, { card }),   card: true, wire: true, noWx: true },
    ];
    for (const cs of CASES) {
      if (only && !only.test(cs.name)) continue;
      const { page, errors } = await open(browser, target, cs.at, true, cs);
      await new Promise(r => setTimeout(r, 900));
      const L = await page.evaluate(() => {
        const R = e => { if (!e) return null; const r = e.getBoundingClientRect(); return { l: r.left, r: r.right, t: r.top, b: r.bottom }; };
        const hit = (a, b) => a && b && !(a.r <= b.l || a.l >= b.r || a.b <= b.t || a.t >= b.b);
        const el = document.getElementById('promoCard'), c = R(el), rail = R(document.querySelector('.rail'));
        const units = [...document.querySelectorAll('#floor .unit')].map(R);
        const hk = document.querySelector('#hero .hk');
        const lowest = Math.max(...[...document.querySelectorAll('#floor .unit .price')].map(p => R(p).b));
        const spill = el ? [...el.children].some(k => k.scrollWidth > k.clientWidth + 1) || el.scrollHeight > el.clientHeight + 1 : false;
        const floorEl = document.getElementById('floor');
        const offers = el ? [...el.querySelectorAll('.promo-l')].map(k => Math.round(k.offsetHeight / parseFloat(getComputedStyle(k).fontSize) / 1.14)) : [];   // lines each offer takes
        const cellW = Math.max(...[...document.querySelectorAll('#floor .unit')].map(u => u.getBoundingClientRect().width));
        const small = el ? Math.min(...[...el.children].map(k => parseFloat(getComputedStyle(k).fontSize))) : null;
        return { card: !!el, curtained: document.body.classList.contains('curtained'), head: hk ? hk.textContent.trim() : '',
                 overUnit: el ? units.some(u => hit(c, u)) : false, overSide: el ? hit(c, R(document.querySelector('.side'))) : false,
                 overRanger: el ? hit(c, R(document.querySelector('.ranger img'))) : false, overBand: el ? hit(c, document.getElementById('banner').classList.contains('show') ? R(document.getElementById('banner')) : null) : false,
                 clear: el ? rail.t - c.b : null, inFloor: el ? (c.l >= R(document.getElementById('floor')).l - 1 && c.r <= R(document.getElementById('floor')).r + 1) : null,
                 spill, small, lowest, rail: rail.t, wire: /gift cards/i.test((document.getElementById('railMsg') || {}).textContent || ''),
                 wide: el ? el.classList.contains('wide') : false, cols: getComputedStyle(floorEl).gridTemplateColumns.split(' ').length,
                 offers, twoCells: el ? (c.r - c.l) > cellW * 1.2 : false, across6: floorEl.classList.contains('across6'),
                 wx: ((document.getElementById('wxDeg') || {}).textContent || '') + ((document.getElementById('wxIco') || {}).textContent || '') };
      });
      const n = cs.name;
      const errs = cs.noWx ? errors.filter(e => !/net::ERR_FAILED/.test(e)) : errors;      // the request this case refuses on purpose
      say(errs.length === 0, `${n}: no page errors` + (errs.length ? ' -> ' + errs.slice(0, 2).join(' | ') : ''));
      say(!L.curtained, `${n}: the doors are open in this check`);
      say(L.card === cs.card, `${n}: card ${L.card ? 'drawn' : 'not drawn'} (expected ${cs.card ? 'drawn' : 'not drawn'})`);
      if (L.card) {
        say(!L.overUnit && !L.overSide && !L.overRanger && !L.overBand && L.inFloor, `${n}: the card sits in its own space (tank ${L.overUnit}, Also Pouring ${L.overSide}, ranger ${L.overRanger}, band ${L.overBand})`);
        say(L.clear >= 24, `${n}: the card clears the rail by 24px+ (${Math.round(L.clear)}px)`);
        say(!L.spill, `${n}: nothing on the card spills`);
        say(L.small >= 13, `${n}: the smallest line on the card is ${L.small}px`);
        if (cs.wide !== undefined) say(L.wide === cs.wide && L.twoCells === cs.wide, `${n}: the card takes ${L.wide ? 'two cells' : 'one cell'} (expected ${cs.wide ? 'two' : 'one'})`);
        if (cs.wide && cs.beers.card === card) say(L.offers.every(k => k === 1), `${n}: each offer sits on one line (${L.offers.join(', ')})`);
      }
      if (cs.cols) say(L.cols === cs.cols && L.across6 === (cs.cols >= 6 && cs.beers.beers.length > 6), `${n}: ${L.cols} across (expected ${cs.cols}), six-across type sizes ${L.across6 ? 'on' : 'off'}`);
      if (L.card && cs.wide && cs.beers.card === card) {
        // the TV's Windows browser draws type about 5% wider than this one (the same stand-in the tap sweep uses): the offers must still hold their lines
        await page.addStyleTag({ content: '#promoCard .promo-l{letter-spacing:.045em !important} #promoCard .promo-l b{letter-spacing:calc(.2px + .045em) !important}' });
        await new Promise(r => setTimeout(r, 200));
        const W = await page.evaluate(() => { const el = document.getElementById('promoCard');
          return { offers: [...el.querySelectorAll('.promo-l')].map(k => Math.round(k.offsetHeight / parseFloat(getComputedStyle(k).fontSize) / 1.14)),
                   spill: [...el.children].some(k => k.scrollWidth > k.clientWidth + 1) }; });
        say(W.offers.every(k => k === 1) && !W.spill, `${n}: each offer still sits on one line with type 5% wider (${W.offers.join(', ')})`);
      }
      // 20px here, not the 24 of the scenes above: nine taps across five columns sits at 22 with or without a card
      say(L.lowest <= L.rail - 20, `${n}: every beer card still clears the rail (lowest ${Math.round(L.lowest)}, rail ${Math.round(L.rail)})`);
      say(L.wire === cs.wire, `${n}: ticker ${L.wire ? 'carries' : 'does not carry'} the card's line (expected ${cs.wire ? 'carries' : 'not'})`);
      if (cs.noWx) say(L.wx.trim() === '', `${n}: the header claims no weather ("${L.wx.trim()}")`);
      if (cs.head) say(cs.head.test(L.head), `${n}: header line reads "${L.head}"`);
      await page.close();
    }
  }

  if (compareTo) {
    const { PNG } = require('pngjs'); const pixelmatch = require('pixelmatch');
    const shots = [];
    for (const f of [target, compareTo]) {
      const { page } = await open(browser, f, '2026-09-19T14:00:00-06:00', true);
      shots.push(PNG.sync.read(Buffer.from(await page.screenshot({ type: 'png' }))));
      await page.close();
    }
    const [a, b] = shots;
    const diff = pixelmatch(a.data, b.data, null, a.width, a.height, { threshold: 0.15 });
    const pct = diff / (a.width * a.height) * 100;
    say(pct < 0.5, `pixel diff vs ${path.basename(compareTo)}: ${pct.toFixed(3)}% of pixels`);
  }

  await browser.close();
  console.log(failed ? `\n${failed} check(s) failed - not publishing` : '\nall checks passed');
  process.exit(failed ? 1 : 0);
})().catch(e => { console.error('check crashed:', e); process.exit(2); });
