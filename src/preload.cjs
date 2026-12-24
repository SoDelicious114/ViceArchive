'use strict';
const { contextBridge, ipcRenderer } = require('electron');

contextBridge.exposeInMainWorld('vice', {
  call: (action, value) => ipcRenderer.invoke('desk', action, value),
  window: (cmd) => ipcRenderer.send('window', cmd),
  closing: (fn) => {
    ipcRenderer.removeAllListeners('closing');
    ipcRenderer.on('closing', () => fn());
  },
});
