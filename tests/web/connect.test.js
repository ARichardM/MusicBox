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
      heartbeatAt: now - 360000,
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
  assert.equal(Connect.parseConnectDocument(withHeartbeat(now - 180000), 'android-1', now).devices.length, 1,
    'Un equipo en reposo sigue conectado hasta 5 minutos');
  assert.equal(Connect.parseConnectDocument(withHeartbeat(now - 360000), 'android-1', now).devices.length, 0,
    'Sin latido durante más de cinco minutos, ya no está');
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

test('MusicBox Connect v2 exposes remote queue, offset, autoplay, source and optimistic queue commands', () => {
  const now = 1796432100000;
  const sent = [];
  const prevSend = Connect.sendCommand;
  const prevDevices = Connect._devices;
  const prevControlled = Connect._controlledDeviceId;
  const prevOpt = Connect._optimistic;
  const prevSelfId = Connect._deviceId;
  try {
    Connect._deviceId = 'web-self';
    Connect._controlledDeviceId = 'win-1';
    Connect._optimistic = {};
    Connect._devices = [{
      id: 'win-1',
      name: 'PC-Estudio',
      platform: 'windows',
      online: true,
      active: true,
      playing: true,
      positionMs: 12000,
      durationMs: 200000,
      shuffle: true,
      repeat: 2,
      autoplay: true,
      sourceType: 'playlist',
      sourceName: 'driving',
      queueOffset: 10,
      queueTotal: 186,
      queueIndex: 1,
      queue: [
        { videoId: 'aaaaaaaaaaa', title: 'Song A', artist: 'Art A', durationMs: 180000 },
        { videoId: 'bbbbbbbbbbb', title: 'Song B', artist: 'Art B', durationMs: 200000 },
        { videoId: 'ccccccccccc', title: 'Song C', artist: 'Art C', durationMs: 210000 },
      ],
      track: { videoId: 'bbbbbbbbbbb', title: 'Song B', artist: 'Art B', durationMs: 200000 },
      updatedAt: now,
      heartbeatAt: now,
    }];
    Connect.sendCommand = (targetId, action, extra) => { sent.push({ targetId, action, extra }); };

    assert.equal(Connect.isControllingRemote(), true);
    assert.equal(Connect.getDisplayTrack().id, 'bbbbbbbbbbb');
    assert.equal(Connect.getDisplayQueue().length, 3);
    assert.equal(Connect.getDisplayQueueIndex(), 1);
    assert.equal(Connect.getDisplayQueueOffset(), 10);
    assert.equal(Connect.getDisplayShuffle(), true);
    assert.equal(Connect.getDisplayRepeatMode(), 'one');
    assert.equal(Connect.getDisplayAutoplay(), true);
    assert.deepEqual(Connect.getDisplaySource(), { kind: 'playlist', name: 'driving' });

    // Jump to index 2 -> absolute value 12
    assert.equal(Connect.handleRemotePlayQueueIndex(2), true);
    assert.equal(sent.at(-1).action, 'play_queue_index');
    assert.equal(sent.at(-1).extra.value, 12);
    assert.equal(sent.at(-1).extra.track.videoId, 'ccccccccccc');

    // Enqueue next
    assert.equal(Connect.handleRemoteEnqueue({ id: 'ddddddddddd', title: 'Song D', artist: 'Art D', duration: 190 }, true), true);
    assert.equal(sent.at(-1).action, 'enqueue_next');
    assert.equal(Connect.getDisplayQueue().length, 4);

    // Move queue item
    assert.equal(Connect.handleRemoteMoveQueue(3, 1), true);
    assert.equal(sent.at(-1).action, 'move_queue');
    assert.equal(sent.at(-1).extra.fromIndex, 13);
    assert.equal(sent.at(-1).extra.toIndex, 11);

    // Remove queue item
    assert.equal(Connect.handleRemoteRemoveQueue(0), true);
    assert.equal(sent.at(-1).action, 'remove_queue');
    assert.equal(sent.at(-1).extra.value, 10);

    // Autoplay toggle
    assert.equal(Connect.handleRemoteAutoplay(false), true);
    assert.equal(sent.at(-1).action, 'autoplay');
    assert.equal(sent.at(-1).extra.value, 0);
    assert.equal(Connect.getDisplayAutoplay(), false);

    // Clear queue
    assert.equal(Connect.handleRemoteClearQueue(), true);
    assert.equal(sent.at(-1).action, 'clear_queue');
    assert.equal(Connect.getDisplayQueue().length, 1);
  } finally {
    Connect.sendCommand = prevSend;
    Connect._devices = prevDevices;
    Connect._controlledDeviceId = prevControlled;
    Connect._optimistic = prevOpt;
    Connect._deviceId = prevSelfId;
  }
});

test('MusicBox Connect clears optimistic overlay as soon as remote ack advances updatedAt and prunes expired devices', () => {
  const prevDevices = Connect._devices;
  const prevControlled = Connect._controlledDeviceId;
  const prevOpt = Connect._optimistic;
  const prevOptUntil = Connect._optimisticUntil;
  const prevOptBase = Connect._optimisticBaseUpdatedAt;
  const prevDocRef = Connect._docRef;
  const prevRender = Connect.renderUI;
  const prevTicker = Connect._syncTicker;
  try {
    Connect.renderUI = () => {};
    Connect._syncTicker = () => {};
    const now = Connect._nowMs();
    Connect._docRef = {};
    Connect._controlledDeviceId = 'win-1';
    Connect._devices = [{
      id: 'win-1',
      name: 'PC',
      platform: 'windows',
      online: true,
      playing: true,
      positionMs: 10000,
      durationMs: 200000,
      updatedAt: now - 1000,
      heartbeatAt: now - 1000,
    }];
    Connect._setOptimistic({ playing: false, positionMs: 10000 });
    assert.equal(Connect._optimistic.playing, false);

    // Remote device confirms pause with a newer updatedAt -> optimistic clears immediately instead of sticking for 2.4s
    Connect._handleSnapshot({
      'dev_win-1': JSON.stringify({
        id: 'win-1',
        name: 'PC',
        platform: 'windows',
        online: true,
        playing: false,
        positionMs: 10450,
        durationMs: 200000,
        updatedAt: now,
        heartbeatAt: now,
      }),
    });
    assert.deepEqual(Connect._optimistic, {});
    assert.equal(Connect._optimisticUntil, 0);

    // Expired remote device is pruned and detached without false-positive remote control
    Connect._devices[0].heartbeatAt = now - 400000;
    assert.equal(Connect._pruneExpiredDevices(), true);
    assert.equal(Connect._devices.length, 0);
    assert.equal(Connect._controlledDeviceId, '');
  } finally {
    Connect._devices = prevDevices;
    Connect._controlledDeviceId = prevControlled;
    Connect._optimistic = prevOpt;
    Connect._optimisticUntil = prevOptUntil;
    Connect._optimisticBaseUpdatedAt = prevOptBase;
    Connect._docRef = prevDocRef;
    Connect.renderUI = prevRender;
    Connect._syncTicker = prevTicker;
  }
});
