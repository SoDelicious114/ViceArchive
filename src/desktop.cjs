'use strict';
const { app, BrowserWindow, ipcMain, dialog, shell, session, clipboard } = require('electron');
const path = require('node:path');
const fs = require('node:fs');
const { spawn } = require('node:child_process');
const readline = require('node:readline');
const { controller, home } = require('./update.cjs');

function ancestorRoots() {
  const roots = [];
  for (const seed of [path.dirname(process.execPath), __dirname]) {
    let cur = seed;
    for (let i = 0; i < 6; i++) {
      const p = path.dirname(cur);
      if (!p || p === cur) break;
      cur = p;
      if (!roots.includes(cur)) roots.push(cur);
    }
  }
  return roots;
}

const BACKUP_ROOT = (() => {
  if (process.env.VICEARCHIVE_BACKUP_DIR) return path.resolve(process.env.VICEARCHIVE_BACKUP_DIR);
  for (const anc of ancestorRoots()) {
    const cand = path.join(anc, '存档备份');
    if (fs.existsSync(cand)) return cand;
  }
  const baseLocal = process.env.LOCALAPPDATA || app.getPath('appData');
  return path.join(baseLocal, 'ViceArchive', 'Backups');
})();

function resolvePythonExe() {
  const candidates = [
    process.env.VICEARCHIVE_PYTHON,
    path.join(path.dirname(process.execPath), 'python', 'python.exe'),
  ].filter(Boolean);

  for (const anc of ancestorRoots()) {
    candidates.push(path.join(anc, 'tools', 'py312', 'python.exe'));
  }

  const localApp = process.env.LOCALAPPDATA || '';
  if (localApp) {
    for (const ver of ['Python313', 'Python312', 'Python311', 'Python310']) {
      candidates.push(path.join(localApp, 'Programs', 'Python', ver, 'python.exe'));
    }
  }
  for (const p of candidates) {
    if (fs.existsSync(p)) return p;
  }
  return 'python';
}

class PythonEngineBridge {
  constructor() {
    this.proc = null;
    this.rl = null;
    this.seq = 1;
    this.pending = new Map();
    this.stderrTail = '';
  }

  ensureStarted() {
    if (this.proc && !this.proc.killed) return;
    const pyExe = resolvePythonExe();
    const scriptPath = path.join(__dirname, 'backend', 'gta6_engine.py');
    this.proc = spawn(pyExe, ['-u', scriptPath, '--stdio'], {
      cwd: __dirname,
      stdio: ['pipe', 'pipe', 'pipe'],
      windowsHide: true,
      env: {
        ...process.env,
        PYTHONIOENCODING: 'utf-8',
        PYTHONUTF8: '1',
        VICEARCHIVE_BACKUP_DIR: BACKUP_ROOT,
        VICEARCHIVE_EXE_DIR: path.dirname(process.execPath),
      },
    });

    this.rl = readline.createInterface({ input: this.proc.stdout, crlfDelay: Infinity });
    this.rl.on('line', (line) => {
      if (!line.trim()) return;
      let msg;
      try {
        msg = JSON.parse(line);
      } catch {
        return;
      }
      const waiter = this.pending.get(msg.id);
      if (waiter) {
        this.pending.delete(msg.id);
        if (msg.ok) waiter.resolve(msg.value);
        else waiter.reject(new Error(msg.error || '引擎执行失败'));
      }
    });

    this.proc.stderr.on('data', (chunk) => {
      this.stderrTail = (this.stderrTail + chunk.toString('utf8')).slice(-1800);
    });

    this.proc.on('exit', (code) => {
      const err = new Error('密码学引擎进程已退出 (code=' + code + ')' + (this.stderrTail ? '：' + this.stderrTail : ''));
      for (const [, waiter] of this.pending) waiter.reject(err);
      this.pending.clear();
      this.proc = null;
    });
  }

  request(action, payload = null) {
    this.ensureStarted();
    const id = this.seq++;
    return new Promise((resolve, reject) => {
      this.pending.set(id, { resolve, reject });
      try {
        this.proc.stdin.write(JSON.stringify({ id, action, payload }) + '\n', 'utf8');
      } catch (e) {
        this.pending.delete(id);
        reject(e);
      }
    });
  }

  shutdown() {
    if (this.proc && !this.proc.killed) {
      try {
        this.proc.stdin.end();
        this.proc.kill();
      } catch {}
    }
    this.proc = null;
  }
}

