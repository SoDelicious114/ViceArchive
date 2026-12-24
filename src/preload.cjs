'use strict';
const { contextBridge, ipcRenderer } = require('electron');

contextBridge.exposeInMainWorld('vice', {
  call: (action, value) => ipcRenderer.invoke('desk', action, value),
  window: (cmd) => ipcRenderer.send('window', cmd),
  progress: (fn) => {
    ipcRenderer.removeAllListeners('updateProgress');
    ipcRenderer.on('updateProgress', (_ev, n) => fn(n));
  },
  closing: (fn) => {
    ipcRenderer.removeAllListeners('closing');
    ipcRenderer.on('closing', () => fn());
  },
});
