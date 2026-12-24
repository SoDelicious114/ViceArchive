'use strict';
const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const os = require('node:os');
const path = require('node:path');
const crypto = require('node:crypto');
const zlib = require('node:zlib');

const { store, verify, compare, valid } = require('../src/update-store.cjs');
const { allowed, inspect, controller } = require('../src/update.cjs');
const { bundle } = require('../tools/release.cjs');

const { privateKey, publicKey } = crypto.generateKeyPairSync('ed25519');

function setup(t, version = '2.2.0') {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'vice-update-test-'));
  t.after(() => fs.rmSync(dir, { recursive: true, force: true }));
  const app = path.join(dir, 'app');
  fs.mkdirSync(path.join(app, 'backend'), { recursive: true });
  fs.mkdirSync(path.join(app, 'data'), { recursive: true });
  for (const n of ['desktop.cjs', 'ui.js', 'preload.cjs', 'index.html', 'style.css', 'icons.js']) {
    fs.writeFileSync(path.join(app, n), 'test-' + n);
  }
  fs.writeFileSync(path.join(app, 'backend', 'gta6_engine.py'), '# engine py');
  fs.writeFileSync(path.join(app, 'data', 'gta6_dict.json'), '{"version":"' + version + '"}');
  fs.writeFileSync(
    path.join(app, 'package.json'),
    JSON.stringify({ name: 'vice-archive', main: 'main.cjs', version })
  );

  const bytes = bundle(app, privateKey);
  const name = 'ViceArchive-' + version + '.vau';
  const asset = {
    name,
    state: 'uploaded',
    size: bytes.length,
    digest: 'sha256:' + crypto.createHash('sha256').update(bytes).digest('hex'),
    browser_download_url: 'https://github.com/SoDelicious114/ViceArchive/releases/download/v' + version + '/' + name,
  };
  const info = {
    tag_name: 'v' + version,
    prerelease: false,
    draft: false,
    assets: [asset],
    body: '### 罪城档案更新说明\n新增功能与修复\n### 下载与使用前须知\n请备份存档',
  };
  const cache = store(path.join(dir, 'versions'), '2.1.0', publicKey);
  return { dir, asset, app, cache, bytes, info };
}

test('严格比较三段式版本号，拒绝预览版与非白名单/非 HTTPS 地址', () => {
  assert(compare('2.10.0', '2.9.9') > 0);
  for (const v of ['2.1', '2.2.0-rc1', '../2.1.0', '02.1.0', 'v2.1.0']) {
    assert(!valid(v));
  }
  for (const u of [
    'http://github.com',
    'https://attacker.github.com',
    'https://github.com:9000',
    'https://evil@github.com',
  ]) {
    assert(!allowed(u));
  }
  assert(allowed('https://release-assets.githubusercontent.com'));
  assert.throws(() => inspect({ tag_name: 'v2.2.0', prerelease: true, draft: false }, '2.1.0'));
});

test('仅信任固定仓库 SoDelicious114/ViceArchive 的正式版签名包', (t) => {
  const { info, asset } = setup(t);
  assert(inspect(info, '2.1.0').ready);
  assert(!inspect(info, '2.2.0').available);
  assert(!inspect(info, '2.3.0').available);
  asset.browser_download_url = asset.browser_download_url.replace('ViceArchive/', 'fork/');
  assert(!inspect(info, '2.1.0').ready);
  info.draft = true;
  assert.throws(() => inspect(info, '2.1.0'));
});

test('完整闭环：下载、SHA-256 核验、Ed25519 验签、子目录展开、试运行转正与磁盘篡改自动回退', async (t) => {
  const { info, cache, bytes } = setup(t);
  const updater = controller('2.1.0', cache, async (url) =>
    url.includes('api.github.com') ? Buffer.from(JSON.stringify(info)) : bytes
  );
  assert((await updater.checkRelease()).available);
  await assert.rejects(updater.prepare('3.0.0', () => {}));
  await updater.prepare('2.2.0', () => {});

  const next = cache.select();
  assert.equal(next.trial, true);
  assert.equal(next.version, '2.2.0');
  assert(fs.existsSync(path.join(next.dir, 'backend', 'gta6_engine.py')));
  assert(fs.existsSync(path.join(next.dir, 'data', 'gta6_dict.json')));

  next.confirm();
  assert.equal(cache.select().version, '2.2.0');

  // 篡改已安装热更新目录中的任意文件（包括子目录 Python 引擎）后立即自动回退基座版 2.1.0
  fs.writeFileSync(path.join(next.dir, 'backend', 'gta6_engine.py'), '# tampered!');
  assert.equal(cache.select().version, '2.1.0');
});

test('伪造签名、版本篡改、降级安装与目录穿越路径均被严格拦截', (t) => {
  const { bytes, cache } = setup(t);
  const wrongKey = crypto.generateKeyPairSync('ed25519').publicKey;
  assert.throws(() => verify(bytes, '2.2.0', wrongKey));
  assert.throws(() => verify(bytes, '2.2.1', publicKey));
  assert.throws(() => cache.install(bytes, '2.2.0', '2.3.0'));

  const bad = Buffer.from(bytes);
  bad[80] ^= 1;
  assert.throws(() => cache.install(bad, '2.2.0', '2.1.0'));

  const rawManifest = JSON.parse(zlib.gunzipSync(bytes.subarray(64)).toString('utf8'));
  rawManifest.files.push(['../outside.cjs', Buffer.from('x').toString('base64')]);
  const compBad = zlib.gzipSync(Buffer.from(JSON.stringify(rawManifest)));
  const signedTraversal = Buffer.concat([crypto.sign(null, compBad, privateKey), compBad]);
  assert.throws(() => cache.install(signedTraversal, '2.2.0', '2.1.0'));
  assert.equal(cache.select().version, '2.1.0');
});

test('下载截断损坏与中途取消均不会激活新版本', async (t) => {
  const { info, cache, bytes } = setup(t);
  const broken = controller('2.1.0', cache, async (url) =>
    url.includes('api.github.com') ? Buffer.from(JSON.stringify(info)) : bytes.subarray(4)
  );
  await broken.checkRelease();
  await assert.rejects(broken.prepare('2.2.0', () => {}), /不完整|校验值/);
  assert.equal(cache.select().version, '2.1.0');

  const cancel = controller('2.1.0', cache, async (url) => {
    if (url.includes('api.github.com')) return Buffer.from(JSON.stringify(info));
    cancel.cancel();
    return bytes;
  });
  await cancel.checkRelease();
  await assert.rejects(cancel.prepare('2.2.0', () => {}), /取消/);
  assert.equal(cache.select().version, '2.1.0');
});

test('试运行未收到就绪确认自动回退上一稳定版，且支持一键恢复随附基座版本', (t) => {
  const { cache, bytes } = setup(t, '2.2.0');
  const next = setup(t, '2.3.0');
  cache.install(bytes, '2.2.0', '2.1.0');
  cache.select().confirm();

  cache.install(next.bytes, '2.3.0', '2.2.0');
  // 首次试启动选择 2.3.0，但模拟崩溃未调用 confirm()
  assert.equal(cache.select().version, '2.3.0');
  // 第二次启动自动回退到已确认的 2.2.0
  const stable = cache.select();
  assert.equal(stable.version, '2.2.0');

  // 恢复随附基座版本 2.1.0
  cache.reset();
  assert.equal(cache.select().version, '2.1.0');
  assert(fs.existsSync(stable.dir));
});
