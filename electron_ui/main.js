const { app, BrowserWindow, ipcMain, screen, Tray, Menu, nativeImage } = require('electron');
const path = require('path');
const fs = require('fs');
const http = require('http');
const { spawn, execFile, execFileSync } = require('child_process');

app.name = 'FAL';
app.setName('FAL');
if (process.platform === 'win32') {
  app.setAppUserModelId('FAL.DynamicIsland');
}
const FAL_DIR = path.resolve(__dirname, '..');
let notchWin = null;
let settingsWin = null;
let tray = null;
let backendProc = null;
let notchHitbox = null;
let cursorInsideNotch = false;
let notchTopOffset = 0;

function isBackendAlive() {
  return new Promise((resolve) => {
    const req = http.get('http://127.0.0.1:5056/api/health', (res) => {
      let body = '';
      res.setEncoding('utf8');
      res.on('data', (chunk) => { body += chunk; });
      res.on('end', () => {
        try {
          const health = JSON.parse(body);
          resolve(res.statusCode === 200 && health.app === 'FAL');
        } catch {
          resolve(false);
        }
      });
    });
    req.on('error', () => resolve(false));
    req.setTimeout(500, () => {
      req.destroy();
      resolve(false);
    });
  });
}

async function ensureBackend() {
  if (await isBackendAlive()) return;
  const pyExe = process.env.FAL_PYTHON || 'python';
  const scriptPath = path.join(FAL_DIR, 'fal_backend.py');
  backendProc = spawn(pyExe, [scriptPath], {
    cwd: FAL_DIR,
    detached: false,
    windowsHide: true,
    stdio: 'ignore',
  });
  let spawnError = null;
  backendProc.once('error', (error) => { spawnError = error; });
  for (let attempt = 0; attempt < 25; attempt += 1) {
    await new Promise((resolve) => setTimeout(resolve, 200));
    if (await isBackendAlive()) return;
    if (spawnError || backendProc.exitCode !== null) break;
  }
  console.error('[FAL] Backend did not become ready.', spawnError || 'Health check timed out or port is occupied.');
  backendProc = null;
}

function createNotchWindow() {
  const primary = screen.getPrimaryDisplay();
  const sw = primary.bounds.width;
  const W = 720;
  const H = 340;
  const X = Math.floor((sw - W) / 2);

  notchWin = new BrowserWindow({
    width: W,
    height: H,
    x: X,
    y: notchTopOffset,
    frame: false,
    transparent: true,
    alwaysOnTop: true,
    skipTaskbar: true,
    resizable: false,
    hasShadow: false,
    show: false,
    webPreferences: {
      preload: path.join(__dirname, 'preload.js'),
      contextIsolation: true,
      nodeIntegration: false,
      sandbox: true,
    },
  });

  notchWin.setAlwaysOnTop(true, 'screen-saver');
  notchWin.setVisibleOnAllWorkspaces(true, { visibleOnFullScreen: true });
  notchWin.setIgnoreMouseEvents(true, { forward: true });
  notchWin.loadFile(path.join(__dirname, 'notch.html'));
  notchWin.once('ready-to-show', () => {
    notchWin.showInactive();
  });

  // Periodically assert top-most z-order over Windows taskbar/popups
  setInterval(() => {
    if (notchWin && !notchWin.isDestroyed() && notchWin.isVisible()) {
      notchWin.setAlwaysOnTop(true, 'screen-saver');
    }
  }, 1500);
}

function startCursorPoll() {
  setInterval(() => {
    if (!notchWin || notchWin.isDestroyed() || !notchHitbox || !notchWin.isVisible()) return;
    const bounds = notchWin.getContentBounds();
    const point = screen.getCursorScreenPoint();
    const x1 = bounds.x + notchHitbox.x * bounds.width;
    const x2 = x1 + notchHitbox.w * bounds.width;
    const y1 = bounds.y + notchHitbox.y * bounds.height;
    const y2 = y1 + notchHitbox.h * bounds.height;
    const inside = point.x >= x1 && point.x <= x2 && point.y >= y1 && point.y <= y2;
    if (inside === cursorInsideNotch) return;
    cursorInsideNotch = inside;
    notchWin.setIgnoreMouseEvents(!inside, inside ? undefined : { forward: true });
    notchWin.webContents.send('cursor-inside', inside);
  }, 70);
}

