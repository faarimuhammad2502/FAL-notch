const { contextBridge, ipcRenderer, webUtils } = require('electron');

contextBridge.exposeInMainWorld('falAPI', {
  setIgnoreMouse: (ignore) => ipcRenderer.send('set-ignore-mouse', ignore),
  openSettings: () => ipcRenderer.send('open-settings'),
  restartFAL: () => ipcRenderer.send('restart-fal'),
  quitFAL: () => ipcRenderer.send('quit-fal'),
  winControl: (cmd) => ipcRenderer.send('win-control', cmd),
  startDrag: (filePath) => ipcRenderer.send('start-drag', filePath),
  getFilePath: (file) => {
    try {
      return webUtils.getPathForFile(file);
    } catch {
      return file.path || '';
    }
  }
});
