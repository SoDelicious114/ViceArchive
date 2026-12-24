'use strict';
const { app, dialog } = require('electron');
const path = require('node:path');
const crypto = require('node:crypto');
const { store } = require('./update-store.cjs');

const base = require('./package.json').version;
const dataRoot = path.join(process.env.LOCALAPPDATA || app.getPath('appData'), 'ViceArchive');
app.setPath('userData', dataRoot);
app.setAppUserModelId('ViceArchive.Leonida');

if (!app.requestSingleInstanceLock()) {
  app.quit();
} else {
  const id = crypto.createHash('sha256').update(process.execPath.toLowerCase()).digest('hex').slice(0, 20);
  const cache = store(path.join(dataRoot, 'versions', id), base);
  const selected = cache.select();
  let settled = false;
  let watch = null;

  function failed(err) {
    if (settled) return;
    settled = true;
    clearTimeout(watch);
    if (selected.dir) {
      if (!selected.trial) cache.reset();
      app.relaunch();
      app.exit(1);
    } else {
      try {
        dialog.showErrorBox('罪城档案启动异常', String(err?.message || '无法启动程序，请重新解压完整便携包。'));
      } catch {}
      app.exit(1);
    }
  }

  function ready() {
    if (settled) return;
    try {
      selected.confirm();
      settled = true;
      clearTimeout(watch);
    } catch (e) {
      failed(e);
    }
  }

  if (selected.dir) {
    watch = setTimeout(failed, 60000);
  }

  try {
    const start = require(path.join(selected.dir || __dirname, 'desktop.cjs'));
    start({
      dataRoot,
      base,
      version: selected.version,
      cache,
      ready,
      failed,
    });
  } catch (e) {
    failed(e);
  }
}