// MyDockFinder writes its config.ini as UTF-16LE; decode it correctly on every run.
function readTextSmart(filePath) {
  const buf = fs.readFileSync(filePath);
  if (buf.length >= 2 && buf[0] === 0xff && buf[1] === 0xfe) {
    return buf.toString('utf16le', 2);
  }
  if (buf.length >= 2 && buf[0] === 0xfe && buf[1] === 0xff) {
    const swapped = Buffer.from(buf.subarray(2));
    swapped.swap16();
    return swapped.toString('utf16le');
  }
  const start = buf.length >= 3 && buf[0] === 0xef && buf[1] === 0xbb && buf[2] === 0xbf ? 3 : 0;
  return buf.toString('utf8', start);
}

let mydockIniPath;
let mydockIniCheckedAt = 0;

function isMydockRunning() {
  try {
    const out = execFileSync(
      'tasklist',
      ['/FI', 'IMAGENAME eq Dock_64.exe', '/NH'],
      { timeout: 3000, windowsHide: true }
    ).toString();
    return /Dock_64\.exe/i.test(out);
  } catch {
    return false;
  }
}

// Only returns a path while MyDockFinder is actually running, so a machine that
// merely has it installed (but closed) keeps the notch flush at the top.
function findMydockFinderIni() {
  const now = Date.now();
  if (mydockIniPath !== undefined && now - mydockIniCheckedAt < 4000) {
    return mydockIniPath;
  }
  mydockIniCheckedAt = now;
  mydockIniPath = null;
  if (!isMydockRunning()) return null;
  try {
    const exePath = execFileSync(
      'powershell',
      ['-NoProfile', '-Command', "(Get-Process Dock_64 -ErrorAction SilentlyContinue | Select-Object -First 1).Path"],
      { timeout: 4000, windowsHide: true }
    ).toString().trim();
    if (exePath && fs.existsSync(exePath)) {
      const ini = path.join(path.dirname(exePath), 'config.ini');
      if (fs.existsSync(ini)) mydockIniPath = ini;
    }
  } catch {}
  if (!mydockIniPath) {
    const fallback = path.join('C:', 'Program Files (x86)', 'Steam', 'steamapps', 'common', 'MyDockFinder', 'config.ini');
    if (fs.existsSync(fallback)) mydockIniPath = fallback;
  }
  return mydockIniPath;
}

// Auto: sit on MyDockFinder's island line (menu bar height + small gap), so the
// notch never hugs the very top edge. DIP-based, so it survives scaling and
// other laptop resolutions. Falls back to flush (0) without MyDockFinder.
function resolveNotchTopOffset() {
  let cfg = {};
  try {
    cfg = JSON.parse(fs.readFileSync(path.join(FAL_DIR, 'config_fal.json'), 'utf8'));
  } catch {}
  const manual = cfg.notch_top_offset;
  if (manual !== undefined && manual !== null && manual !== '' && manual !== 'auto') {
    const value = Number(manual);
    if (Number.isFinite(value)) {
      // Manual offsets are entered in physical px (as the settings slider says).
      const electronScale = screen.getPrimaryDisplay().scaleFactor || 1;
      return Math.max(0, Math.min(240, Math.round(Math.max(0, value) / electronScale)));
    }
  }
  const iniPath = findMydockFinderIni();
  if (!iniPath) return 0;
  try {
    const ini = readTextSmart(iniPath);
    const height = /^finderheight\s*=\s*(\d+)/mi.exec(ini);
    const offset = /^offset_y\s*=\s*(-?\d+)/mi.exec(ini);
    const dpiMatch = /^screenDPI\s*=\s*([\d.]+)/mi.exec(ini);
    if (height) {
      const bar = parseInt(height[1], 10);
      const extra = offset ? parseInt(offset[1], 10) : 0;
      const ownDpi = dpiMatch ? parseFloat(dpiMatch[1]) : 1;
      // MyDockFinder sizes in its own DPI units; convert to physical px, then to
      // Electron DIP so the notch lands on the same line on any display/scale.
      const physical = (bar + extra + 6) * (Number.isFinite(ownDpi) && ownDpi > 0 ? ownDpi : 1);
      const electronScale = screen.getPrimaryDisplay().scaleFactor || 1;
      return Math.max(0, Math.min(240, Math.round(physical / electronScale)));
    }
  } catch {}
  return 0;
}

