'use strict';
// 仅供发布者使用：私钥使用当前 Windows 用户的 DPAPI 加密保存在仓库之外，绝不随源码或成品分发。
const fs = require('node:fs');
const path = require('node:path');
const crypto = require('node:crypto');
const zlib = require('node:zlib');
const cp = require('node:child_process');
const assert = require('node:assert/strict');

const root = path.resolve(__dirname, '..');
const src = path.join(root, 'src');
const pub = path.join(src, 'release-key.json');

function protectedBytes(data, decode) {
  const op = decode ? 'Unprotect' : 'Protect';
  const script =
    "$ErrorActionPreference='Stop';Add-Type -AssemblyName System.Security;" +
    '$b=[Convert]::FromBase64String([Console]::In.ReadToEnd());' +
    '[Console]::Write([Convert]::ToBase64String([System.Security.Cryptography.ProtectedData]::' +
    op +
    '($b,$null,[System.Security.Cryptography.DataProtectionScope]::CurrentUser)))';
  const psExe = path.join(process.env.SystemRoot || 'C:\\Windows', 'System32', 'WindowsPowerShell', 'v1.0', 'powershell.exe');
  const p = cp.spawnSync(psExe, ['-NoProfile', '-NonInteractive', '-Command', script], {
    input: data.toString('base64'),
    encoding: 'utf8',
    windowsHide: true,
  });
  if (p.status !== 0 || !p.stdout) {
    throw new Error('Windows 当前用户无法操作此 DPAPI 发布密钥。');
  }
  return Buffer.from(p.stdout, 'base64');
}

function collectFiles(baseDir, curDir = baseDir, acc = []) {
  for (const name of fs.readdirSync(curDir).sort()) {
    if (name === '__pycache__' || name.endsWith('.pyc')) continue;
    const full = path.join(curDir, name);
    const st = fs.lstatSync(full);
    if (st.isDirectory()) {
      collectFiles(baseDir, full, acc);
    } else if (st.isFile()) {
      const rel = path.relative(baseDir, full).split(path.sep).join('/');
      acc.push([rel, fs.readFileSync(full).toString('base64')]);
    }
  }
  return acc;
}

function bundle(dir, key) {
  const files = collectFiles(dir).sort((a, b) => (a[0] < b[0] ? -1 : a[0] > b[0] ? 1 : 0));
  const version = JSON.parse(fs.readFileSync(path.join(dir, 'package.json'), 'utf8')).version;
  const manifest = Buffer.from(
    JSON.stringify({
      app: 'ViceArchive',
      format: 1,
      runtime: '43.3.0',
      version,
      files,
    }),
    'utf8'
  );
  const compressed = zlib.gzipSync(manifest, { level: 9 });
  return Buffer.concat([crypto.sign(null, compressed, key), compressed]);
}

module.exports = { bundle };

if (require.main === module) {
  const [action, file] = process.argv.slice(2);
  if (!file || !['init', 'sign'].includes(action)) {
    throw new Error('用法: node tools/release.cjs init|sign <仓库以外的 DPAPI 密钥路径>');
  }
  const keyFile = path.resolve(file);
  assert(!keyFile.toLowerCase().startsWith(root.toLowerCase() + path.sep), '签名私钥文件严禁存放在 Git 仓库目录内！');

  if (action === 'init') {
    assert(!fs.existsSync(keyFile) && !fs.existsSync(pub), '已存在发布签名密钥，停止重复初始化。');
    fs.mkdirSync(path.dirname(keyFile), { recursive: true });
    const { publicKey, privateKey } = crypto.generateKeyPairSync('ed25519');
    fs.writeFileSync(keyFile, protectedBytes(privateKey.export({ type: 'pkcs8', format: 'der' }), false), { flag: 'wx' });
    fs.writeFileSync(pub, JSON.stringify(publicKey.export({ format: 'jwk' })) + '\n', { flag: 'wx' });
    console.log('已创建 Windows 当前用户 DPAPI 加密私钥与公开验签公钥 (src/release-key.json)。');
  } else {
    const key = crypto.createPrivateKey({
      key: protectedBytes(fs.readFileSync(keyFile), true),
      type: 'pkcs8',
      format: 'der',
    });
    assert.deepEqual(crypto.createPublicKey(key).export({ format: 'jwk' }), require(pub));

    const v = require('../src/package.json').version;
    const relDir = path.join(root, 'release');
    fs.mkdirSync(relDir, { recursive: true });
    const appDir = path.join(root, 'dist', '罪城档案-' + v, 'resources', 'app');
    const zipFile = path.join(relDir, 'ViceArchive-' + v + '-Windows-x64.zip');
    const vauFile = path.join(relDir, 'ViceArchive-' + v + '.vau');

    const data = bundle(appDir, key);
    require('../src/update-store.cjs').verify(data, v);
    fs.writeFileSync(vauFile, data);

    const targets = fs.existsSync(zipFile) ? [zipFile, vauFile] : [vauFile];
    const sums =
      targets
        .map((f) => crypto.createHash('sha256').update(fs.readFileSync(f)).digest('hex') + '  ' + path.basename(f))
        .join('\n') + '\n';
    fs.writeFileSync(path.join(relDir, 'SHA256SUMS-' + v + '.txt'), sums);
    console.log(sums.trim());
  }
}
