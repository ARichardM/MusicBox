const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');

const frontendDir = path.resolve(__dirname, '../../apps/web/frontend');
const Connect = require(path.join(frontendDir, 'connect.js'));

test('MusicBox Connect differentiates all platforms with distinct icons and labels', () => {
  assert.equal(Connect.normalizePlatform('Android'), 'android');
  assert.equal(Connect.normalizePlatform('Windows'), 'windows');
  assert.equal(Connect.normalizePlatform('Web'), 'web');
  assert.equal(Connect.normalizePlatform('Linux'), 'desktop');

  const icons = new Set([
    Connect.platformIcon('android'),
    Connect.platformIcon('windows'),
    Connect.platformIcon('web'),
  ]);
  assert.equal(icons.size, 3);
  for (const rel of ['icons/devices.svg', 'icons/device_phone.svg', 'icons/device_desktop.svg', 'icons/device_web.svg']) {
    assert.ok(fs.existsSync(path.join(frontendDir, rel)), `Missing icon: ${rel}`);
  }
});

test('MusicBox Connect detects readable web browser device names', () => {
  assert.equal(
    Connect.detectWebDeviceName('Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/126.0.0.0 Safari/537.36'),
    'Chrome · Windows'
  );
  assert.equal(
    Connect.detectWebDeviceName('Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) AppleWebKit/605.1.15 Version/17.0 Mobile/15E148 Safari/604.1'),
    'Safari · iOS'
  );
  assert.equal(
    Connect.detectWebDeviceName('Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/126.0.0.0 Safari/537.36 Edg/126.0.0.0'),
    'Edge · Windows'
  );
});

test('MusicBox Connect parses online devices, interpolates position and validates commands', () => {
  const now = 1796432100000;
  const fields = {
    activeDeviceId: 'win-1',
    activeUpdatedAt: now - 3000,
    'dev_win-1': JSON.stringify({
      id: 'win-1',
      name: 'PC-Estudio',
      platform: 'Windows',
      online: true,
      active: true,
      playing: true,
      positionMs: 30000,
      durationMs: 210000,
      updatedAt: now - 3000,
      heartbeatAt: now - 3000,
      track: { videoId: 'dQw4w9WgXcQ', title: 'Track One', artist: 'Artist', durationMs: 210000 },
    }),
    'dev_android-1': JSON.stringify({
      id: 'android-1',
      name: 'Pixel 8',
      platform: 'Android',
      online: true,
      playing: false,
      heartbeatAt: now - 5000,
    }),
    'dev_stale-1': JSON.stringify({
      id: 'stale-1',
      name: 'Old PC',
      platform: 'Windows',
      online: true,
      heartbeatAt: now - 200000,
    }),
    'cmd_web-1': JSON.stringify({
      cmdId: 'cmd-77',
      fromId: 'win-1',
      fromName: 'PC-Estudio',
      fromPlatform: 'windows',
      action: 'transfer_here',
      positionMs: 42000,
      sentAt: now - 1000,
    }),
  };

  const parsed = Connect.parseConnectDocument(fields, 'web-1', now);
  assert.equal(parsed.devices.length, 2);
  assert.equal(parsed.devices[0].id, 'win-1');
  assert.equal(parsed.devices[1].id, 'android-1');
  assert.equal(Connect.estimatedPositionMs(parsed.devices[0], now), 33000);
  assert.equal(Connect.shouldExecuteCommand(parsed.command, 'web-1', '', now), true);
  assert.equal(Connect.shouldExecuteCommand(parsed.command, 'web-1', 'cmd-77', now), false);
  assert.equal(Connect.shouldExecuteCommand(parsed.command, 'win-1', '', now), false);
});

test('MusicBox Connect keeps a device listed while it is only resting', () => {
  const now = 1796432100000;
  const withHeartbeat = (heartbeatAt) => ({
    'dev_web-1': JSON.stringify({ id: 'web-1', name: 'Chrome', platform: 'Web', online: true, heartbeatAt }),
  });
  assert.equal(Connect.parseConnectDocument(withHeartbeat(now - 90000), 'android-1', now).devices.length, 1,
    'Un equipo en reposo sigue conectado');
  assert.equal(Connect.parseConnectDocument(withHeartbeat(now - 150000), 'android-1', now).devices.length, 0,
    'Sin latido durante dos minutos y medio, ya no está');
});

test('Web frontend HTML, SW and i18n wire MusicBox Connect cleanly', () => {
  const html = fs.readFileSync(path.join(frontendDir, 'index.html'), 'utf8');
  const sw = fs.readFileSync(path.join(frontendDir, 'sw.js'), 'utf8');
  assert.ok(html.includes('id="connect-toggle-btn"'));
  assert.ok(html.includes('id="connect-popover"'));
  assert.ok(html.includes('id="connect-active-badge"'));
  assert.ok(html.includes('connect.js'));
  assert.ok(sw.includes('./connect.js'));
  assert.ok(sw.includes('./icons/devices.svg'));
});
