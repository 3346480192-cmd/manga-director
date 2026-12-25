/* Decode the actual local reader in a clean, offline Chromium context. */
const fs = require('node:fs');
const path = require('node:path');
const os = require('node:os');
const assert = require('node:assert/strict');
const {pathToFileURL} = require('node:url');
const {chromium} = require(require.resolve('playwright', {paths: [
  __dirname, path.join(os.homedir(), '.cache/codex-runtimes/codex-primary-runtime/dependencies/node')
]}));

async function check(folder, executablePath) {
  const file = pathToFileURL(path.resolve(folder, '阅读版.html')).href;
  const report = JSON.parse(fs.readFileSync(path.join(folder, '发布记录.json'), 'utf8'));
  const browser = await chromium.launch(executablePath ? {executablePath} : {channel: 'msedge'});
  try {
    const page = await browser.newPage({offline: true});
    await page.route('**/*', r => r.request().url() === file ? r.continue() : r.abort());
    await page.goto(file, {timeout: 120000});
    const sizes = await page.locator('img').evaluateAll(async images => {
      const sizes = [];
      for (const img of images) {
        await img.decode();
        sizes.push([img.naturalWidth, img.naturalHeight]);
      }
      return sizes;
    });
    assert.deepEqual(sizes, report.pages.map(p => p.size));
    assert.equal(sizes.length, report.total);
    for (const index of [report.total, 1]) {
      await page.locator('nav a').nth(index === 1 ? 0 : 1).click();
      await page.waitForURL(file + '#p' + index);
      assert(await page.locator('#p' + index).evaluate(el =>
        el.getBoundingClientRect().top < innerHeight && el.getBoundingClientRect().bottom > 0));
    }
    console.log(JSON.stringify({decoded: sizes.length, navigation: true}));
  } finally {
    await browser.close();
  }
}
check(process.argv[2], process.argv[3]).catch(e => { console.error(e); process.exitCode = 1; });