function refreshNotchPlacement() {
  const next = resolveNotchTopOffset();
  if (next === notchTopOffset) return;
  notchTopOffset = next;
  if (notchWin && !notchWin.isDestroyed()) {
    const b = notchWin.getBounds();
    notchWin.setBounds({ x: b.x, y: notchTopOffset, width: b.width, height: b.height });
  }
}

// Watch MyDockFinder start/stop in the background without ever blocking the UI thread.
function watchMydockFinder() {
  let wasRunning = findMydockFinderIni() !== null;
  setInterval(() => {
    execFile(
      'tasklist',
      ['/FI', 'IMAGENAME eq Dock_64.exe', '/NH'],
      { timeout: 3000, windowsHide: true },
      (error, stdout) => {
        if (error) return;
        const running = /Dock_64\.exe/i.test(stdout);
        if (running === wasRunning) return;
        wasRunning = running;
        mydockIniPath = undefined;
        mydockIniCheckedAt = 0;
        refreshNotchPlacement();
      }
    );
  }, 20000);
}

function getConfiguredScalePct() {
  try {
    const cfgPath = path.join(FAL_DIR, 'config_fal.json');
    if (fs.existsSync(cfgPath)) {
      const cfg = JSON.parse(fs.readFileSync(cfgPath, 'utf8'));
      const val = Number(cfg.ui_scale);
      if (!Number.isNaN(val) && val >= 75 && val <= 115) return val;
    }
  } catch {}
  return 85;
}

function applyScaleToWindows(pct) {
  const clamped = Math.max(75, Math.min(115, Number(pct) || 85));
  const scale = clamped / 100;
  notchTopOffset = resolveNotchTopOffset();
  if (notchWin && !notchWin.isDestroyed()) {
    const sw = screen.getPrimaryDisplay().bounds.width;
    const nw = Math.round(720 * scale);
    const nh = Math.round(340 * scale);
    notchWin.setBounds({ x: Math.floor((sw - nw) / 2), y: notchTopOffset, width: nw, height: nh });
    notchWin.webContents.setZoomFactor(scale);
  }
  if (settingsWin && !settingsWin.isDestroyed()) {
    const sw = Math.round(960 * scale);
    const sh = Math.round(620 * scale);
    settingsWin.setSize(sw, sh);
    settingsWin.center();
    settingsWin.webContents.setZoomFactor(scale);
  }
}

function openSettingsWindow() {
  if (settingsWin && !settingsWin.isDestroyed()) {
    settingsWin.show();
    settingsWin.focus();
    return;
  }
  const scale = getConfiguredScalePct() / 100;
  const sw = Math.round(960 * scale);
  const sh = Math.round(620 * scale);
  settingsWin = new BrowserWindow({
    width: sw,
    height: sh,
    frame: false,
    transparent: true,
    center: true,
    resizable: true,
    minWidth: 680,
    minHeight: 440,
    hasShadow: true,
    show: false,
    webPreferences: {
      preload: path.join(__dirname, 'preload.js'),
      contextIsolation: true,
      nodeIntegration: false,
      sandbox: true,
    },
  });
  settingsWin.loadFile(path.join(__dirname, 'settings.html'));
  settingsWin.once('ready-to-show', () => {
    settingsWin.webContents.setZoomFactor(scale);
    settingsWin.show();
  });
}

