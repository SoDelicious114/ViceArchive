'use strict';
const path = require('node:path');
const fs = require('node:fs');
const crypto = require('node:crypto');
const zlib = require('node:zlib');

const maxBytes = 24 * 1024 * 1024;
const maxCompressedBytes = 12 * 1024 * 1024;

function loadDefaultReleaseKey() {
  return crypto.createPublicKey({ key: require('./release-key.json'), format: 'jwk' });
}

const valid = (v) => typeof v === 'string' && /^(?:0|[1-9]\d{0,5})(?:\.(?:0|[1-9]\d{0,5})){2}$/.test(v);

function check(cond, msg = '更新包校验失败，已保留当前版本。') {
  if (!cond) throw new Error(msg);
}

function compare(a, b) {
  check(valid(a) && valid(b), '版本号无效。');
  const x = a.split('.').map(Number);
  const y = b.split('.').map(Number);
  return x[0] - y[0] || x[1] - y[1] || x[2] - y[2];
}

function validRelPath(rel) {
  if (typeof rel !== 'string' || rel.includes('\\') || rel.includes('..')) return false;
  if (!/^(?:(?:backend|data)\/)?[a-zA-Z0-9_-]{1,72}\.(cjs|js|css|html|png|svg|txt|json|py)$/.test(rel)) return false;
  const baseName = rel.split('/').pop();
  if (/^(con|prn|aux|nul|com\d|lpt\d)\./i.test(baseName)) return false;
  return true;
}

function verify(data, v, key = loadDefaultReleaseKey()) {
  check(Buffer.isBuffer(data) && data.length > 64 && data.length <= maxCompressedBytes);
  const sig = data.subarray(0, 64);
  const signedBody = data.subarray(64);
  // 先验签 Ed25519，通过后才允许解压，彻底杜绝未签名压缩炸弹
  check(crypto.verify(null, signedBody, key, sig), '更新包数字签名不符，已拒绝安装。');
  let rawJson;
  try {
    rawJson = zlib.gunzipSync(signedBody, { maxOutputLength: maxBytes });
  } catch {
    throw new Error('更新包压缩数据损坏，已保留当前版本。');
  }
  const m = JSON.parse(rawJson.toString('utf8'));
  check(valid(v) && m.version === v && m.app === 'ViceArchive');
  check(m.format === 1 && m.runtime === '43.3.0', '新版需要更换运行库，请前往发布页下载完整便携版。');
  check(Array.isArray(m.files) && m.files.length >= 5 && m.files.length <= 256);

  const names = new Map();
  const seen = new Set();
  let totalBytes = 0;
  for (const entry of m.files) {
    check(Array.isArray(entry) && entry.length === 2);
    const [rel, b64] = entry;
    check(validRelPath(rel) && !seen.has(rel.toLowerCase()));
    check(typeof b64 === 'string');
    const content = Buffer.from(b64, 'base64');
    check(b64 === content.toString('base64'));
    totalBytes += content.length;
    check(totalBytes <= maxBytes);
    seen.add(rel.toLowerCase());
    names.set(rel, content);
  }

  for (const req of ['index.html', 'ui.js', 'desktop.cjs', 'preload.cjs', 'package.json']) {
    check(names.has(req));
  }
  const pkg = JSON.parse(names.get('package.json').toString('utf8'));
  check(pkg.version === v && pkg.name === 'vice-archive' && pkg.main === 'main.cjs');
  return names;
}

function listRelFilesNoSymlink(baseDir, curDir = baseDir, out = []) {
  const st = fs.lstatSync(curDir);
  check(!st.isSymbolicLink() && st.isDirectory());
  for (const ent of fs.readdirSync(curDir)) {
    // 忽略 Python 运行后自动生成的字节码缓存目录
    if (ent === '__pycache__' || ent.endsWith('.pyc')) continue;
    const full = path.join(curDir, ent);
    const fst = fs.lstatSync(full);
    check(!fst.isSymbolicLink());
    if (fst.isDirectory()) {
      listRelFilesNoSymlink(baseDir, full, out);
    } else if (fst.isFile()) {
      out.push(path.relative(baseDir, full).split(path.sep).join('/'));
    } else {
      check(false);
    }
  }
  return out;
}

