'use strict';
const { app, dialog } = require('electron');
const path = require('node:path');
const start = require('./desktop.cjs');

if (!app.requestSingleInstanceLock()) {
  app.quit();
  process.exit(0);
}

const baseLocal = process.env.LOCALAPPDATA || app.getPath('appData');
const dataRoot = path.join(baseLocal, 'ViceArchive');
app.setPath('userData', dataRoot);

const version = require('./package.json').version;

start({
  dataRoot,
  version,
  failed(err) {
    if (err) {
      try {
        dialog.showErrorBox('罪城档案启动异常', String(err.stack || err.message || err));
      } catch {}
    }
    app.quit();
  },
});