function createTrayIcon() {
  const svgIcon = `
    <svg xmlns="http://www.w3.org/2000/svg" width="32" height="32" viewBox="0 0 32 32">
      <rect x="2" y="6" width="28" height="20" rx="8" fill="#050A14" stroke="#38BDF8" stroke-width="2"/>
      <text x="16" y="19" text-anchor="middle" fill="#F8FAFC" font-family="Segoe UI" font-size="9" font-weight="bold">FAL</text>
    </svg>`;
  const img = nativeImage.createFromDataURL(
    'data:image/svg+xml;base64,' + Buffer.from(svgIcon).toString('base64')
  );
  tray = new Tray(img);
  tray.setToolTip('FAL — Fun Assistant Land (GPU Notch)');
  const menu = Menu.buildFromTemplate([
    {
      label: 'Toggle Notch FAL',
      click: () => {
        if (!notchWin) return;
        notchWin.isVisible() ? notchWin.hide() : notchWin.showInactive();
      },
    },
    { label: 'Buka Pengaturan FAL', click: () => openSettingsWindow() },
    { type: 'separator' },
    { label: 'Restart FAL', click: () => restartApp() },
    { label: 'Keluar dari FAL', click: () => quitApp() },
  ]);
  tray.setContextMenu(menu);
  tray.on('double-click', () => openSettingsWindow());
}

function restartApp() {
  if (backendProc && !backendProc.killed) {
    try { backendProc.kill(); } catch {}
  }
  app.relaunch();
  app.exit(0);
}

function quitApp() {
  if (backendProc && !backendProc.killed) {
    try { backendProc.kill(); } catch {}
  }
  app.exit(0);
}

const gotLock = app.requestSingleInstanceLock();
if (!gotLock) {
  app.quit();
} else {
  app.whenReady().then(async () => {
    await ensureBackend();
    notchTopOffset = resolveNotchTopOffset();
    createNotchWindow();
    startCursorPoll();
    createTrayIcon();
    watchMydockFinder();
    screen.on('display-metrics-changed', refreshNotchPlacement);
    screen.on('display-added', refreshNotchPlacement);
    screen.on('display-removed', refreshNotchPlacement);
    setTimeout(() => applyScaleToWindows(getConfiguredScalePct()), 350);
  });
}

ipcMain.on('notch-hitbox', (event, box) => {
  if (!box) return;
  const x = Number(box.x);
  const y = Number(box.y);
  const w = Number(box.w);
  const h = Number(box.h);
  if ([x, y, w, h].some((v) => !Number.isFinite(v))) return;
  notchHitbox = { x, y, w, h };
});

ipcMain.on('set-ignore-mouse', (event, ignore) => {
  if (notchWin && !notchWin.isDestroyed()) {
    if (ignore) {
      notchWin.setIgnoreMouseEvents(true, { forward: true });
    } else {
      notchWin.setIgnoreMouseEvents(false);
    }
  }
});

ipcMain.on('open-settings', () => openSettingsWindow());
ipcMain.on('restart-fal', () => restartApp());
ipcMain.on('quit-fal', () => quitApp());
ipcMain.on('apply-scale', (_event, pct) => applyScaleToWindows(pct));

ipcMain.on('win-control', (event, cmd) => {
  const win = BrowserWindow.fromWebContents(event.sender);
  if (!win || win.isDestroyed()) return;
  if (cmd === 'close') win.hide();
  else if (cmd === 'minimize') win.minimize();
  else if (cmd === 'maximize') win.isMaximized() ? win.unmaximize() : win.maximize();
});

ipcMain.on('start-drag', (event, filePath) => {
  if (filePath && fs.existsSync(filePath)) {
    const iconSvg = `<svg xmlns="http://www.w3.org/2000/svg" width="32" height="32"><rect width="32" height="32" rx="6" fill="#0E1729"/><text x="16" y="20" text-anchor="middle" fill="#38BDF8" font-size="10" font-family="Segoe UI">FILE</text></svg>`;
    const icon = nativeImage.createFromDataURL('data:image/svg+xml;base64,' + Buffer.from(iconSvg).toString('base64'));
    event.sender.startDrag({ file: filePath, icon });
  }
});

app.on('window-all-closed', () => {
  // Stay alive in tray
});
