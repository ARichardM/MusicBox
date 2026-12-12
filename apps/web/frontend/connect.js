/* MusicBox Connect for Web: cross-device presence, remote playback control & handoff. */
(function (root) {
  'use strict';

  const HEARTBEAT_INTERVAL_MS = 20000;
  // Ventana generosa: un navegador en segundo plano o un móvil en reposo pueden retrasar el latido.
  const DEVICE_ONLINE_WINDOW_MS = 120000;
  const COMMAND_MAX_AGE_MS = 35000;
  const OPTIMISTIC_TTL_MS = 2400;
  const MAX_SHARED_QUEUE = 25;

  const PLATFORM_ANDROID = 'android';
  const PLATFORM_WINDOWS = 'windows';
  const PLATFORM_WEB = 'web';
  const PLATFORM_DESKTOP = 'desktop';

  function safeKey(deviceId) {
    const cleaned = String(deviceId || 'unknown').replace(/[^A-Za-z0-9_-]/g, '_');
    return cleaned.slice(0, 48) || 'unknown';
  }

  function normalizePlatform(raw) {
    const lower = String(raw || '').trim().toLowerCase();
    if (lower.includes('android') || lower.includes('phone') || lower.includes('mobile')) return PLATFORM_ANDROID;
    if (lower.includes('web') || lower.includes('browser')) return PLATFORM_WEB;
    if (lower.includes('win')) return PLATFORM_WINDOWS;
    return PLATFORM_DESKTOP;
  }

  function platformIcon(plat) {
    const norm = normalizePlatform(plat);
    if (norm === PLATFORM_ANDROID) return 'icons/device_phone.svg';
    if (norm === PLATFORM_WEB) return 'icons/device_web.svg';
    return 'icons/device_desktop.svg';
  }

  function platformLabel(plat) {
    const norm = normalizePlatform(plat);
    if (norm === PLATFORM_ANDROID) return 'Android';
    if (norm === PLATFORM_WINDOWS) return 'Windows';
    if (norm === PLATFORM_WEB) return 'Web';
    return trText('Computador');
  }

  function trText(text) {
    if (typeof window !== 'undefined' && typeof window.translateText === 'function') {
      return window.translateText(text);
    }
    return text;
  }

  function detectWebDeviceName(ua) {
    const agent = String(ua || (typeof navigator !== 'undefined' ? navigator.userAgent : '') || '');
    let browser = 'Web';
    if (/Edg\//i.test(agent)) browser = 'Edge';
    else if (/OPR\/|Opera/i.test(agent)) browser = 'Opera';
    else if (/Firefox\//i.test(agent)) browser = 'Firefox';
    else if (/Chrome\//i.test(agent) && !/Edg\//i.test(agent)) browser = 'Chrome';
    else if (/Safari\//i.test(agent) && !/Chrome\//i.test(agent)) browser = 'Safari';

    let os = '';
    if (/Android/i.test(agent)) os = 'Android';
    else if (/iPhone|iPad|iPod/i.test(agent)) os = 'iOS';
    else if (/Windows/i.test(agent)) os = 'Windows';
    else if (/Macintosh|Mac OS X/i.test(agent)) os = 'Mac';
    else if (/Linux/i.test(agent)) os = 'Linux';
    return os ? `${browser} · ${os}` : `MusicBox ${browser}`;
  }

  function isDeviceOnline(dev, nowMs) {
    if (!dev || typeof dev !== 'object' || !dev.id) return false;
    if (dev.online === false) return false;
    const hb = Number(dev.heartbeatAt || dev.updatedAt || 0);
    return hb > 0 && (nowMs - hb) <= DEVICE_ONLINE_WINDOW_MS;
  }

  function estimatedPositionMs(dev, nowMs) {
    const pos = Math.max(0, Number(dev?.positionMs || 0));
    const dur = Math.max(0, Number(dev?.durationMs || 0));
    if (!dev?.playing || dev?.loading) return pos;
    const updated = Number(dev.updatedAt || 0);
    if (updated <= 0) return pos;
    const est = pos + Math.max(0, nowMs - updated);
    return dur > 0 ? Math.min(dur, est) : est;
  }

  function shouldExecuteCommand(cmd, myDeviceId, lastHandledId, nowMs) {
    if (!cmd || typeof cmd !== 'object') return false;
    const cmdId = String(cmd.cmdId || '').trim();
    const action = String(cmd.action || '').trim();
    if (!cmdId || !action || cmdId === lastHandledId) return false;
    if (String(cmd.fromId || '') === String(myDeviceId || '')) return false;
    const sentAt = Number(cmd.sentAt || 0);
    return sentAt > 0 && (nowMs - sentAt) <= COMMAND_MAX_AGE_MS;
  }

  function parseConnectDocument(fields, myDeviceId, nowMs) {
    const devices = [];
    let activeDeviceId = '';
    let activeUpdatedAt = 0;
    let command = null;
    const myCmdField = 'cmd_' + safeKey(myDeviceId);

    if (fields && typeof fields === 'object') {
      activeDeviceId = String(fields.activeDeviceId || '');
      activeUpdatedAt = Number(fields.activeUpdatedAt || 0);
      for (const [key, raw] of Object.entries(fields)) {
        if (typeof raw !== 'string') continue;
        if (key.startsWith('dev_')) {
          try {
            const dev = JSON.parse(raw);
            if (isDeviceOnline(dev, nowMs)) {
              dev.platform = normalizePlatform(dev.platform);
              devices.push(dev);
            }
          } catch {}
        } else if (key === myCmdField) {
          try {
            const parsed = JSON.parse(raw);
            if (parsed && typeof parsed === 'object') command = parsed;
          } catch {}
        }
      }
    }

    devices.sort((a, b) => {
      if ((a.id === activeDeviceId) !== (b.id === activeDeviceId)) return a.id === activeDeviceId ? -1 : 1;
      if (!!a.playing !== !!b.playing) return a.playing ? -1 : 1;
      if ((a.id === myDeviceId) !== (b.id === myDeviceId)) return a.id === myDeviceId ? -1 : 1;
      return Number(b.heartbeatAt || 0) - Number(a.heartbeatAt || 0);
    });

    return { devices, activeDeviceId, activeUpdatedAt, command };
  }

  function trackToPayload(track, fallbackDurationSec) {
    if (!track) return null;
    const rawId = String(track.id || track.videoId || '').trim();
    const isYt = /^[A-Za-z0-9_-]{11}$/.test(rawId);
    const videoId = isYt ? rawId : '';
    const title = String(track.title || '').trim();
    if (!title && !videoId) return null;
    const durSec = Number(track.duration || fallbackDurationSec || 0);
    const durationMs = Number.isFinite(durSec) && durSec > 0
      ? (durSec > 36000 ? Math.round(durSec) : Math.round(durSec * 1000))
      : 0;
    const thumb = String(track.thumbnail || '').trim() || (videoId ? `https://i.ytimg.com/vi/${videoId}/hqdefault.jpg` : '');
    return {
      videoId,
      title,
      artist: String(track.artist || track.channel || '').trim(),
      album: String(track.album || (videoId ? 'YouTube' : '')).trim(),
      durationMs,
      thumbnail: thumb,
      localOnly: !videoId,
    };
  }

  function payloadToTrack(payload) {
    if (!payload || typeof payload !== 'object') return null;
    const videoId = String(payload.videoId || '').trim();
    const title = String(payload.title || '').trim();
    if (!title && !videoId) return null;
    const durationMs = Math.max(0, Number(payload.durationMs || 0));
    return {
      id: videoId || ('remote-' + title),
      title,
      artist: String(payload.artist || '').trim(),
      channel: String(payload.artist || '').trim(),
      album: String(payload.album || (videoId ? 'YouTube' : '')).trim(),
      duration: durationMs / 1000,
      thumbnail: String(payload.thumbnail || '').trim() || (videoId ? `https://i.ytimg.com/vi/${videoId}/hqdefault.jpg` : 'logo_complete.png'),
      localOnly: !!payload.localOnly || !videoId,
    };
  }

  // ── Live Browser Controller ─────────────────────────────────────────────

  const controller = {
    safeKey,
    normalizePlatform,
    platformIcon,
    platformLabel,
    detectWebDeviceName,
    isDeviceOnline,
    estimatedPositionMs,
    shouldExecuteCommand,
    parseConnectDocument,
    trackToPayload,
    payloadToTrack,

    _uid: '',
    _docRef: null,
    _unsub: null,
    _hbTimer: null,
    _pubTimer: null,
    _tickTimer: null,
    _lastHandledCmdId: '',
    _lastPublishedSig: '',
    _lastPublishMs: 0,
    _devices: [],
    _activeDeviceId: '',
    _activeUpdatedAt: 0,
    _controlledDeviceId: '',
    _localPinnedAt: 0,
    _optimistic: {},
    _optimisticUntil: 0,
    _popoverOpen: false,
    _lastRenderedListSig: '',
    _lastRemoteTrackKey: '',
    _uiBound: false,
    _deviceName: detectWebDeviceName(),

    getDeviceId() {
      return typeof webDeviceId !== 'undefined' ? webDeviceId : '';
    },

    getDeviceName() {
      return this._deviceName;
    },

    isSignedIn() {
      return typeof state !== 'undefined' && !!state.user?.authenticated && !!state.user?.uid;
    },

    start(uid) {
      if (typeof fbDb === 'undefined' || !fbDb || !uid) return;
      this.bindUI();
      if (this._uid === uid && this._unsub) return;
      this.stop(false);
      this._uid = uid;
      this._docRef = fbDb.collection('users').doc(uid).collection('state').doc('connect');
      this._unsub = this._docRef.onSnapshot(snap => {
        if (this._uid !== uid) return;
        this._handleSnapshot(snap.exists ? snap.data() : {});
      }, () => {});
      this.publishLocalState(true, false);
      // Late siempre, aunque la pestaña esté oculta o la música en pausa: si deja de latir, el equipo
      // desaparece de los demás y parece que no está conectado.
      this._hbTimer = setInterval(() => this.publishLocalState(true, false), HEARTBEAT_INTERVAL_MS);
      this._onVisible = () => { if (!document.hidden) this.publishLocalState(true, false); };
      this._onHide = (event) => { if (!event || !event.persisted) this._publishOffline(); };
      document.addEventListener('visibilitychange', this._onVisible);
      window.addEventListener('pagehide', this._onHide);
    },

    stop(markOffline = true) {
      clearInterval(this._hbTimer); this._hbTimer = null;
      if (this._onVisible) document.removeEventListener('visibilitychange', this._onVisible);
      if (this._onHide) window.removeEventListener('pagehide', this._onHide);
      this._onVisible = null;
      this._onHide = null;
      clearTimeout(this._pubTimer); this._pubTimer = null;
      clearInterval(this._tickTimer); this._tickTimer = null;
      if (markOffline && this._docRef) this._publishOffline();
      try { this._unsub?.(); } catch {}
      this._unsub = null;
      this._docRef = null;
      this._uid = '';
      this._devices = [];
      this._controlledDeviceId = '';
      this._activeDeviceId = '';
      this._optimistic = {};
      this._optimisticUntil = 0;
      this._lastRemoteTrackKey = '';
      this.renderUI();
    },

    claimLocalPlayback() {
      const wasRemote = this.isControllingRemote();
      this._controlledDeviceId = '';
      this._localPinnedAt = Date.now();
      this._optimistic = {};
      this._optimisticUntil = 0;
      this._lastRemoteTrackKey = '';
      this._syncTicker();
      if (wasRemote) this.renderUI();
    },

    schedulePublish(delayMs = 160) {
      if (!this._docRef) return;
      clearTimeout(this._pubTimer);
      this._pubTimer = setTimeout(() => this.publishLocalState(false, false), delayMs);
    },

    findDevice(id) {
      if (!id) return null;
      return this._devices.find(d => d.id === id) || null;
    },

    getControlledDevice() {
      const myId = this.getDeviceId();
      if (!this._controlledDeviceId || this._controlledDeviceId === myId) return null;
      return this.findDevice(this._controlledDeviceId);
    },

    isControllingRemote() {
      return !!this.getControlledDevice();
    },

    otherOnlineCount() {
      const myId = this.getDeviceId();
      const now = Date.now();
      return this._devices.filter(d => d.id !== myId && isDeviceOnline(d, now)).length;
    },

    _opt(key, fallback) {
      if (Date.now() < this._optimisticUntil && key in this._optimistic) return this._optimistic[key];
      return fallback;
    },

    _setOptimistic(values) {
      Object.assign(this._optimistic, values);
      this._optimisticUntil = Date.now() + OPTIMISTIC_TTL_MS;
    },

    _handleSnapshot(fields) {
      const now = Date.now();
      const myId = this.getDeviceId();
      const parsed = parseConnectDocument(fields, myId, now);
      this._devices = parsed.devices;
      this._activeDeviceId = parsed.activeDeviceId;
      this._activeUpdatedAt = parsed.activeUpdatedAt;

      if (shouldExecuteCommand(parsed.command, myId, this._lastHandledCmdId, now)) {
        this._lastHandledCmdId = String(parsed.command.cmdId);
        this._executeCommand(parsed.command);
      }

      if (this._controlledDeviceId && this._controlledDeviceId !== myId && !this.findDevice(this._controlledDeviceId)) {
        this._controlledDeviceId = '';
        this._optimistic = {};
        this._lastRemoteTrackKey = '';
      }

      const localPlaying = typeof state !== 'undefined' && !!state.isPlaying;
      if (!localPlaying && !this._controlledDeviceId) {
        const best = this._findBestRemote(now);
        if (best && Number(best.updatedAt || 0) > this._localPinnedAt) {
          this._controlledDeviceId = best.id;
        }
      }

      if (now > this._optimisticUntil) this._optimistic = {};
      this._syncTicker();
      this.renderUI();
    },

    _findBestRemote(now) {
      const myId = this.getDeviceId();
      if (this._activeDeviceId && this._activeDeviceId !== myId) {
        const d = this.findDevice(this._activeDeviceId);
        if (d && isDeviceOnline(d, now) && (d.playing || d.track)) return d;
      }
      return this._devices.find(d => d.id !== myId && isDeviceOnline(d, now) && d.playing && d.track) || null;
    },

    publishLocalState(force = false, claimActive = false) {
      if (!this._docRef || typeof state === 'undefined') return;
      const myId = this.getDeviceId();
      if (!myId) return;
      const now = Date.now();
      const playing = !!state.isPlaying;
      const curSec = typeof audio !== 'undefined' && Number.isFinite(audio.currentTime) ? audio.currentTime : 0;
      const durSec = typeof audio !== 'undefined' && Number.isFinite(audio.duration) ? audio.duration : (state.currentTrack?.duration || 0);
      const trackPayload = trackToPayload(state.currentTrack, durSec);
      const start = Math.max(0, (state.queueIndex || 0) - 3);
      const qSlice = [];
      let mappedIdx = 0;
      (state.queue || []).slice(start, start + MAX_SHARED_QUEUE).forEach((item, offset) => {
        const p = trackToPayload(item, 0);
        if (p) {
          if (start + offset === state.queueIndex) mappedIdx = qSlice.length;
          qSlice.push(p);
        }
      });
      const repeatNum = state.repeatMode === 'one' ? 2 : (state.repeatMode === 'all' ? 1 : 0);
      const payload = {
        id: myId,
        name: this._deviceName,
        platform: PLATFORM_WEB,
        online: true,
        active: !!(claimActive || playing || myId === this._activeDeviceId),
        playing,
        loading: !!document.getElementById('play-pause-btn')?.getAttribute('aria-busy') && document.getElementById('play-pause-btn')?.getAttribute('aria-busy') === 'true',
        positionMs: Math.max(0, Math.round(curSec * 1000)),
        durationMs: Math.max(0, Math.round(durSec * 1000)),
        volume: Math.round(Math.max(0, Math.min(1, Number(state.volume ?? 0.8))) * 100) / 100,
        muted: !!state.isMuted,
        shuffle: !!state.isShuffle,
        repeat: repeatNum,
        sourceType: state.playbackSource?.kind || 'songs',
        sourceName: state.playbackSource?.name || '',
        track: trackPayload,
        queue: qSlice,
        queueIndex: mappedIdx,
      };
      const sig = JSON.stringify(payload);
      if (!force && sig === this._lastPublishedSig && (now - this._lastPublishMs) < HEARTBEAT_INTERVAL_MS - 1000) return;
      this._lastPublishedSig = sig;
      this._lastPublishMs = now;
      payload.updatedAt = now;
      payload.heartbeatAt = now;

      const patch = { ['dev_' + safeKey(myId)]: JSON.stringify(payload) };
      if (claimActive || playing) {
        patch.activeDeviceId = myId;
        patch.activeUpdatedAt = now;
      }
      this._docRef.set(patch, { merge: true }).catch(() => {});
    },

    _publishOffline() {
      const myId = this.getDeviceId();
      if (!this._docRef || !myId) return;
      const now = Date.now();
      const payload = {
        id: myId,
        name: this._deviceName,
        platform: PLATFORM_WEB,
        online: false,
        active: false,
        playing: false,
        updatedAt: now,
        heartbeatAt: 0,
      };
      this._docRef.set({ ['dev_' + safeKey(myId)]: JSON.stringify(payload) }, { merge: true }).catch(() => {});
    },

    sendCommand(targetId, action, opts = {}) {
      if (!this._docRef || !targetId || targetId === this.getDeviceId()) return false;
      const now = Date.now();
      const cmd = {
        cmdId: (typeof crypto !== 'undefined' && crypto.randomUUID) ? crypto.randomUUID() : (now + '-' + Math.random().toString(36).slice(2)),
        fromId: this.getDeviceId(),
        fromName: this._deviceName,
        fromPlatform: PLATFORM_WEB,
        action,
        value: opts.value ?? 0,
        positionMs: Math.max(0, Math.round(opts.positionMs || 0)),
        playing: opts.playing ?? true,
        queueIndex: Math.max(0, opts.queueIndex || 0),
        sourceType: opts.sourceType || '',
        sourceName: opts.sourceName || '',
        sentAt: now,
      };
      if (opts.track) cmd.track = opts.track;
      if (opts.queue?.length) cmd.queue = opts.queue.slice(0, MAX_SHARED_QUEUE);
      const patch = { ['cmd_' + safeKey(targetId)]: JSON.stringify(cmd) };
      if (action === 'transfer_here' || action === 'play_track') {
        patch.activeDeviceId = targetId;
        patch.activeUpdatedAt = now;
      }
      this._docRef.set(patch, { merge: true }).catch(() => {});
      return true;
    },

    async _executeCommand(cmd) {
      const action = cmd.action;
      if (action === 'play') {
        this.claimLocalPlayback();
        if (typeof audio !== 'undefined' && audio.getAttribute('src')) audio.play().catch(() => {});
        else if (typeof state !== 'undefined' && state.currentTrack && typeof playTrack === 'function') playTrack(state.currentTrack, true);
      } else if (action === 'pause' || action === 'stop_transfer') {
        if (typeof audio !== 'undefined') audio.pause();
      } else if (action === 'toggle') {
        if (typeof togglePlayPause === 'function') togglePlayPause(true);
      } else if (action === 'next') {
        if (typeof playNext === 'function') playNext(true);
      } else if (action === 'prev') {
        if (typeof playPrevious === 'function') playPrevious(true);
      } else if (action === 'seek') {
        const sec = Math.max(0, Number(cmd.value || cmd.positionMs || 0) / 1000);
        if (typeof seekTo === 'function') seekTo(sec, true);
      } else if (action === 'volume') {
        const vol = Math.max(0, Math.min(1, Number(cmd.value ?? 0.8)));
        if (typeof state !== 'undefined' && typeof audio !== 'undefined') {
          state.volume = vol;
          state.isMuted = vol <= 0.001;
          audio.volume = state.isMuted ? 0 : vol;
          if (typeof updateVolumeUI === 'function') updateVolumeUI(vol, state.isMuted);
        }
      } else if (action === 'mute') {
        const muted = !!cmd.value;
        if (typeof state !== 'undefined' && typeof audio !== 'undefined') {
          state.isMuted = muted;
          audio.volume = muted ? 0 : state.volume;
          if (typeof updateVolumeUI === 'function') updateVolumeUI(state.volume, muted);
        }
      } else if (action === 'shuffle') {
        if (typeof state !== 'undefined') {
          state.isShuffle = !state.isShuffle;
          document.getElementById('shuffle-btn')?.classList.toggle('active', state.isShuffle);
        }
      } else if (action === 'repeat') {
        if (typeof state !== 'undefined') {
          const modeNum = Number(cmd.value ?? 0) % 3;
          state.repeatMode = modeNum === 2 ? 'one' : (modeNum === 1 ? 'all' : 'off');
          const btn = document.getElementById('repeat-btn');
          const icon = document.getElementById('repeat-icon');
          if (btn) btn.classList.toggle('active', state.repeatMode !== 'off');
          if (btn) btn.classList.toggle('repeat-one', state.repeatMode === 'one');
          if (icon) icon.src = state.repeatMode === 'one' ? 'icons/repeat_one.svg' : 'icons/repeat.svg';
        }
      } else if ((action === 'play_track' || action === 'transfer_here') && cmd.track) {
        await this._startLocalTransferred(cmd);
      }
      this.schedulePublish(140);
    },

    async _startLocalTransferred(data) {
      const primary = payloadToTrack(data.track);
      if (!primary || primary.localOnly || typeof playTrack !== 'function') return;
      this.claimLocalPlayback();
      const queue = (data.queue || [data.track]).map(payloadToTrack).filter(t => t && !t.localOnly);
      if (!queue.length) queue.push(primary);
      let idx = queue.findIndex(t => t.id === primary.id);
      if (idx < 0) { queue.unshift(primary); idx = 0; }
      state.queue = queue;
      state.queueIndex = idx;
      await playTrack(queue[idx], true, true);
      const sec = Math.max(0, Number(data.positionMs || 0) / 1000);
      if (sec > 1) {
        const applySeek = () => { try { audio.currentTime = sec; } catch {} };
        if (audio.readyState >= 1) applySeek();
        else audio.addEventListener('loadedmetadata', applySeek, { once: true });
      }
      if (data.playing === false) audio.pause();
      this.publishLocalState(true, true);
    },

    // ── Remote Control Proxies (called from app.js) ───────────────────────

    handleRemoteTogglePlay() {
      const remote = this.getControlledDevice();
      if (!remote) return false;
      const next = !this._opt('playing', !!remote.playing);
      this._setOptimistic({ playing: next, positionMs: estimatedPositionMs(remote, Date.now()) });
      this.sendCommand(remote.id, next ? 'play' : 'pause', { playing: next });
      this._syncTicker();
      this.renderUI();
      return true;
    },

    handleRemoteNext() {
      const remote = this.getControlledDevice();
      if (!remote) return false;
      this.sendCommand(remote.id, 'next');
      return true;
    },

    handleRemotePrev() {
      const remote = this.getControlledDevice();
      if (!remote) return false;
      this.sendCommand(remote.id, 'prev');
      return true;
    },

    handleRemoteSeek(seconds) {
      const remote = this.getControlledDevice();
      if (!remote) return false;
      const ms = Math.max(0, Math.round(seconds * 1000));
      this._setOptimistic({ positionMs: ms });
      this.sendCommand(remote.id, 'seek', { value: ms, positionMs: ms, playing: this._opt('playing', !!remote.playing) });
      this.renderUI();
      return true;
    },

    handleRemoteVolume(vol) {
      const remote = this.getControlledDevice();
      if (!remote) return false;
      const clamped = Math.max(0, Math.min(1, vol));
      this._setOptimistic({ volume: clamped, muted: clamped <= 0.001 });
      this.sendCommand(remote.id, 'volume', { value: Math.round(clamped * 100) / 100 });
      this.renderUI();
      return true;
    },

    handleRemoteMute() {
      const remote = this.getControlledDevice();
      if (!remote) return false;
      const next = !this._opt('muted', !!remote.muted);
      this._setOptimistic({ muted: next });
      this.sendCommand(remote.id, 'mute', { value: next ? 1 : 0 });
      this.renderUI();
      return true;
    },

    handleRemoteShuffle() {
      const remote = this.getControlledDevice();
      if (!remote) return false;
      const next = !this._opt('shuffle', !!remote.shuffle);
      this._setOptimistic({ shuffle: next });
      this.sendCommand(remote.id, 'shuffle', { value: next ? 1 : 0 });
      this.renderUI();
      return true;
    },

    handleRemoteRepeat() {
      const remote = this.getControlledDevice();
      if (!remote) return false;
      const next = (Number(this._opt('repeat', Number(remote.repeat || 0))) + 1) % 3;
      this._setOptimistic({ repeat: next });
      this.sendCommand(remote.id, 'repeat', { value: next });
      this.renderUI();
      return true;
    },

    handleRemotePlayTrack(track) {
      const remote = this.getControlledDevice();
      if (!remote) return false;
      const payload = trackToPayload(track, 0);
      if (!payload || payload.localOnly) {
        this.claimLocalPlayback();
        if (typeof showToast === 'function') showToast(trText('Esta pista solo está en este navegador; se reproduce aquí.'));
        return false;
      }
      const q = (state.queue || []).slice(0, MAX_SHARED_QUEUE).map(t => trackToPayload(t, 0)).filter(p => p && !p.localOnly);
      if (!q.some(p => p.videoId === payload.videoId)) q.unshift(payload);
      const qIdx = Math.max(0, q.findIndex(p => p.videoId === payload.videoId));
      this._setOptimistic({ playing: true, positionMs: 0 });
      this.sendCommand(remote.id, 'play_track', { track: payload, queue: q, queueIndex: qIdx, positionMs: 0, playing: true });
      this._syncTicker();
      this.renderUI();
      return true;
    },

    async selectDevice(targetId) {
      const myId = this.getDeviceId();
      if (!targetId) return;
      const now = Date.now();

      if (targetId === myId) {
        const prev = this.getControlledDevice();
        this._controlledDeviceId = '';
        this._localPinnedAt = now;
        this._optimistic = {};
        this._lastRemoteTrackKey = '';
        if (prev?.track) {
          if (prev.track.localOnly) {
            if (typeof showToast === 'function') showToast(trText('Esa pista solo existe localmente en ') + prev.name);
          } else {
            const pos = estimatedPositionMs(prev, now);
            this.sendCommand(prev.id, 'stop_transfer', { playing: false });
            await this._startLocalTransferred({
              track: prev.track,
              queue: prev.queue || [prev.track],
              queueIndex: prev.queueIndex || 0,
              positionMs: pos,
              playing: !!prev.playing,
            });
          }
        } else {
          this.publishLocalState(true, true);
        }
        this._syncTicker();
        this.renderUI();
        return;
      }

      const target = this.findDevice(targetId);
      if (!target) return;

      const prevRemote = this.getControlledDevice();
      if (prevRemote && prevRemote.id !== targetId) {
        if (prevRemote.playing && prevRemote.track && !prevRemote.track.localOnly) {
          const pos = estimatedPositionMs(prevRemote, now);
          this.sendCommand(prevRemote.id, 'stop_transfer', { playing: false });
          this.sendCommand(targetId, 'transfer_here', {
            track: prevRemote.track,
            queue: prevRemote.queue || [prevRemote.track],
            queueIndex: prevRemote.queueIndex || 0,
            positionMs: pos,
            playing: true,
          });
        }
        this._controlledDeviceId = targetId;
        this._optimistic = {};
        this._syncTicker();
        this.renderUI();
        return;
      }

      const localPayload = trackToPayload(state.currentTrack, Number.isFinite(audio.duration) ? audio.duration : 0);
      if (localPayload && (state.isPlaying || !target.track)) {
        if (localPayload.localOnly) {
          if (target.track) {
            audio.pause();
            this._controlledDeviceId = targetId;
          } else {
            if (typeof showToast === 'function') showToast(trText('Esta canción es solo local y no se puede transferir a otro dispositivo.'));
            return;
          }
        } else {
          const posMs = Math.max(0, Math.round((audio.currentTime || 0) * 1000));
          const q = (state.queue || []).slice(0, MAX_SHARED_QUEUE).map(t => trackToPayload(t, 0)).filter(p => p && !p.localOnly);
          if (!q.some(p => p.videoId === localPayload.videoId)) q.unshift(localPayload);
          const qIdx = Math.max(0, q.findIndex(p => p.videoId === localPayload.videoId));
          audio.pause();
          this.sendCommand(targetId, 'transfer_here', {
            track: localPayload,
            queue: q,
            queueIndex: qIdx,
            positionMs: posMs,
            playing: true,
          });
          this._controlledDeviceId = targetId;
          this._setOptimistic({ playing: true, positionMs: posMs });
          this.publishLocalState(true, false);
        }
      } else {
        this._controlledDeviceId = targetId;
        this._optimistic = {};
      }
      this._syncTicker();
      this.renderUI();
    },

    // ── Compact, Flicker-Free UI ──────────────────────────────────────────

    bindUI() {
      if (this._uiBound || typeof document === 'undefined') return;
      this._uiBound = true;
      const btn = document.getElementById('connect-toggle-btn');
      const badge = document.getElementById('connect-active-badge');
      const popover = document.getElementById('connect-popover');
      const closeBtn = document.getElementById('close-connect-btn');
      if (btn) {
        btn.addEventListener('click', (e) => {
          e.stopPropagation();
          this.togglePopover();
        });
      }
      if (badge) {
        badge.addEventListener('click', (e) => {
          e.stopPropagation();
          this.togglePopover();
        });
      }
      if (closeBtn) {
        closeBtn.addEventListener('click', () => this.togglePopover(false));
      }
      document.addEventListener('click', (e) => {
        if (!this._popoverOpen) return;
        if (popover && !popover.contains(e.target) && e.target !== btn && !btn?.contains(e.target)) {
          this.togglePopover(false);
        }
      });
      window.addEventListener('pagehide', () => this._publishOffline());
    },

    togglePopover(force) {
      const popover = document.getElementById('connect-popover');
      if (!popover) return;
      this._popoverOpen = typeof force === 'boolean' ? force : !this._popoverOpen;
      popover.hidden = !this._popoverOpen;
      popover.classList.toggle('open', this._popoverOpen);
      if (this._popoverOpen) {
        this._lastRenderedListSig = '';
        this.renderPopoverList();
      }
    },

    _syncTicker() {
      clearInterval(this._tickTimer);
      this._tickTimer = null;
      const remote = this.getControlledDevice();
      if (remote && this._opt('playing', !!remote.playing)) {
        this._tickTimer = setInterval(() => this._tickRemoteProgress(), 450);
      }
    },

    _tickRemoteProgress() {
      const remote = this.getControlledDevice();
      if (!remote || !this._opt('playing', !!remote.playing)) {
        clearInterval(this._tickTimer);
        this._tickTimer = null;
        return;
      }
      const posMs = Date.now() < this._optimisticUntil && 'positionMs' in this._optimistic
        ? this._optimistic.positionMs
        : estimatedPositionMs(remote, Date.now());
      const durMs = Number(remote.durationMs || remote.track?.durationMs || 0);
      if (typeof updateProgress === 'function') {
        updateProgress(posMs / 1000, durMs / 1000);
      }
    },

    renderUI() {
      if (typeof document === 'undefined') return;
      const remote = this.getControlledDevice();
      const btn = document.getElementById('connect-toggle-btn');
      const btnIcon = document.getElementById('connect-toggle-icon');
      const dot = document.getElementById('connect-status-dot');
      const badge = document.getElementById('connect-active-badge');
      const badgeIcon = document.getElementById('connect-badge-icon');
      const badgeName = document.getElementById('connect-badge-name');
      const otherCount = this.otherOnlineCount();

      if (btn) {
        btn.classList.toggle('active', !!remote);
        btn.classList.toggle('has-devices', !!remote || otherCount > 0);
        btn.title = remote ? `${trText('Escuchando en ')}${remote.name}` : trText('Dispositivos');
      }
      if (btnIcon) {
        const nextSrc = remote ? platformIcon(remote.platform) : 'icons/devices.svg';
        if (btnIcon.getAttribute('src') !== nextSrc) btnIcon.setAttribute('src', nextSrc);
      }
      if (dot) dot.hidden = !(remote || otherCount > 0);

      if (remote && remote.track) {
        document.body.classList.add('connect-remote-active');
        if (badge) badge.hidden = false;
        if (badgeIcon) {
          const pIcon = platformIcon(remote.platform);
          if (badgeIcon.getAttribute('src') !== pIcon) badgeIcon.setAttribute('src', pIcon);
        }
        if (badgeName && badgeName.textContent !== remote.name) badgeName.textContent = remote.name;

        const trackKey = `${remote.id}|${remote.track.videoId}|${remote.track.title}`;
        if (trackKey !== this._lastRemoteTrackKey) {
          this._lastRemoteTrackKey = trackKey;
          const titleEl = document.getElementById('player-title');
          const artistEl = document.getElementById('player-artist');
          const thumbEl = document.getElementById('player-thumb');
          if (titleEl) titleEl.textContent = remote.track.title || 'MusicBox';
          if (artistEl) artistEl.textContent = remote.track.artist || '';
          if (thumbEl && remote.track.thumbnail) thumbEl.src = remote.track.thumbnail;
        }

        const isPlaying = !!this._opt('playing', !!remote.playing);
        const playIcon = document.getElementById('play-pause-icon');
        if (playIcon) {
          const iconPath = isPlaying ? 'icons/pause.svg' : 'icons/play.svg';
          if (playIcon.getAttribute('src') !== iconPath) playIcon.setAttribute('src', iconPath);
        }
        const vol = Number(this._opt('volume', Number(remote.volume ?? 0.8)));
        const muted = !!this._opt('muted', !!remote.muted);
        if (typeof updateVolumeUI === 'function' && !document.getElementById('volume-wrap')?.classList.contains('dragging')) {
          updateVolumeUI(vol, muted);
        }
        document.getElementById('shuffle-btn')?.classList.toggle('active', !!this._opt('shuffle', !!remote.shuffle));
        const rep = Number(this._opt('repeat', Number(remote.repeat || 0)));
        const repBtn = document.getElementById('repeat-btn');
        const repIcon = document.getElementById('repeat-icon');
        if (repBtn) repBtn.classList.toggle('active', rep !== 0);
        if (repIcon) {
          const rSrc = rep === 2 ? 'icons/repeat_one.svg' : 'icons/repeat.svg';
          if (repIcon.getAttribute('src') !== rSrc) repIcon.setAttribute('src', rSrc);
        }
        const posMs = Date.now() < this._optimisticUntil && 'positionMs' in this._optimistic
          ? this._optimistic.positionMs
          : estimatedPositionMs(remote, Date.now());
        const durMs = Number(remote.durationMs || remote.track?.durationMs || 0);
        if (typeof updateProgress === 'function') updateProgress(posMs / 1000, durMs / 1000);
      } else {
        const wasRemote = document.body.classList.contains('connect-remote-active');
        document.body.classList.remove('connect-remote-active');
        if (badge) badge.hidden = true;
        if (wasRemote && typeof updateVolumeUI === 'function') updateVolumeUI(state.volume, state.isMuted);
        if (wasRemote && typeof state !== 'undefined' && state.currentTrack && typeof updatePlayerBarUI === 'function') {
          updatePlayerBarUI(state.currentTrack);
          if (typeof updatePlayPauseButton === 'function') updatePlayPauseButton();
        }
      }

      if (this._popoverOpen) this.renderPopoverList();
    },

    renderPopoverList() {
      const list = document.getElementById('connect-devices-list');
      const subtitle = document.getElementById('connect-popover-subtitle');
      const hint = document.getElementById('connect-popover-hint');
      if (!list) return;

      const myId = this.getDeviceId();
      const now = Date.now();
      const remote = this.getControlledDevice();
      const selectedId = remote ? remote.id : myId;

      if (subtitle) {
        subtitle.textContent = remote
          ? `${trText('Escuchando en ')}${remote.name} · ${platformLabel(remote.platform)}`
          : trText('Escuchando en este navegador');
        subtitle.classList.toggle('is-remote', !!remote);
      }

      const items = this._devices.filter(d => isDeviceOnline(d, now));
      if (!items.some(d => d.id === myId) && myId) {
        items.unshift({
          id: myId,
          name: this._deviceName,
          platform: PLATFORM_WEB,
          playing: typeof state !== 'undefined' && !!state.isPlaying,
          track: typeof state !== 'undefined' ? trackToPayload(state.currentTrack, 0) : null,
        });
      }

      const sig = `${selectedId}|${this.isSignedIn()}|` + items.map(d => `${d.id}:${d.name}:${d.platform}:${!!d.playing}:${d.track?.title || ''}`).join(';');
      if (sig === this._lastRenderedListSig) return;
      this._lastRenderedListSig = sig;

      list.innerHTML = '';
      for (const dev of items) {
        const isSelf = dev.id === myId;
        const isSelected = dev.id === selectedId;
        const row = document.createElement('button');
        row.type = 'button';
        row.className = 'connect-device-row' + (isSelected ? ' selected' : '');

        const pLabel = platformLabel(dev.platform);
        let detail = `${pLabel} · ${trText('Disponible')}`;
        if (dev.playing && dev.track?.title) detail = `${pLabel} · ${trText('Reproduciendo')} · ${dev.track.title}`;
        else if (dev.track?.title) detail = `${pLabel} · ${trText('En pausa')} · ${dev.track.title}`;

        const iconWrap = document.createElement('span');
        iconWrap.className = 'connect-device-icon-wrap';
        const img = document.createElement('img');
        img.src = platformIcon(dev.platform);
        img.alt = pLabel;
        iconWrap.appendChild(img);

        const info = document.createElement('span');
        info.className = 'connect-device-info';
        const nameEl = document.createElement('span');
        nameEl.className = 'connect-device-name';
        nameEl.textContent = isSelf ? `${trText('Este navegador')} · ${dev.name}` : dev.name;
        const subEl = document.createElement('span');
        subEl.className = 'connect-device-status';
        subEl.textContent = detail;
        info.appendChild(nameEl);
        info.appendChild(subEl);

        const action = document.createElement('span');
        action.className = 'connect-device-action';
        action.textContent = isSelected
          ? (dev.playing ? `● ${trText('Activo')}` : trText('Activo'))
          : (isSelf ? trText('Escuchar aquí') : trText('Cambiar'));

        row.appendChild(iconWrap);
        row.appendChild(info);
        row.appendChild(action);
        row.addEventListener('click', () => {
          if (!isSelected) this.selectDevice(dev.id);
          this.togglePopover(false);
        });
        list.appendChild(row);
      }

      if (hint) {
        const noOthers = this.otherOnlineCount() === 0;
        hint.hidden = !noOthers;
        if (noOthers) {
          hint.textContent = this.isSignedIn()
            ? trText('Abre MusicBox en tu teléfono o computador con tu cuenta para controlar o cambiar la reproducción al instante.')
            : trText('Inicia sesión para conectar y controlar MusicBox entre tus dispositivos.');
        }
      }
    },
  };

  if (typeof module !== 'undefined' && module.exports) {
    module.exports = controller;
  }
  if (root) {
    root.MusicBoxConnect = controller;
  }
})(typeof window !== 'undefined' ? window : globalThis);
