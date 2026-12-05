const { contextBridge, ipcRenderer, webUtils } = require('electron');

contextBridge.exposeInMainWorld('falAPI', {
  setIgnoreMouse: (ignore) => ipcRenderer.send('set-ignore-mouse', ignore),
  setNotchHitbox: (box) => ipcRenderer.send('notch-hitbox', box),
  onCursorInside: (cb) => ipcRenderer.on('cursor-inside', (_event, inside) => cb(inside)),
  openSettings: () => ipcRenderer.send('open-settings'),
  restartFAL: () => ipcRenderer.send('restart-fal'),
  quitFAL: () => ipcRenderer.send('quit-fal'),
  winControl: (cmd) => ipcRenderer.send('win-control', cmd),
  applyScale: (pct) => ipcRenderer.send('apply-scale', pct),
  startDrag: (filePath) => ipcRenderer.send('start-drag', filePath),
  getFilePath: (file) => {
    try {
      return webUtils.getPathForFile(file);
    } catch {
      return file.path || '';
    }
  }
});