module.exports = function start({ version, base = version, cache = null, ready = () => {}, failed = () => {} }) {
  const bridge = new PythonEngineBridge();
  const updater = cache ? controller(version, cache) : null;
  let win = null;
  let currentSaveDir = '';
  let closing = false;
  let dirty = false;
  let working = false;
  let cachedDict = null;

  app.on('second-instance', () => {
    if (win) {
      if (win.isMinimized()) win.restore();
      win.focus();
    }
  });

  app.on('before-quit', () => {
    bridge.shutdown();
  });

  function formatError(e) {
    const m = e?.message || String(e || '');
    if (e?.code === 'ENOENT') return '未找到目标文件或目录，请确认存档路径与 GTA 6 主程序位置是否完整。';
    if (e?.code === 'EACCES' || e?.code === 'EPERM') return '存档目录写入受限或正在被游戏占用，请先退出 GTA 6 后再保存。';
    return m || '操作未能完成，请重试。';
  }

  async function invoke(action, value) {
    if (action === 'init') {
      if (!cachedDict) {
        const dictFile = path.join(__dirname, 'data', 'gta6_dict.json');
        cachedDict = JSON.parse(fs.readFileSync(dictFile, 'utf8'));
      }
      const ping = await bridge.request('ping');
      const scan = await bridge.request('scan');
      return { version, dict: cachedDict, ping, scan, backupRoot: BACKUP_ROOT };
    }
    if (action === 'status') {
      return await bridge.request('status');
    }
    if (action === 'scan') {
      return await bridge.request('scan', null);
    }
    if (action === 'chooseDir') {
      if (dirty) throw new Error('请先保存或撤销当前更改，再切换其他存档目录。');
      const res = await dialog.showOpenDialog(win, {
        title: '选择 GTA 6 (VODKA) 存档根目录或包含文件 0 与 1 的版本目录',
        properties: ['openDirectory'],
        defaultPath: currentSaveDir || undefined,
      });
      if (res.canceled || !res.filePaths.length) return null;
      return await bridge.request('scan', res.filePaths[0]);
    }
    if (action === 'openSave') {
      if (dirty) throw new Error('请先保存或撤销当前更改，再切换存档槽位。');
      const data = await bridge.request('open', value);
      currentSaveDir = data.source;
      return data;
    }
    if (action === 'reload') {
      const data = await bridge.request('reload');
      currentSaveDir = data.source;
      return data;
    }
    if (action === 'save') {
      const data = await bridge.request('save', value);
      currentSaveDir = data.source;
      return data;
    }
    if (action === 'backup') {
      return await bridge.request('backup');
    }
    if (action === 'restore') {
      if (dirty) throw new Error('请先保存或撤销当前更改，再执行备份还原。');
      const data = await bridge.request('restore', value);
      currentSaveDir = data.source;
      return data;
    }
    if (action === 'rawBlock') {
      return await bridge.request('rawBlock', value);
    }
    if (action === 'card') {
      return await bridge.request('card', value);
    }
    if (action === 'copyPath') {
      const target = value || currentSaveDir;
      if (!target) throw new Error('当前没有可复制的路径。');
      clipboard.writeText(String(target));
      return true;
    }
    if (action === 'folder') {
      const dir = value === 'backup' ? BACKUP_ROOT : (value && value !== 'source' ? String(value) : currentSaveDir);
      if (!dir) throw new Error('请先加载一个存档。');
      if (value === 'backup') fs.mkdirSync(dir, { recursive: true });
      const errMsg = await shell.openPath(dir);
      if (errMsg) throw new Error('无法打开文件夹：' + errMsg);
      return true;
    }
    if (action === 'exportJsav') {
      if (!currentSaveDir) throw new Error('请先打开一个存档。');
      const res = await dialog.showSaveDialog(win, {
        title: '导出解密后的明文 JSAV 存档文件',
        defaultPath: path.join(BACKUP_ROOT, 'decrypted_save.jsav.bin'),
        filters: [{ name: 'GTA 6 明文 JSAV 容器 (*.jsav.bin)', extensions: ['bin', 'jsav'] }],
      });
      if (res.canceled || !res.filePath) return null;
      return await bridge.request('exportJsav', res.filePath);
    }
    if (action === 'importJsav') {
      if (dirty) throw new Error('请先保存或撤销当前更改，再导入外部 JSAV 文件。');
      if (!currentSaveDir) throw new Error('请先打开目标存档槽位。');
      const res = await dialog.showOpenDialog(win, {
        title: '选择要导入并重签名写回的明文 JSAV 文件',
        properties: ['openFile'],
        filters: [{ name: 'GTA 6 明文 JSAV 文件 (*.bin;*.jsav)', extensions: ['bin', 'jsav'] }],
      });
      if (res.canceled || !res.filePaths.length) return null;
      return await bridge.request('importJsav', res.filePaths[0]);
    }
    if (action === 'updateInfo') {
      return { current: version, base, prepared: updater ? updater.prepared() : null };
    }
    if (action === 'updateCheck') {
      if (!updater) throw new Error('当前环境未启用自动更新存储。');
      return await updater.checkRelease();
    }
    if (action === 'updateWeb') {
      await shell.openExternal(home);
      return true;
    }
    if (['updateDownload', 'updateRestart', 'updateReset'].includes(action)) {
      if (!updater || !cache) throw new Error('当前环境未启用自动更新存储。');
      if (dirty) throw new Error('请先保存或撤销当前存档更改，再执行软件更新或切换版本。');
      if (action === 'updateDownload') {
        return await updater.prepare(value, (n) => win?.webContents.send('updateProgress', n));
      }
      if (action === 'updateReset') {
        if (version === base) throw new Error('当前已经是便携包随附版本。');
        cache.reset();
      } else if (!updater.prepared()) {
        throw new Error('请先下载并校验新版本更新包。');
      }
      closing = true;
      bridge.shutdown();
      setImmediate(() => {
        app.relaunch();
        app.quit();
      });
      return true;
    }
    throw new Error('未知桌面请求: ' + action);
  }

  ipcMain.handle('desk', async (ev, action, value) => {
    if (!win || ev.sender !== win.webContents || ev.senderFrame !== win.webContents.mainFrame) {
      return { error: '非法调用来源。' };
    }
    // 允许卡片缩略图并行读取，不阻塞主 working 锁
    if (action === 'card') {
      try {
        return { value: await invoke(action, value) };
      } catch (e) {
        return { error: formatError(e) };
      }
    }
    if (working) return { error: '正在处理上一项操作，请稍候。' };
    working = true;
    try {
      return { value: await invoke(action, value) };
    } catch (e) {
      return { error: formatError(e) };
    } finally {
      working = false;
    }
  });

  ipcMain.on('window', (ev, cmd) => {
    if (!win || ev.sender !== win.webContents) return;
    if (cmd === 'updatedReady') {
      ready();
      return;
    }
    if (cmd === 'updateCancel') {
      updater?.cancel();
      return;
    }
    if (cmd === 'min') win.minimize();
    else if (cmd === 'max') win.isMaximized() ? win.unmaximize() : win.maximize();
    else if (cmd === 'dirty') dirty = true;
    else if (cmd === 'clean') dirty = false;
    else if (cmd === 'close') win.close();
    else if (cmd === 'quit' && !working) {
      closing = true;
      win.close();
    }
  });

  app.whenReady().then(() => {
    session.defaultSession.setPermissionRequestHandler((wc, perm, cb) => cb(false));
    session.defaultSession.webRequest.onBeforeRequest(
      { urls: ['http://*/*', 'https://*/*', 'ws://*/*', 'wss://*/*'] },
      (details, cb) => cb({ cancel: true })
    );

    win = new BrowserWindow({
      width: 1380,
      height: 900,
      minWidth: 1020,
      minHeight: 680,
      frame: false,
      show: false,
      backgroundColor: '#f5f5f7',
      icon: path.join(__dirname, 'mark.png'),
      autoHideMenuBar: true,
      webPreferences: {
        preload: path.join(__dirname, 'preload.cjs'),
        sandbox: true,
        contextIsolation: true,
        nodeIntegration: false,
        devTools: false,
        webviewTag: false,
      },
    });

    win.webContents.on('render-process-gone', () => failed());
    win.webContents.on('preload-error', () => failed());
    win.setMenu(null);
    win.webContents.setWindowOpenHandler(() => ({ action: 'deny' }));
    win.webContents.on('will-navigate', (ev) => ev.preventDefault());
    win.webContents.on('before-input-event', (ev, input) => {
      if (input.key === 'F5' || (input.control && input.key.toLowerCase() === 'r')) {
        ev.preventDefault();
      }
    });

    win.once('ready-to-show', () => win.show());
    win.on('close', (ev) => {
      if (working) {
        ev.preventDefault();
        return;
      }
      if (!closing && dirty && !win.webContents.isCrashed()) {
        ev.preventDefault();
        win.webContents.send('closing');
      }
    });
    win.on('closed', () => {
      win = null;
      bridge.shutdown();
      app.quit();
    });

    win.loadFile(path.join(__dirname, 'index.html')).catch(failed);
  }).catch(failed);

  app.on('window-all-closed', () => {
    bridge.shutdown();
    app.quit();
  });
};
