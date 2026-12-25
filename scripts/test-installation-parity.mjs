// QA only: compare the real browser calculator/cart work subtotal with the server.
// Run at repo root: node scripts/test-installation-parity.mjs
import assert from 'node:assert/strict';
import fs from 'node:fs';
import vm from 'node:vm';
import { spawnSync } from 'node:child_process';

const window = {};
const context = vm.createContext({window});
for (const file of ['data/service-rates.js', 'data/calc-core.js', 'cart-state.js']) {
  vm.runInContext(fs.readFileSync(file, 'utf8'), context, {filename:file});
}
const rates = window.ALTCAM_RATES;
const browserCore = window.ALTCAM_CALC_CORE;
const configs = [];
for (let indoor = 0; indoor <= 100; indoor++) {
  for (let outdoor = 0; outdoor <= 100; outdoor++) {
    for (const nvr of [false, true]) for (const mobile of [false, true]) {
      configs.push({indoor, outdoor, nvr, mobile});
    }
  }
}
const py = spawnSync(process.env.PYTHON || 'python', ['-c',
  'import sys,json; from bot.web.order_pricing import installation_quote; print(json.dumps([installation_quote(c)[1] for c in json.load(sys.stdin)]))'
], {input:JSON.stringify(configs), encoding:'utf8', maxBuffer:8*1024*1024});
assert.equal(py.status, 0, py.stderr || String(py.error));
const server = JSON.parse(py.stdout);
assert.equal(server.length, configs.length);
for (const [i, c] of configs.entries()) {
  const browser = window.AltcamCart.install(c, rates);
  const calculatorWork = browserCore.cameraInstallTotal(c.indoor, rates.video.indoorCamera) +
    browserCore.cameraInstallTotal(c.outdoor, rates.video.outdoorCamera) +
    (c.indoor+c.outdoor ? (c.nvr ? rates.video.recorderSetup : 0)+(c.mobile ? rates.video.mobileAppSetup : 0) : 0);
  assert.equal(browser, calculatorWork, JSON.stringify(c));
  assert.equal(server[i], browser, JSON.stringify(c));
}
console.log(`Parity: ${configs.length} camera-count and setup combinations match browser cart, calculation core and server.`);