function store(root, base, key = null) {
  const getKey = () => key || loadDefaultReleaseKey();
  const stateFile = path.join(root, 'state.json');

  const read = () => {
    try {
      const s = JSON.parse(fs.readFileSync(stateFile, 'utf8'));
      return {
        active: valid(s.active) ? s.active : null,
        pending: valid(s.pending) ? s.pending : null,
      };
    } catch {
      return { active: null, pending: null };
    }
  };

  function persist(s) {
    fs.mkdirSync(root, { recursive: true });
    const stage = path.join(root, crypto.randomUUID() + '.tmp');
    fs.writeFileSync(stage, JSON.stringify(s), { flag: 'wx', flush: true });
    fs.renameSync(stage, stateFile);
  }

  function folder(v) {
    check(valid(v));
    return path.join(root, 'v' + v);
  }

  function checked(v) {
    const dir = folder(v);
    const sigFile = path.join(dir, 'signed.vau');
    check(!fs.lstatSync(dir).isSymbolicLink() && fs.lstatSync(sigFile).isFile() && fs.statSync(sigFile).size <= maxCompressedBytes);
    const files = verify(fs.readFileSync(sigFile), v, getKey());
    const diskRels = listRelFilesNoSymlink(dir).filter((r) => r !== 'signed.vau');
    check(diskRels.length === files.size);
    for (const [rel, buf] of files) {
      const f = path.join(dir, ...rel.split('/'));
      const fst = fs.lstatSync(f);
      check(!fst.isSymbolicLink() && fst.isFile() && fst.size === buf.length && fs.readFileSync(f).equals(buf));
    }
    return dir;
  }

  function install(bytes, v, current) {
    check(compare(v, current) > 0 && compare(v, base) > 0, '此版本无需更新。');
    const files = verify(bytes, v, getKey());
    fs.mkdirSync(root, { recursive: true });
    const dest = folder(v);
    if (fs.existsSync(dest)) {
      try {
        checked(v);
        check(fs.readFileSync(path.join(dest, 'signed.vau')).equals(bytes));
      } catch {
        fs.renameSync(dest, path.join(root, 'corrupt-' + crypto.randomUUID()));
      }
    }
    if (!fs.existsSync(dest)) {
      const stage = fs.mkdtempSync(path.join(root, 'stage-'));
      fs.writeFileSync(path.join(stage, 'signed.vau'), bytes, { flag: 'wx', flush: true });
      for (const [rel, buf] of files) {
        const target = path.join(stage, ...rel.split('/'));
        fs.mkdirSync(path.dirname(target), { recursive: true });
        fs.writeFileSync(target, buf, { flag: 'wx' });
      }
      fs.renameSync(stage, dest);
    }
    checked(v);
    persist({ active: current === base ? null : current, pending: v });
  }

  function select() {
    const s = read();
    // 试运行前先清除 pending 标记；若渲染器未完成初始化并回报 updatedReady，下次自动回退上一稳定版
    if (s.pending) {
      try {
        persist({ active: s.active, pending: null });
        if (compare(s.pending, s.active || base) > 0 && compare(s.pending, base) > 0) {
          const dir = checked(s.pending);
          return {
            dir,
            version: s.pending,
            trial: true,
            confirm: () => persist({ active: s.pending, pending: null }),
          };
        }
      } catch {}
    }
    if (s.active && compare(s.active, base) > 0) {
      try {
        return { dir: checked(s.active), version: s.active, trial: false, confirm: () => {} };
      } catch {}
    }
    return { dir: null, version: base, trial: false, confirm: () => {} };
  }

  return {
    install,
    select,
    reset: () => persist({ active: null, pending: null }),
  };
}

module.exports = { store, verify, valid, compare, maxBytes, maxCompressedBytes, check };
