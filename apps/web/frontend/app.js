/**
 * MusicBox Web - interfaz compartida con MusicBox Desktop
 * Motor de Reproducción Híbrido (Online YouTube IFrame + Offline IndexedDB)
 */

// --- Base de Datos IndexedDB (MusicBoxDB) ---
class MusicBoxStorage {
  constructor() {
    this.dbName = new URLSearchParams(location.search).has("verification") ? "MusicBoxVerification" : "MusicBoxDB";
    this.version = 2;
    this.db = null;
  }

  async init() {
    return new Promise((resolve, reject) => {
      const request = indexedDB.open(this.dbName, this.version);

      request.onupgradeneeded = (e) => {
        const db = e.target.result;
        if (!db.objectStoreNames.contains("offline_tracks")) {
          db.createObjectStore("offline_tracks", { keyPath: "id" });
        }
        if (!db.objectStoreNames.contains("favorites")) {
          db.createObjectStore("favorites", { keyPath: "id" });
        }
        if (!db.objectStoreNames.contains("playlists")) {
          db.createObjectStore("playlists", { keyPath: "id" });
        }
        if (!db.objectStoreNames.contains("history")) {
          const histStore = db.createObjectStore("history", { keyPath: "id" });
          histStore.createIndex("playedAt", "playedAt", { unique: false });
        }
      };

      request.onsuccess = (e) => {
        this.db = e.target.result;
        resolve();
      };

      request.onerror = (e) => reject(e);
    });
  }

  // --- Descargas Offline ---
  async saveOfflineTrack(track, audioBlob, lyricsData, artwork = {}) {
    return new Promise((resolve, reject) => {
      const tx = this.db.transaction("offline_tracks", "readwrite");
      const store = tx.objectStore("offline_tracks");
      const data = {
        id: track.id,
        title: track.title,
        artist: track.artist,
        album: track.album || "",
        duration: track.duration || 0,
        thumbnail: track.thumbnail || "",
        folder: track.folder || '',
        audioBlob: audioBlob,
        sizeBytes: audioBlob ? audioBlob.size : 0,
        lyrics: lyricsData || null,
        ...artwork,
        savedAt: Date.now()
      };
      const req = store.put(data);
      tx.oncomplete = () => resolve(data);
      req.onerror = (e) => reject(e);
    });
  }

  async getOfflineTrack(id) {
    return new Promise((resolve) => {
      const tx = this.db.transaction("offline_tracks", "readonly");
      const store = tx.objectStore("offline_tracks");
      const req = store.get(id);
      req.onsuccess = () => resolve(req.result || null);
      req.onerror = () => resolve(null);
    });
  }

  async getAllOfflineTracks() {
    return new Promise((resolve) => {
      const tx = this.db.transaction("offline_tracks", "readonly");
      const store = tx.objectStore("offline_tracks");
      const req = store.getAll();
      req.onsuccess = () => resolve(req.result || []);
      req.onerror = () => resolve([]);
    });
  }

  async removeOfflineTrack(id) {
    return new Promise((resolve, reject) => {
      const tx = this.db.transaction("offline_tracks", "readwrite");
      const store = tx.objectStore("offline_tracks");
      const req = store.delete(id);
      req.onsuccess = () => resolve();
      req.onerror = (e) => reject(e);
    });
  }

  async clearAllOfflineTracks() {
    return new Promise((resolve, reject) => {
      const tx = this.db.transaction("offline_tracks", "readwrite");
      const store = tx.objectStore("offline_tracks");
      const req = store.clear();
      req.onsuccess = () => resolve();
      req.onerror = (e) => reject(e);
    });
  }

  // --- Favoritos ---
  async addFavorite(track) {
    if (!track || !track.id) return;
    return new Promise((resolve, reject) => {
      const tx = this.db.transaction("favorites", "readwrite");
      const store = tx.objectStore("favorites");
      store.put({ ...track, addedAt: Date.now() });
      tx.oncomplete = () => resolve(true);
      tx.onerror = (e) => reject(e);
    });
  }

  async toggleFavorite(track) {
    const isFav = await this.isFavorite(track.id);
    return new Promise((resolve, reject) => {
      const tx = this.db.transaction("favorites", "readwrite");
      const store = tx.objectStore("favorites");
      if (isFav) {
        store.delete(track.id);
      } else {
        store.put({ ...track, addedAt: Date.now() });
      }
      tx.oncomplete = () => { scheduleCloudSave(); window.scheduleSidebarPlaylistsRefresh?.(); resolve(!isFav); };
      tx.onerror = () => reject(tx.error);
    });
  }

  async isFavorite(id) {
    return new Promise((resolve) => {
      const tx = this.db.transaction("favorites", "readonly");
      const store = tx.objectStore("favorites");
      const req = store.get(id);
      req.onsuccess = () => resolve(!!req.result);
      req.onerror = () => resolve(false);
    });
  }

  async getAllFavorites() {
    return new Promise((resolve) => {
      const tx = this.db.transaction("favorites", "readonly");
      const store = tx.objectStore("favorites");
      const req = store.getAll();
      req.onsuccess = () => resolve(req.result || []);
      req.onerror = () => resolve([]);
    });
  }

  // --- Historial ---
  async recordHistory(track) {
    if (!track || !track.id) return;
    recordAccountPlay(track);
    return new Promise((resolve) => {
      const tx = this.db.transaction("history", "readwrite");
      const store = tx.objectStore("history");
      const getReq = store.get(track.id);
      getReq.onsuccess = () => {
        const existing = getReq.result;
        const plays = existing ? (existing.plays || 1) + 1 : 1;
        store.put({
          ...track,
          plays,
          playedAt: Date.now()
        });
        resolve();
      };
      getReq.onerror = () => resolve();
    });
  }

  async getRecentHistory(limit = 40) {
    if(state.user?.authenticated)return Object.values(accountActivity().played||{}).sort((a,b)=>b.at-a.at).slice(0,limit).map(row=>({...row,playedAt:row.at}));
    return new Promise((resolve) => {
      const tx = this.db.transaction("history", "readonly");
      const store = tx.objectStore("history");
      const req = store.getAll();
      req.onsuccess = () => {
        const items = req.result || [];
        items.sort((a, b) => (b.playedAt || 0) - (a.playedAt || 0));
        resolve(items.slice(0, limit));
      };
      req.onerror = () => resolve([]);
    });
  }

  async clearHistory() {
    mergeAccountActivity({...accountActivity(),playedClearedAt:Date.now()});scheduleCloudSave();
    return new Promise((resolve, reject) => {
      const tx = this.db.transaction("history", "readwrite");
      const store = tx.objectStore("history");
      const req = store.clear();
      req.onsuccess = () => resolve();
      req.onerror = (e) => reject(e);
    });
  }

  // --- Playlists ---
  async getAllPlaylists() {
    return new Promise((resolve) => {
      const tx = this.db.transaction("playlists", "readonly");
      const store = tx.objectStore("playlists");
      const req = store.getAll();
      req.onsuccess = () => resolve(req.result || []);
      req.onerror = () => resolve([]);
    });
  }

  async readLibrary() {
    return new Promise((resolve, reject) => {
      const transaction = this.db.transaction(["playlists", "favorites"], "readonly");
      const playlists = transaction.objectStore("playlists").getAll();
      const favorites = transaction.objectStore("favorites").getAll();
      transaction.oncomplete = () => resolve([playlists.result, favorites.result]);
      transaction.onerror = transaction.onabort = () => reject(transaction.error);
    });
  }

  async savePlaylist(playlist) {
    return new Promise((resolve, reject) => {
      const tx = this.db.transaction("playlists", "readwrite");
      const store = tx.objectStore("playlists");
      const req = store.get(playlist.id);
      req.onsuccess = () => {
        const previous = req.result;
        const dates = {...playlist.entryAddedAt};
        const positions = new Map((previous?.tracks || []).map((track, index) => [track.id, index + 1]));
        const now = Date.now();
        for (const [index, track] of (playlist.tracks || []).entries()) {
          const key = MusicBoxCore.entryKey(track.id);
          dates[key] = positions.has(track.id)
            ? previous.entryAddedAt?.[key] || dates[key] || positions.get(track.id)
            : (previous ? now + index : dates[key] || now + index);
        }
        playlist.entryAddedAt = dates;
        store.put(playlist);
      };
      tx.oncomplete = () => { resolve(playlist); scheduleCloudSave(); window.scheduleSidebarPlaylistsRefresh?.(); };
      tx.onerror = tx.onabort = reject;
    });
  }

  async changePlaylistMembership(track, destination, source = null) {
    if (!track?.id || !destination || (source && source.id === destination.id)) return null;
    return new Promise((resolve, reject) => {
      const transaction = this.db.transaction(["playlists", "favorites"], "readwrite");
      const playlists = transaction.objectStore("playlists");
      const favorites = transaction.objectStore("favorites");
      const targetRequest = destination.favorite ? favorites.get(track.id) : playlists.get(destination.id);
      const sourceRequest = source && (source.favorite ? favorites.get(track.id) : playlists.get(source.id));
      let result = null;
      let applied = false;

      function apply() {
        if (applied || targetRequest.readyState !== "done" || (sourceRequest && sourceRequest.readyState !== "done")) return;
        applied = true;
        const currentTarget = targetRequest.result;
        const currentSource = sourceRequest?.result;
        if (!destination.favorite && !currentTarget) return;
        const originTrack = source?.favorite ? currentSource : currentSource?.tracks?.find(row => row.id === track.id);
        if (source && !originTrack) return;

        const targetTrack = destination.favorite ? currentTarget : currentTarget.tracks?.find(row => row.id === track.id);
        const key = MusicBoxCore.entryKey(track.id);
        const now = Date.now();
        if (!targetTrack) {
          if (destination.favorite) {
            favorites.put({ ...(originTrack || track), addedAt: now });
          } else {
            currentTarget.tracks = [...(currentTarget.tracks || []), originTrack || track];
            currentTarget.entryAddedAt = { ...currentTarget.entryAddedAt, [key]: now };
            playlists.put(currentTarget);
          }
        }

        if (source?.favorite) {
          favorites.delete(track.id);
        } else if (source) {
          currentSource.tracks = currentSource.tracks.filter(row => row.id !== track.id);
          if (currentSource.entryAddedAt) delete currentSource.entryAddedAt[key];
          playlists.put(currentSource);
        }
        result = { added: !targetTrack, source: currentSource, autoDownload: !!currentTarget?.autoDownload };
      }

      targetRequest.onsuccess = apply;
      if (sourceRequest) sourceRequest.onsuccess = apply;
      transaction.oncomplete = () => {
        if (result && (source || result.added)) {
          scheduleCloudSave();
          window.scheduleSidebarPlaylistsRefresh?.();
        }
        resolve(result);
      };
      transaction.onerror = transaction.onabort = () => reject(transaction.error);
    });
  }

  async removeFavorite(id) {
    return new Promise((resolve, reject) => {
      const transaction = this.db.transaction("favorites", "readwrite");
      transaction.objectStore("favorites").delete(id);
      transaction.oncomplete = () => {
        scheduleCloudSave();
        window.scheduleSidebarPlaylistsRefresh?.();
        resolve();
      };
      transaction.onerror = transaction.onabort = () => reject(transaction.error);
    });
  }
}

function readSavedUser() {
  if (new URLSearchParams(location.search).has('verification')) return { name: 'Pruebas', authenticated: false };
  try { return JSON.parse(localStorage.getItem('musicbox_user') || 'null'); } catch { return null; }
}
// --- Estado Global ---
const state = {
  user: readSavedUser(),
  currentTrack: null,
  queue: [],
  queueOriginal: [],
  queueIndex: -1,
  isPlaying: false,
  isShuffle: false,
  repeatMode: "off", // 'off' | 'all' | 'one'
  volume: 0.8,
  isMuted: false,
  activeView: "home",
  lyrics: [],
  lyricsOpen: false,
  queueOpen: false,
  videoDockOpen: false,
  isOfflinePlayback: false,
  searchQuery: "",
  searchFilter: "all",
  theme: localStorage.getItem("musicbox_theme") || "dark",
  accent: localStorage.getItem("musicbox_accent") || "blue",
  language: localStorage.getItem("musicbox_lang") || "auto",
  sidebarCollapsed: localStorage.getItem("musicbox_sidebar_collapsed") === "true",
  cachedRecommendations: null,
  contextMenuTrack: null
};

const storage = new MusicBoxStorage();
const escapeHTML = MusicBoxCore.escape;
let cloudBase = null;
let cloudSaveTimer = null;
let cloudSaving = false;
let cloudSaveAgain = false;
const dirtyPreferences = {};
state.downloadFormat = localStorage.getItem('musicbox_download_format') || 'mp3';
state.downloadQuality = Number(localStorage.getItem('musicbox_download_quality') || 192);
state.webDownloadsEnabled = false;
const WEB_DOWNLOADS_DISABLED_MSG = "Las descargas no están disponibles en la web. Usa MusicBox en Android o Windows.";
function setWebDownloadsEnabled(enabled) {
  const next = Boolean(enabled);
  if (state.webDownloadsEnabled === next) return;
  state.webDownloadsEnabled = next;
  document.dispatchEvent(new Event("musicbox-downloads-availability"));
}
let revocationUnsubscribe = null;
const webDeviceId = localStorage.getItem('musicbox_web_device') || ('web_' + crypto.randomUUID().replaceAll('-', ''));
localStorage.setItem('musicbox_web_device', webDeviceId);
let loginControlsReady = false;
let updateQrVisibility = () => {};
let signingOut = false;
let interactiveLogin = false;
let queuedQrApproval = null;

function sessionStartedAt(user) {
  const lastSignIn = Date.parse(user.metadata?.lastSignInTime);
  if (Number.isFinite(lastSignIn)) return lastSignIn;
  return state.user?.uid === user.uid ? state.user.signedInAt || Date.now() : Date.now();
}
let applyingCloud = false;
let playbackGeneration = 0;
let searchGeneration = 0;
let currentBlobUrl = null;
let activePlaylist = null;
let recordedGeneration = -1;
const listeningClock = new MusicBoxCore.ListeningClock();
let fallbackGeneration = -1;
function recordPlayback() {
  if (!state.currentTrack || listeningClock.elapsed < 30000 || recordedGeneration === playbackGeneration) return;
  recordedGeneration = playbackGeneration;
  storage.recordHistory(state.currentTrack);
  recordWebStats(state.currentTrack,0,true);
}
function scheduleCloudSave() {
  if (state.user?.authenticated && state.user.uid) localStorage.setItem('musicbox_pending_prefs:' + state.user.uid, JSON.stringify(dirtyPreferences));
  if (!cloudBase || !state.user?.authenticated || signingOut) return;
  clearTimeout(cloudSaveTimer);
  cloudSaveTimer = setTimeout(pushStateToFirestore, 600);
}
let audio = document.createElement('video'); // Current native engine; crossfade temporarily retains its predecessor.
audio.id = 'local-media-player';
audio.playsInline = true;
audio.controls = true;
audio.preload = 'auto';
audio.style.display = 'none';
let streamRetried = false;
let wantsPlayback = false;

// Si YouTube bloquea al servidor, el audio en línea pasa al reproductor oficial de YouTube en el navegador
// (<yt-media>, ytmedia.js). Se recuerda durante la sesión para no provocar 503 repetidos en medio de una playlist.
const SERVER_STREAM_RETRY_MS = 6 * 60 * 60 * 1000;
let serverStreamBlockedUntil = 0;
let consecutivePlaybackErrors = 0;
let nativeEngine = audio;
let youtubeEngine = null;
const serverStreamBlocked = () => Date.now() < serverStreamBlockedUntil;

function useEngine(youtube) {
  if (!!audio.isYouTube === youtube) return;
  if (!youtube) nativeEngine = nativeEngine || document.createElement('video');
  else {
    nativeEngine = audio;
    if (!youtubeEngine) youtubeEngine = document.createElement('yt-media');
  }
  const next = youtube ? youtubeEngine : nativeEngine;
  cancelWebFade();
  audio.pause();
  audio.removeAttribute('src');
  audio.load();
  audio.removeAttribute('id');
  // El iframe se queda en el DOM (oculto) para no recrear el reproductor de YouTube; el vídeo nativo sí se retira.
  if (youtube) audio.remove();
  else audio.classList.add('yt-media-hidden');
  audio = next;
  audio.id = 'local-media-player';
  if (!audio.isConnected) document.getElementById('player-video-surface').append(audio);
  if (!audio.__musicboxListeners) { audio.__musicboxListeners = true; setupAudioListeners(); }
  audio.volume = state.isMuted ? 0 : state.volume;
  paintInlineVideo(state.videoDockOpen);
}

function prewarmYouTubeEngine() {
  if (verificationMode || !navigator.onLine) return;
  if (!youtubeEngine) {
    youtubeEngine = document.createElement('yt-media');
    youtubeEngine.classList.add('yt-media-hidden');
  }
  const host = document.getElementById('player-video-surface');
  if (host && !youtubeEngine.isConnected) host.append(youtubeEngine);
  youtubeEngine.prewarm?.();
}

// Pasa la canción actual al reproductor de YouTube desde el mismo segundo.
function playWithYouTube(position = 0, playing = true) {
  const track = state.currentTrack;
  if (!track || !/^[A-Za-z0-9_-]{11}$/.test(track.id)) return false;
  serverStreamBlockedUntil = Date.now() + SERVER_STREAM_RETRY_MS;
  const video = state.videoDockOpen;
  useEngine(true);
  audio.setVideoVisible(video);
  audio.src = 'yt:' + track.id;
  if (position > 0) audio.currentTime = position;
  wantsPlayback = playing;
  if (playing) audio.play();
  return true;
}
let syncInterval = null;

// Helper para URLs de la API relativas
function apiUrl(endpoint) {
  const url = new URL(endpoint.replace(/^\//, ""), new URL('./', window.location.href));
  return url.pathname + url.search;
}

// ==========================================================================
// Estado del cambio entre audio y video
// ==========================================================================
let inlineVideoRestore = null;
let trackHasLocalVideo = false;

// ==========================================================================
// Inicialización al Cargar el DOM
// ==========================================================================
document.addEventListener("DOMContentLoaded", async () => {
  // Aplicar tema y acento
  document.documentElement.setAttribute("data-theme", state.theme);
  if (state.accent === "orange") document.documentElement.setAttribute("data-accent", "orange");

  // Inicializar BrandMark Wave Canvas en Sidebar y en Login
  initBrandMarkCanvas("brand-canvas", "brand-mark");
  initBrandMarkCanvas("login-brand-canvas", "login-brand-mark");

  // Sidebar Collapse inicial
  if (state.sidebarCollapsed) {
    document.getElementById("app-sidebar").classList.add("collapsed");
    document.getElementById("sidebar-toggle-icon").src = "icons/sidebar_expand.svg";
    document.getElementById("sidebar-toggle-btn").title = "Expandir panel";
  }

  // Gestión de Sesión / Login inmediata antes de abrir IndexedDB para evitar parpadeo del Inicio.
  checkAuthSession();

  // Base de datos IndexedDB
  await storage.init();

  // Service Worker
  if (!verificationMode && "serviceWorker" in navigator) {
    navigator.serviceWorker.register("sw.js").catch(() => {});
  }

  // Persistencia de almacenamiento
  if (navigator.storage && navigator.storage.persist) {
    navigator.storage.persist().catch(() => {});
  }

  setupAudioListeners();
  // Si el servidor ya sabe que YouTube lo bloquea, la primera canción va directo al reproductor de YouTube
  // y precalentamos el iframe en segundo plano para evitar los 4-7 s de arranque en frío.
  fetch(apiUrl("api/health")).then(response => response.json())
    .then(health => {
      if (health.stream_blocked) {
        serverStreamBlockedUntil = Date.now() + SERVER_STREAM_RETRY_MS;
        prewarmYouTubeEngine();
      } else if (!verificationMode && navigator.onLine) {
        const idle = window.requestIdleCallback || (fn => setTimeout(fn, 1500));
        idle(() => window.prewarmYouTubeApi?.());
      }
      setWebDownloadsEnabled(health.downloads_enabled === true && !health.stream_blocked);
      if (health.server_time_ms) window.MusicBoxConnect?.syncServerTime?.(health.server_time_ms);
    })
    .catch(() => {});
  setupMediaSession();
  setupUIListeners();
  setupVideoDock();

  // Bucle de sincronización de tiempo (lyrics + progress)
  startSyncLoop();

  // Cargar vista de inicio
  loadHomeView();
  window.scheduleSidebarPlaylistsRefresh?.();

  // Inicializar listeners de Firebase Auth
  setupFirebaseAuthListeners();
});

// ==========================================================================
// Autenticación Real con Firebase y Google (Desktop Parity Main.qml:800-810)
// ==========================================================================
const verificationMode = new URLSearchParams(location.search).has('verification');


let fbApp = null;
let fbAuth = null;
let fbDb = null;
let firebaseListenersAttached = false;
let cloudSyncInFlight = null;
let lastCloudSyncAt = 0;
let cloudRetryTimer = null;
let firebaseConfigRequest = null;

function initFirebase() {
  const firebaseConfig = window.MUSICBOX_FIREBASE_CONFIG;
  if (!verificationMode && firebaseConfig && window.firebase && !fbApp) {
    try {
      fbApp = firebase.initializeApp(firebaseConfig);
      fbAuth = firebase.auth();
      fbDb = firebase.firestore();
    } catch (e) {
      console.error("[MusicBox] Error al inicializar Firebase:", e);
    }
  }
}

async function ensureFirebaseReady() {
  initFirebase();
  if (fbAuth) return true;
  if (verificationMode) return false;
  if (!firebaseConfigRequest) {
    firebaseConfigRequest = (async () => {
      try {
        const res = await fetch(apiUrl("runtime-config.js") + "?t=" + Date.now(), {
          cache: "no-store", signal: AbortSignal.timeout(8000)
        });
        if (res.ok) {
          const code = await res.text();
          const match = code.match(/MUSICBOX_FIREBASE_CONFIG\s*=\s*(\{[\s\S]*?\})\s*;?/);
          if (match) {
            window.MUSICBOX_FIREBASE_CONFIG = JSON.parse(match[1]);
            initFirebase();
          }
        }
      } catch (_) {
        // El siguiente intento vuelve a comprobar la configuración.
      } finally {
        firebaseConfigRequest = null;
      }
      return !!fbAuth;
    })();
  }
  return firebaseConfigRequest;
}

async function acceptFirebaseUser(fbUser, welcome = false) {
  if (signingOut || !fbUser || fbAuth.currentUser?.uid !== fbUser.uid) return;
  const user = {
    uid: fbUser.uid,
    name: fbUser.displayName || fbUser.email,
    email: fbUser.email,
    photo: fbUser.photoURL || "",
    authenticated: true,
    signedInAt: sessionStartedAt(fbUser)
  };
  const prevUid = state.user?.uid || 'guest';
  state.user = user;
  localStorage.setItem("musicbox_user", JSON.stringify(user));
  if (prevUid !== user.uid) invalidateHomeCache();
  checkAuthSession();
  if (welcome) showToast(`Bienvenido, ${user.name}`);
  await syncWithFirestore(user.uid);
  if (prevUid !== user.uid && state.activeView === "home" && !state.searchQuery) {
    void loadHomeData({ force: true, background: true });
  }
}

function triggerCloudResyncIfNeeded(force = false) {
  if (!state.user?.authenticated || !state.user.uid) return;
  if (!fbAuth?.currentUser || fbAuth.currentUser.uid !== state.user.uid) return;
  if (force || !cloudBase || Date.now() - lastCloudSyncAt > 30000) {
    syncWithFirestore(state.user.uid);
  } else if (cloudSaveAgain) {
    scheduleCloudSave();
  }
}

async function setupFirebaseAuthListeners() {
  if (firebaseListenersAttached) return;
  const ready = await ensureFirebaseReady();
  if (!ready || !fbAuth || firebaseListenersAttached) return;
  firebaseListenersAttached = true;

  window.addEventListener("online", () => triggerCloudResyncIfNeeded(true));
  document.addEventListener("visibilitychange", () => {
    if (!document.hidden) triggerCloudResyncIfNeeded(false);
  });

  // Manejar retorno de redirect en caso de que popup haya sido bloqueado
  fbAuth.getRedirectResult().then(async (result) => {
    if (result?.user) await acceptFirebaseUser(result.user, true);
  }).catch((err) => {
    console.warn("[MusicBox] Error getRedirectResult:", err);
  });

  fbAuth.onAuthStateChanged(async (fbUser) => {
    if (signingOut || interactiveLogin) return;
    if (fbUser) {
      await acceptFirebaseUser(fbUser);
    } else if (state.user?.authenticated) {
      cloudBase = null;
      stopAccountWatch();
      revocationUnsubscribe?.();
      revocationUnsubscribe = null;
      window.MusicBoxConnect?.stop(false);
      state.user = null;
      localStorage.removeItem("musicbox_user");
      checkAuthSession();
      showToast("Tu sesión necesita reconectarse para sincronizar tus playlists.");
    }
  });
}

function checkAuthSession() {
  const loginOverlay = document.getElementById("login-overlay");
  const nameModal = document.getElementById("modal-user-name");
  const emailModal = document.getElementById("modal-user-email");
  const avatarWrap = document.getElementById("sidebar-account-avatar");
  const modalAvatarWrap = document.getElementById("modal-user-avatar");

  const initial = (state.user?.name || state.user?.email || "U").charAt(0).toUpperCase();
  for (const wrap of [avatarWrap, modalAvatarWrap]) {
    if (!wrap) continue;
    const fallback = wrap.querySelector("span");
    fallback.textContent = initial;
    fallback.hidden = false;
    wrap.querySelector("img")?.remove();
    if (!state.user?.photo) continue;
    const photo = new Image();
    photo.alt = "";
    photo.hidden = true;
    photo.onload = () => {
      if (photo.parentNode !== wrap) return;
      photo.hidden = false;
      fallback.hidden = true;
    };
    photo.onerror = () => photo.remove();
    wrap.append(photo);
    photo.src = state.user.photo;
  }

  document.documentElement.classList.toggle("auth-required", !state.user);
  if (!state.user) {
    loginOverlay.style.display = "flex";
  } else {
    loginOverlay.style.display = "none";
    if (nameModal) nameModal.textContent = state.user.name || "Usuario MusicBox";
    if (emailModal) emailModal.textContent = state.user.email || "openmusicbox.duckdns.org";
  }

  updateQrVisibility();
  if (loginControlsReady) return;
  loginControlsReady = true;

  // Botón Continuar con Google Real
  const googleButton = document.getElementById("google-login-btn");
  googleButton.onclick = async () => {
    if (interactiveLogin || signingOut) return;
    interactiveLogin = true;
    googleButton.disabled = true;
    const spinner = document.getElementById("login-spinner");
    const label = document.getElementById("google-login-label");
    const errorText = document.getElementById("login-error-text");
    spinner.style.display = "block";
    label.textContent = "Conectando con Google...";
    errorText.style.display = "none";
    let provider;
    try {
      if (!await ensureFirebaseReady()) {
        errorText.textContent = "El servicio de autenticación de Google aún no está listo. Intenta en unos segundos.";
        errorText.style.display = "block";
        return;
      }
      if (state.user) return;
      provider = new firebase.auth.GoogleAuthProvider();
      provider.addScope("email");
      provider.addScope("profile");
      const result = await fbAuth.signInWithPopup(provider);
      await acceptFirebaseUser(result.user, true);
    } catch (error) {
      if (error.code === "auth/cancelled-popup-request") return;
      if (error.code === "auth/popup-blocked") {
        try {
          await fbAuth.signInWithRedirect(provider);
          return;
        } catch (redirErr) {
          console.error("[MusicBox] Error en redirect:", redirErr);
        }
      }

      if (error.code === "auth/popup-closed-by-user") {
        errorText.textContent = "Ventana de autenticación cerrada.";
      } else if (error.code === "auth/unauthorized-domain") {
        errorText.textContent = "Este dominio no está autorizado para iniciar sesión con Google.";
      } else {
        console.warn("[MusicBox] Error al iniciar sesión con Google:", error);
        errorText.textContent = "No se pudo conectar con Google. Intenta de nuevo o usa el código QR.";
      }
      errorText.style.display = "block";
    } finally {
      interactiveLogin = false;
      googleButton.disabled = false;
      spinner.style.display = "none";
      label.textContent = "Continuar con Google";
      const approval = queuedQrApproval;
      queuedQrApproval = null;
      if (approval && !state.user) void adoptQrSession(approval);
    }
  };

  // Inicio de sesión por QR: siempre visible a la derecha en pantallas amplias (con contador), colapsable si la ventana es estrecha.
  const qrLoginButton = document.getElementById("qr-login-btn");
  const qrLoginPanel = document.getElementById("qr-login-panel");
  const qrLoginFrame = document.getElementById("qr-login-frame");
  const qrLoginImage = document.getElementById("qr-login-image");
  const qrLoginCode = document.getElementById("qr-login-code");
  const qrLoginCountdown = document.getElementById("qr-login-countdown");
  const qrLoginStatus = document.getElementById("qr-login-status");
  const qrExpiredOverlay = document.getElementById("qr-expired-overlay");
  const qrRefreshBtn = document.getElementById("qr-refresh-btn");
  const qrWideMedia = window.matchMedia("(min-width: 740px)");

  let qrPollTimer, qrClockTimer, qrRetryTimer, qrImageTimer;
  let qrRequest = null;
  let qrTicket = null;
  let pollingTicket = null;
  let qrFailures = 0;
  let qrAdopting = false;

  function setQrOpen(open) {
    qrLoginPanel.parentElement.classList.toggle("qr-open", open);
  }

  function qrVisible() {
    return !state.user && loginOverlay.style.display !== "none"
      && (qrWideMedia.matches || qrLoginPanel.parentElement.classList.contains("qr-open"));
  }

  function qrVisual(mode, message, countdown = "") {
    qrLoginFrame.classList.toggle("loading", mode === "loading");
    qrLoginFrame.classList.toggle("ready", mode === "ready");
    qrLoginFrame.classList.toggle("expired", mode === "error");
    qrExpiredOverlay.hidden = mode !== "error";
    qrLoginStatus.textContent = message;
    if (mode === "error") qrLoginStatus.dataset.tone = "error";
    else delete qrLoginStatus.dataset.tone;
    qrLoginCountdown.textContent = countdown;
  }

  function sendQrTicket(action, ticket) {
    return fetch(apiUrl("api/auth/link/" + action), {
      method: "POST", signal: AbortSignal.timeout(8000),
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ code: ticket.code, poll_token: ticket.poll_token })
    });
  }

  function stopQrTimers() {
    clearInterval(qrPollTimer);
    clearInterval(qrClockTimer);
    clearTimeout(qrRetryTimer);
    clearTimeout(qrImageTimer);
    qrPollTimer = qrClockTimer = qrRetryTimer = qrImageTimer = null;
  }

  function stopQr(notifyServer) {
    stopQrTimers();
    qrRequest?.abort();
    qrRequest = null;
    if (notifyServer && qrTicket) sendQrTicket("cancel", qrTicket).catch(() => {});
    qrTicket = pollingTicket = queuedQrApproval = null;
    qrLoginImage.onload = qrLoginImage.onerror = null;
    qrLoginImage.removeAttribute("src");
    qrLoginCode.textContent = "";
  }

  function retryQr(message) {
    stopQr(true);
    qrVisual("error", message);
    if (!document.hidden && navigator.onLine && qrVisible()) {
      const delay = Math.min(30000, 1500 * 2 ** Math.min(qrFailures++, 5));
      qrRetryTimer = setTimeout(() => { qrRetryTimer = null; void startQr(); }, delay);
    }
  }

  function updateQrCountdown() {
    if (!qrTicket || qrAdopting || queuedQrApproval) return;
    const seconds = Math.ceil((qrTicket.expiresAt - Date.now()) / 1000);
    if (seconds <= 0) {
      stopQr(false);
      void startQr();
      return;
    }
    const time = Math.floor(seconds / 60) + ":" + String(seconds % 60).padStart(2, "0");
    qrLoginCountdown.textContent = (window.translateText?.("Expira en") || "Expira en") + " " + time;
  }

  async function adoptQrSession(session) {
    if (!qrVisible() || qrAdopting) return;
    stopQrTimers();
    if (interactiveLogin) {
      queuedQrApproval = session;
      qrLoginStatus.textContent = "Código aprobado. Cierra la ventana de Google para continuar con el teléfono.";
      return;
    }
    qrAdopting = interactiveLogin = true;
    googleButton.disabled = true;
    qrVisual("ready", "Listo. Entrando…");
    try {
      if (!await ensureFirebaseReady()) throw new Error("Firebase unavailable");
      if (!qrVisible()) return;
      const credential = firebase.auth.GoogleAuthProvider.credential(session.google_id_token);
      const result = await fbAuth.signInWithCredential(credential);
      await acceptFirebaseUser(result.user, true);
    } catch (error) {
      console.warn("[MusicBox] No se pudo entrar con el QR:", error.code || error.message);
      retryQr("No se pudo completar el inicio de sesión. Reintentando…");
    } finally {
      qrAdopting = interactiveLogin = false;
      googleButton.disabled = false;
    }
  }

  async function pollQr(ticket) {
    if (pollingTicket || qrTicket !== ticket || document.hidden || !qrVisible()) return;
    pollingTicket = ticket;
    try {
      const response = await sendQrTicket("poll", ticket);
      if (!response.ok) return;
      const reply = await response.json();
      if (qrTicket !== ticket || !qrVisible()) return;
      if (reply.state === "approved" && reply.session?.google_id_token) {
        await adoptQrSession(reply.session);
      } else if (reply.state === "expired" || reply.state === "denied") {
        stopQr(false);
        void startQr();
      }
    } catch (_) {
      // La petición tiene un límite y el código conserva su vencimiento.
    } finally {
      if (pollingTicket === ticket) pollingTicket = null;
    }
  }

  async function startQr() {
    if (!qrVisible() || document.hidden || qrAdopting || qrTicket || qrRequest) return;
    if (verificationMode && !fbAuth) return;
    if (!navigator.onLine) {
      retryQr("Sin conexión. El código aparecerá cuando vuelva la red.");
      return;
    }
    const request = new AbortController();
    qrRequest = request;
    qrVisual("loading", "", "Generando…");
    try {
      const signal = AbortSignal.any([request.signal, AbortSignal.timeout(8000)]);
      const response = await fetch(apiUrl("api/auth/link/start"), { method: "POST", signal });
      if (!response.ok) throw new Error("QR unavailable");
      const ticket = await response.json();
      if (!ticket.code || !ticket.poll_token) throw new Error("Incomplete QR");
      if (qrRequest !== request || !qrVisible()) {
        sendQrTicket("cancel", ticket).catch(() => {});
        return;
      }
      qrTicket = ticket;
      ticket.expiresAt = Date.now() + 1000 * Math.max(1, Number(ticket.expires_in) || 120);
      const imageUrl = ticket.qr || apiUrl("api/auth/link/qr/" + encodeURIComponent(ticket.code) + ".svg");
      qrLoginImage.onload = () => {
        if (qrTicket !== ticket) return;
        clearTimeout(qrImageTimer);
        qrImageTimer = null;
        qrFailures = 0;
        qrVisual("ready", "Esperando aprobación en el teléfono…");
        updateQrCountdown();
      };
      const retryImage = () => {
        if (qrTicket === ticket) retryQr("No se pudo mostrar el código. Reintentando…");
      };
      qrLoginImage.onerror = retryImage;
      qrImageTimer = setTimeout(retryImage, 8000);
      qrLoginImage.src = ticket.qr_svg
        ? "data:image/svg+xml;charset=utf-8," + encodeURIComponent(ticket.qr_svg) : imageUrl;
      qrLoginCode.textContent = ticket.code;
      qrClockTimer = setInterval(updateQrCountdown, 1000);
      qrPollTimer = setInterval(() => pollQr(ticket), 1500);
    } catch (_) {
      if (qrRequest === request) retryQr("No se pudo generar el código. Reintentando…");
    } finally {
      if (qrRequest === request) qrRequest = null;
    }
  }

  updateQrVisibility = () => {
    if (!qrVisible()) {
      stopQr(!qrAdopting);
      setQrOpen(false);
    } else if (!document.hidden && !qrRetryTimer) {
      updateQrCountdown();
      void startQr();
    }
  };
  qrLoginButton.onclick = () => { setQrOpen(true); updateQrVisibility(); };
  qrRefreshBtn.onclick = () => { qrFailures = 0; stopQr(true); updateQrVisibility(); };
  document.getElementById("qr-login-cancel").onclick = () => {
    setQrOpen(false);
    stopQr(true);
  };
  qrWideMedia.addEventListener("change", updateQrVisibility);
  document.addEventListener("visibilitychange", () => { if (!document.hidden) updateQrVisibility(); });
  window.addEventListener("online", () => {
    clearTimeout(qrRetryTimer);
    qrRetryTimer = null;
    updateQrVisibility();
  });
  updateQrVisibility();

  // Botón Continuar como Invitado
  document.getElementById("guest-login-btn").onclick = () => {
    if (interactiveLogin) return;
    const user = {
      name: "Invitado",
      email: "invitado@openmusicbox.duckdns.org",
      authenticated: false,
      signedInAt: Date.now()
    };
    state.user = user;
    localStorage.setItem("musicbox_user", JSON.stringify(user));
    loginOverlay.style.display = "none";
    checkAuthSession();
    showToast("Has ingresado como invitado");
  };

  document.getElementById("logout-button").onclick = () => signOutWeb(false);
}

async function signOutWeb(revoked) {
  if (!state.user || signingOut) return;
  signingOut = true;
  const user = state.user;
  try {
    if (state.user?.uid && cloudBase) {
      const [playlists, favorites] = await storage.readLibrary();
      const section = MusicBoxCore.section(playlists, favorites, cloudBase);
      localStorage.setItem('musicbox_cloud_local:' + user.uid, JSON.stringify(section));
    }
  } catch (error) {
    console.warn("[MusicBox] No se pudo guardar la copia local de la biblioteca:", error);
  }
  try {
    if (fbAuth && user.authenticated) {
      try {
        await fbAuth.signOut();
      } catch (e) {
        console.warn("SignOut error:", e);
      }
    }
    state.user = null;
    cloudBase = null;
    stopAccountWatch();
    for (const key of Object.keys(dirtyPreferences)) delete dirtyPreferences[key];
    revocationUnsubscribe?.(); revocationUnsubscribe = null;
    window.MusicBoxConnect?.stop(true);
    clearTimeout(cloudSaveTimer);
    clearTimeout(cloudRetryTimer);
    audio.pause();
    localStorage.removeItem("musicbox_user");
    // La sesión puede volver a abrirse aunque falle la persistencia del navegador.
    try {
      await applyCloudSection({playlists:{Favoritos:[]}});
      localStorage.removeItem('musicbox_library_owner');
    } catch (error) {
      console.warn("[MusicBox] No se pudo cerrar la biblioteca local:", error);
    }
    document.getElementById("settings-modal").style.display = "none";
    checkAuthSession();
    showToast(revoked ? "Tu sesión se cerró desde otro dispositivo." : "Sesión cerrada");
  } finally {
    signingOut = false;
  }
}

// Sincronización con Firestore (Paridad total con Desktop y Android)
async function applyCloudSection(sectionOrMerge) {
  applyingCloud = true;
  try {
    await new Promise((resolve, reject) => {
      const tx = storage.db.transaction(["favorites", "playlists"], "readwrite");
      const favorites = tx.objectStore("favorites");
      const playlists = tx.objectStore("playlists");
      tx.oncomplete = resolve;
      tx.onerror = tx.onabort = () => reject(tx.error);

      function replace(section) {
        if (!section) return;
        const online = section.onlineTracks || {};
        const all = section.playlists || {};
        favorites.clear();
        playlists.clear();
        const view = MusicBoxCore.playlistView(all.Favoritos || [], online, section.entryAddedAt?.Favoritos);
        for (const [position, item] of view.tracks.entries()) {
          favorites.put({ ...item, position, addedAt: view.entryAddedAt[MusicBoxCore.entryKey(item.id)] });
        }
        const order = section.playlistOrder || Object.keys(all);
        for (const [name, entries] of Object.entries(all)) {
          if (name === "Favoritos" || !Array.isArray(entries)) continue;
          const playlist = MusicBoxCore.playlistView(entries, online, section.entryAddedAt?.[name]);
          playlists.put({ id: name, name, ...playlist, cloudEntries: [...entries],
            description: section.descriptions?.[name] || '', pinned: (section.pinnedPlaylists || []).includes(name),
            autoDownload: (section.autoDownload || []).includes(name), order: order.indexOf(name) });
        }
      }

      if (typeof sectionOrMerge === "function") {
        // Lectura y sustitución comparten la transacción con las ediciones de la biblioteca.
        const playlistRows = playlists.getAll();
        const favoriteRows = favorites.getAll();
        favoriteRows.onsuccess = () => {
          try { replace(sectionOrMerge(playlistRows.result, favoriteRows.result)); }
          catch (error) { tx.abort(); reject(error); }
        };
      } else replace(sectionOrMerge);
    });
  } finally { applyingCloud = false; }
}

async function syncWithFirestore(uid, reportErrors=false) {
  await ensureFirebaseReady();
  if (!fbDb || !uid || state.user?.uid !== uid || signingOut) return;
  if (cloudSyncInFlight && cloudSyncInFlight.uid === uid) return cloudSyncInFlight.promise;
  const sessionStarted = state.user.signedInAt;
  if (cloudSaving || cloudSnapshotInProgress) {
    clearTimeout(cloudRetryTimer);
    cloudRetryTimer = setTimeout(() => void syncWithFirestore(uid), 1200);
    return;
  }
  stopAccountWatch();
  const run = (async () => {
    try {
      clearTimeout(cloudRetryTimer);
      const ref = fbDb.collection("users").doc(uid).collection("state").doc("musicbox");
      const snap = await ref.get({ source: "server" }).catch(() => ref.get());
      if (state.user?.uid !== uid || state.user.signedInAt !== sessionStarted || signingOut) return;
      const remote = snap.exists ? JSON.parse(snap.data().payload || '{}') : {};
      const section = remote.playlists || { playlists: { Favoritos: [] } };
      // Merge only a previously known copy of this account. A guest or another account is never uploaded.
      let incoming = section;
      const savedBase = localStorage.getItem('musicbox_cloud_base:' + uid);
      await applyCloudSection((playlists, favorites) => {
        if (state.user?.uid !== uid || state.user.signedInAt !== sessionStarted || signingOut) return null;
        if (savedBase) {
          const base = JSON.parse(savedBase);
          const savedLocal = localStorage.getItem('musicbox_cloud_local:' + uid);
          const local = localStorage.getItem('musicbox_library_owner') === uid
            ? MusicBoxCore.section(playlists, favorites, base) : savedLocal ? JSON.parse(savedLocal) : base;
          incoming = MusicBoxCore.merge(base, local, section);
        }
        return incoming;
      });
      if (state.user?.uid !== uid || state.user.signedInAt !== sessionStarted || signingOut) return;
      localStorage.setItem('musicbox_library_owner', uid);
      localStorage.setItem('musicbox_cloud_base:' + uid, JSON.stringify(section));
      localStorage.setItem('musicbox_cloud_local:' + uid, JSON.stringify(incoming));
      cloudBase = JSON.parse(JSON.stringify(section));
      lastCloudSyncAt = Date.now();
      await registerWebDevice(uid);
      if (state.user?.uid !== uid || state.user.signedInAt !== sessionStarted || signingOut) return;
      mergeAccountActivity(remote.activity);
      watchCloudAccount(uid);
      const prefs = remote.preferences || {};
      mergeWebStats(remote.clicks);
      for (const key of Object.keys(dirtyPreferences)) delete dirtyPreferences[key];
      Object.assign(dirtyPreferences, JSON.parse(localStorage.getItem('musicbox_pending_prefs:' + uid) || '{}'));
      applyAccountPreferences(prefs);
      applyArtworkPreferences({ ...prefs, ...dirtyPreferences });
      setDarkMode(dirtyPreferences.darkMode ?? prefs.darkMode ?? remote.darkMode ?? (state.theme === 'dark'), false);
      applyPrimaryColor(dirtyPreferences.accentColor || prefs.accentColor || prefs.primaryColor || state.accent, false);
      if (dirtyPreferences.language || prefs.language) { state.language = dirtyPreferences.language || prefs.language; localStorage.setItem('musicbox_lang', state.language); applyLanguage(); }
      const remoteFormat = String(dirtyPreferences.autoFormat || prefs.autoFormat || state.downloadFormat).toLowerCase();
      if (['mp3','mp4'].includes(remoteFormat)) state.downloadFormat=remoteFormat;
      const qualityKey=state.downloadFormat==='mp3'?'quality_mp3':'quality_mp4';
      const quality=Number.parseInt(dirtyPreferences[qualityKey] || prefs[qualityKey] || state.downloadQuality,10);
      const allowed=state.downloadFormat==='mp3'?[128,192,256,320]:[360,480,720,1080];
      state.downloadQuality=allowed.includes(quality)?quality:(state.downloadFormat==='mp3'?192:720);
      localStorage.setItem('musicbox_download_format',state.downloadFormat);localStorage.setItem('musicbox_download_quality',state.downloadQuality);
      window.scheduleSidebarPlaylistsRefresh?.();
      if (state.activeView === 'library') {
        if (activePlaylist && !activePlaylist.kind) {
          const updated = (await libraryData()).playlists.find(row => row.id === activePlaylist.id);
          if (updated) await loadPlaylistView(updated);
          else await loadLibraryView('playlists');
        } else {
          await loadLibraryView(libraryFilter);
        }
      }
      if (!window.__musicboxInitialSyncToasted) {
        window.__musicboxInitialSyncToasted = true;
        showToast("Biblioteca sincronizada con tu cuenta");
      }
      if (!verificationMode) runAutoDownloads();
      if (!MusicBoxCore.equal(incoming, section) || Object.keys(dirtyPreferences).length) scheduleCloudSave();
    } catch (err) {
      if (state.user?.uid !== uid || state.user.signedInAt !== sessionStarted || signingOut) return;
      showToast("No se pudo sincronizar. Tus cambios se conservan en este navegador.",{kind:'error',retry:()=>syncWithFirestore(uid,true)});
      console.warn("[MusicBox] No se pudo leer la biblioteca", err.code || err.message);
      clearTimeout(cloudRetryTimer);
      cloudRetryTimer = setTimeout(() => { if (state.user?.uid === uid && navigator.onLine) syncWithFirestore(uid); }, 10000);
      if(reportErrors)throw err;
    } finally {
      if (cloudSyncInFlight?.uid === uid) cloudSyncInFlight = null;
    }
  })();
  cloudSyncInFlight = { uid, promise: run };
  return run;
}

async function registerWebDevice(uid) {
  const sessionStarted = state.user?.signedInAt;
  const ref = fbDb.collection('users').doc(uid).collection('state').doc('musicbox');
  await fbDb.runTransaction(async transaction => {
    const snap = await transaction.get(ref);
    if (state.user?.uid !== uid) return;
    const remote = snap.exists ? JSON.parse(snap.data().payload || '{}') : {};
    const payload = { ...remote, devices: { ...remote.devices, [webDeviceId]: {name:'MusicBox Web',platform:'Web',lastSeen:Date.now()} } };
    transaction.set(ref,{payload:JSON.stringify(payload)},{merge:true});
  });
  if (signingOut || state.user?.uid !== uid || state.user.signedInAt !== sessionStarted) return;
  revocationUnsubscribe?.();
  revocationUnsubscribe = fbDb.collection('users').doc(uid).collection('state').doc('revocations').onSnapshot(snapshot => {
    if (state.user?.uid === uid && state.user.signedInAt === sessionStarted
        && Number(snapshot.data()?.['d_' + webDeviceId] || 0) > sessionStarted) {
      void signOutWeb(true);
    }
  }, () => showToast('No se pudo comprobar el estado de la sesión. Revisa tu conexión.'));
  window.MusicBoxConnect?.start(uid);
}

async function pushStateToFirestore() {
  if (!fbDb || !cloudBase || !state.user?.authenticated || !state.user.uid || signingOut) return;
  if (cloudSyncInFlight || cloudSnapshotInProgress) { scheduleCloudSave(); return; }
  if (cloudSaving) { cloudSaveAgain = true; return; }
  cloudSaving = true;
  const uid = state.user.uid;
  const sessionStarted = state.user.signedInAt;
  const base = JSON.parse(JSON.stringify(cloudBase));
  const preferences = { ...dirtyPreferences };
  try {
    const [playlists, favorites] = await storage.readLibrary();
    if (state.user?.uid !== uid || state.user.signedInAt !== sessionStarted || signingOut) return;
    const local = MusicBoxCore.section(playlists, favorites, base);
    localStorage.setItem('musicbox_cloud_local:' + uid, JSON.stringify(local));
    const ref = fbDb.collection('users').doc(uid).collection('state').doc('musicbox');
    const synced = await fbDb.runTransaction(async transaction => {
      const snap = await transaction.get(ref);
      if (state.user?.uid !== uid || state.user.signedInAt !== sessionStarted || signingOut) throw new Error('Session changed');
      const remote = snap.exists ? JSON.parse(snap.data().payload || '{}') : {};
      const merged = MusicBoxCore.merge(base, local, remote.playlists || {});
      const payload = { ...remote, schema: 1, playlists: merged, favorites: merged.playlists?.Favoritos || [],
        clicks: MusicBoxCore.mergeStats(remote.clicks || {},getWebStats()),
        activity: MusicBoxCore.mergeActivity(remote.activity,accountActivity()),
        devices: { ...remote.devices, [webDeviceId]: {name:'MusicBox Web',platform:'Web',lastSeen:Date.now()} },
        preferences: { ...remote.preferences, ...preferences } };
      if ('darkMode' in preferences) payload.darkMode = preferences.darkMode;
      transaction.set(ref, { payload: JSON.stringify(payload) }, { merge: true });
      return {playlists:merged,activity:payload.activity,preferences:payload.preferences};
    });
    if (state.user?.uid === uid && state.user.signedInAt === sessionStarted && !signingOut) {
      mergeAccountActivity(synced.activity);applyAccountPreferences(synced.preferences);
      const syncedSection=synced.playlists;
      let reconciled, changed = false;
      await applyCloudSection((lists, favorites) => {
        if (state.user?.uid !== uid || state.user.signedInAt !== sessionStarted || signingOut) return null;
        const current = MusicBoxCore.section(lists, favorites, base);
        reconciled = MusicBoxCore.merge(local, current, syncedSection);
        changed = !MusicBoxCore.equal(current, reconciled);
        return changed ? reconciled : null;
      });
      if (state.user?.uid !== uid || state.user.signedInAt !== sessionStarted || signingOut) return;
      cloudBase = syncedSection;
      lastCloudSyncAt = Date.now();
      localStorage.setItem('musicbox_cloud_base:' + uid, JSON.stringify(syncedSection));
      localStorage.setItem('musicbox_cloud_local:' + uid, JSON.stringify(reconciled));
      for (const [key, value] of Object.entries(preferences)) if (dirtyPreferences[key] === value) delete dirtyPreferences[key];
      localStorage.setItem('musicbox_pending_prefs:' + uid, JSON.stringify(dirtyPreferences));
      if (!MusicBoxCore.equal(reconciled, syncedSection)) cloudSaveAgain = true;
      if (changed) await refreshCloudLibraryView();
    }
  } catch (err) {
    if (state.user?.uid !== uid || state.user.signedInAt !== sessionStarted || signingOut) return;
    showToast('No se pudieron guardar los cambios en la nube. Tu copia local se conserva.',{kind:'error',retry:pushStateToFirestore});
    clearTimeout(cloudRetryTimer);
    cloudRetryTimer = setTimeout(() => { if (state.user?.authenticated && navigator.onLine) pushStateToFirestore(); }, 8000);
  }
  finally {
    cloudSaving = false;
    if (cloudSaveAgain) { cloudSaveAgain = false; scheduleCloudSave(); }
    else window.__drainPendingCloudSnapshot?.();
  }
}

// ==========================================================================
// BrandMark Canvas: Onda Sonora Cian Animada (Desktop Main.qml:127-130)
// ==========================================================================
let brandPhase = 0;
let brandIsHovered = false;
let brandIsAnimated = false;
let brandAnimId = null;

function initBrandMarkCanvas(canvasId, markId) {
  const canvas = document.getElementById(canvasId);
  if (!canvas) return;
  const ctx = canvas.getContext("2d");

  const brandMarkEl = document.getElementById(markId);
  if (brandMarkEl) {
    brandMarkEl.addEventListener("mouseenter", () => {
      brandIsHovered = true;
      startBrandAnimation();
    });
    brandMarkEl.addEventListener("mouseleave", () => {
      brandIsHovered = false;
      stopBrandAnimation();
    });
  }

  drawBrandWave(ctx, 0, false);
}

function setBrandMarkAnimated(animated) {
  brandIsAnimated = animated;
  // En escritorio el logo del panel lateral solo anima su onda al pasar el cursor, sin brillo fijo.
  if (brandIsHovered) {
    startBrandAnimation();
  } else {
    stopBrandAnimation();
  }
}

function startBrandAnimation() {
  if (brandAnimId) return;

  function loop() {
    brandPhase = (brandPhase + 0.012) % 1;
    const canvas1 = document.getElementById("brand-canvas");
    const canvas2 = document.getElementById("login-brand-canvas");
    if (canvas1) drawBrandWave(canvas1.getContext("2d"), brandPhase, true);
    if (canvas2) drawBrandWave(canvas2.getContext("2d"), brandPhase, true);
    brandAnimId = requestAnimationFrame(loop);
  }
  brandAnimId = requestAnimationFrame(loop);
}

function stopBrandAnimation() {
  if (brandAnimId) {
    cancelAnimationFrame(brandAnimId);
    brandAnimId = null;
  }
  const canvas1 = document.getElementById("brand-canvas");
  const canvas2 = document.getElementById("login-brand-canvas");
  if (canvas1) drawBrandWave(canvas1.getContext("2d"), 0, false);
  if (canvas2) drawBrandWave(canvas2.getContext("2d"), 0, false);
}

function drawBrandWave(ctx, phase, live) {
  const w = ctx.canvas.width;
  const h = ctx.canvas.height;
  ctx.clearRect(0, 0, w, h);

  const raw = [
    [18, 238], [32, 245], [43, 238], [56, 192], [67, 190],
    [83, 282], [94, 295], [120, 122], [130, 128], [148, 361],
    [158, 364], [177, 244], [187, 242], [201, 302], [220, 312]
  ];

  const s = Math.min(w / 446, h / 488);
  const ox = (w - 446 * s) / 2;
  const oy = (h - 488 * s) / 2;

  const pts = [];
  for (let i = 0; i < raw.length; i++) {
    const t = i / (raw.length - 1);
    const motion = live
      ? Math.sin(phase * Math.PI * 2 - (raw[i][0] / 446) * Math.PI * 4) * Math.sin(t * Math.PI)
      : 0;
    pts.push([ox + raw[i][0] * s, oy + (raw[i][1] + 16 * motion) * s]);
  }

  ctx.beginPath();
  ctx.moveTo(pts[0][0], pts[0][1]);
  for (let j = 1; j < pts.length - 1; j++) {
    const mx = (pts[j][0] + pts[j + 1][0]) / 2;
    const my = (pts[j][1] + pts[j + 1][1]) / 2;
    ctx.quadraticCurveTo(pts[j][0], pts[j][1], mx, my);
  }
  ctx.lineTo(pts[pts.length - 1][0], pts[pts.length - 1][1]);

  const palette = getComputedStyle(document.documentElement);
  ctx.strokeStyle = palette.getPropertyValue("--cyan").trim();
  ctx.lineWidth = Math.max(2, 9 * s);
  ctx.lineCap = "round";
  ctx.lineJoin = "round";
  ctx.shadowColor = palette.getPropertyValue("--accent").trim();
  ctx.shadowBlur = 8 * s * 2;
  ctx.stroke();
}

// ==========================================================================
// Dock de Video y Listeners de Audio
// ==========================================================================
function setupVideoDock() {
  document.getElementById('player-video-surface').append(audio);
  document.getElementById("video-toggle-btn").onclick = () => setInlineVideo(!state.videoDockOpen);
}

function paintInlineVideo(open) {
  state.videoDockOpen = open;
  document.getElementById("video-dock").classList.toggle("dock-hidden", !open);
  document.getElementById("video-toggle-btn").classList.toggle("active", open);
  document.body.classList.toggle("video-open", open);
  if (audio.isYouTube) audio.classList.toggle("yt-media-hidden", !open);
  else audio.style.display = open ? "block" : "none";
}

function restoreMediaPosition(position, playing) {
  audio.addEventListener("loadedmetadata", () => {
    audio.currentTime = Math.min(position, audio.duration || position);
    if (playing) audio.play().catch(() => showToast("Pulsa Reproducir para continuar."));
  }, { once: true, signal: mediaModeChange.signal });
}

let mediaModeChange = new AbortController();
// Como videoAvailable en escritorio: true = la canción tiene clip de vídeo, false = solo existe la pista con portada fija.
const videoClips = new Map();
const probingClips = new Map();
function probeVideoClip(id) {
  if (!/^[A-Za-z0-9_-]{11}$/.test(id || "") || !navigator.onLine) return Promise.resolve(undefined);
  if (videoClips.has(id)) return Promise.resolve(videoClips.get(id));
  if (probingClips.has(id)) return probingClips.get(id);
  // Con el servidor bloqueado por YouTube, el clip lo muestra el reproductor de YouTube: basta saber si existe.
  const askYouTube = () => fetch(apiUrl("api/video-source/" + id)).then(response => response.ok ? response.json() : {})
    .then(({ id: clip }) => videoClips.set(id, !!clip || (state.currentTrack?.id === id && state.currentTrack.kind === "video")));
  // Pedir 2 bytes comprueba el clip y además deja preparado el flujo en el servidor para cambiar a MP4 sin esperar.
  const probe = (serverStreamBlocked() ? askYouTube() : fetch(apiUrl("api/stream/" + id + "?video=1"), { headers: { Range: "bytes=0-1" } })
    .then(async (response) => {
      response.body?.cancel?.().catch(() => {});
      if (response.status === 404) videoClips.set(id, false);
      else if (response.ok) videoClips.set(id, true);
      else if (response.status === 503) return askYouTube();
    }))
    .catch(() => {})
    .then(() => {
      probingClips.delete(id);
      document.dispatchEvent(new CustomEvent("musicbox:video-clip", { detail: { id } }));
      return videoClips.get(id);
    });
  probingClips.set(id, probe);
  return probe;
}

function setInlineVideo(open) {
  if (!state.currentTrack || state.videoDockOpen === open) return;
  if (open && videoClips.get(state.currentTrack.id) === false) {
    showToast("Esta canción no tiene vídeo.");
    return;
  }
  mediaModeChange.abort();
  mediaModeChange = new AbortController();
  if (open) {
    if (!trackHasLocalVideo && !audio.videoWidth && !navigator.onLine) {
      showToast("Necesitas conexión para ver el vídeo.");
      return;
    }
    document.body.classList.add("player-expanded");
    if (trackHasLocalVideo) {
      paintInlineVideo(true);
      return;
    }
    if (audio.isYouTube) {
      paintInlineVideo(true);
      audio.setVideoVisible(true);
      return;
    }
    const id = state.currentTrack.id;
    if (!/^[A-Za-z0-9_-]{11}$/.test(id)) return;
    const position = audio.currentTime || 0;
    const playing = !audio.paused || (!audio.hasAttribute("src") && wantsPlayback);
    cancelWebFade();
    inlineVideoRestore = { src: audio.getAttribute("src") || apiUrl("api/stream/" + id), position, playing, videoReady: false };
    paintInlineVideo(true);
    restoreMediaPosition(position, playing);
    audio.addEventListener("loadeddata", () => {
      if (audio.videoWidth > 0) { inlineVideoRestore.videoReady = true; videoClips.set(id, true); }
      else {
        videoClips.set(id, false);
        setInlineVideo(false);
        showToast("Esta canción no tiene vídeo.");
        document.dispatchEvent(new CustomEvent("musicbox:video-clip", { detail: { id } }));
      }
    }, { once: true, signal: mediaModeChange.signal });
    audio.src = apiUrl("api/stream/" + id + "?video=1");
    audio.load();
    return;
  }

  const previous = inlineVideoRestore;
  inlineVideoRestore = null;
  if (audio.isYouTube) { paintInlineVideo(false); audio.setVideoVisible(false); return; }
  if (!previous) { paintInlineVideo(false); return; }
  const position = previous.videoReady ? audio.currentTime : previous.position;
  const playing = previous.videoReady ? !audio.paused : previous.playing;
  audio.pause();
  paintInlineVideo(false);
  wantsPlayback = playing;
  restoreMediaPosition(position, playing);
  audio.src = previous.src;
  audio.load();
}

function setupAudioListeners() {
  audio.__musicboxListeners = true;
  audio.volume = state.volume;

  const setLoading = loading => {
    document.body.classList.toggle('playback-loading', loading);
    document.getElementById('play-pause-btn')?.setAttribute('aria-busy', String(loading));
  };
  for (const event of ['loadstart', 'waiting', 'seeking']) audio.addEventListener(event, e => {
    if (e.currentTarget === audio) setLoading(!!state.currentTrack && (wantsPlayback || state.videoDockOpen));
  });
  for (const event of ['loadeddata', 'canplay', 'playing', 'seeked', 'pause', 'error', 'ended', 'emptied']) audio.addEventListener(event, e => {
    if (e.currentTarget === audio) setLoading(false);
  });

  audio.addEventListener("playing", event => {
    if (event.currentTarget !== audio) return;
    consecutivePlaybackErrors = 0;
    state.isPlaying = true;
    updatePlayPauseButton();
    setBrandMarkAnimated(true);
    if ("mediaSession" in navigator) navigator.mediaSession.playbackState = "playing";
    if (state.currentTrack && !trackHasLocalVideo && !state.videoDockOpen) probeVideoClip(state.currentTrack.id);
    window.MusicBoxConnect?.claimLocalPlayback();
    window.MusicBoxConnect?.schedulePublish(120);
  });

  audio.addEventListener("waiting", event => {
    if (event.currentTarget === audio) listeningClock.previous = null;
  });
  audio.addEventListener("pause", event => {
    if (event.currentTarget !== audio) return;
    // Audio may be paused by a headset while animation frames are suspended in a background tab.
    if (typeof cancelWebFade === 'function') cancelWebFade();
    state.isPlaying = false;
    updatePlayPauseButton();
    setBrandMarkAnimated(false);
    if ("mediaSession" in navigator) navigator.mediaSession.playbackState = "paused";
    window.MusicBoxConnect?.schedulePublish(120);
  });

  audio.addEventListener("ended", event => {
    if (event.currentTarget !== audio) return;
    handleTrackEnded();
  });
  audio.addEventListener('error', async event => {
    if (event.currentTarget !== audio) return;
    if (inlineVideoRestore && !audio.isYouTube && navigator.onLine) {
      // El servidor no pudo dar el clip: el reproductor de YouTube lo muestra desde el mismo segundo.
      const previous = inlineVideoRestore;
      inlineVideoRestore = null;
      if (playWithYouTube(previous.videoReady ? audio.currentTime : previous.position,
                          previous.videoReady ? !audio.paused : previous.playing)) return;
      inlineVideoRestore = previous;
    }
    if (inlineVideoRestore) {
      const id = state.currentTrack?.id;
      setInlineVideo(false);
      if (id) videoClips.delete(id);
      probeVideoClip(id).then((found) => showToast(found === false
        ? "Esta canción no tiene vídeo. Volvimos al audio."
        : "No se pudo cargar el vídeo. Volvimos al audio."));
      return;
    }
    cancelWebFade();
    state.isPlaying = false;
    updatePlayPauseButton();
    const source = audio.getAttribute("src");
    if (!streamRetried && !audio.isYouTube && !state.isOfflinePlayback && source && navigator.onLine && wantsPlayback) {
      streamRetried = true;
      const generation = playbackGeneration;
      const engine = audio;
      let blocked = serverStreamBlocked();
      if (!blocked) {
        try {
          const health = await fetch(apiUrl("api/health"), { signal: AbortSignal.timeout(700) });
          if (health.ok) blocked = Boolean((await health.json()).stream_blocked);
        } catch (_) {
          // Si el estado del proveedor es desconocido, se conserva el reintento de audio.
        }
      }
      if (audio !== engine || generation !== playbackGeneration || !wantsPlayback) return;
      if (blocked && playWithYouTube(audio.currentTime || 0, true)) return;
      mediaModeChange.abort();
      mediaModeChange = new AbortController();
      const position = audio.currentTime || 0;
      restoreMediaPosition(position, true);
      const retry = new URL(source, location.href);
      retry.searchParams.set("retry", "1");
      audio.src = retry.href;
      audio.load();
      return;
    }
    // El reintento también falló (p. ej. YouTube bloquea la IP del servidor): se sigue con el reproductor de YouTube.
    if (!audio.isYouTube && !state.isOfflinePlayback && source && navigator.onLine
        && playWithYouTube(audio.currentTime || 0, wantsPlayback)) return;
    if (wantsPlayback && navigator.onLine && state.queue.length > 1 && consecutivePlaybackErrors < 3) {
      consecutivePlaybackErrors++;
      showToast(audio.error?.permanent
        ? "Esta canción ya no está disponible en YouTube (privada o eliminada). Pasando a la siguiente..."
        : "Canción no disponible, pasando a la siguiente...");
      setTimeout(() => { if (wantsPlayback) playNext(); }, 350);
      return;
    }
    showToast(navigator.onLine ? "No se pudo abrir el audio. Pulsa Reproducir para reintentar o Siguiente para continuar."
      : "Sin conexión. Las canciones descargadas siguen disponibles.",{kind:'error',retry:()=>{consecutivePlaybackErrors=0;playTrack(state.currentTrack,true);}});
  });
}

function startSyncLoop() {
  if (syncInterval) clearInterval(syncInterval);
  syncInterval = setInterval(() => {
    if (window.MusicBoxConnect?.isControllingRemote()) return;
    const timeline = outgoingAudio || audio;
    const current = window.musicboxSession?.pendingPosition?.() ?? (timeline.currentTime || 0);
    const duration = Number.isFinite(timeline.duration) ? timeline.duration : state.currentTrack?.duration || 0;

    if (state.currentTrack) {
      const sample=listeningClock.sample(playbackGeneration,audio.currentTime*1000,state.isPlaying&&audio.readyState>=3,performance.now());
      if (sample.millis) recordWebStats(state.currentTrack,sample.millis);
      if (sample.qualified) recordPlayback();
    }
    updateProgress(current, duration);
    updateActiveLyric(current * 1000);
  }, 250);
}

function setupMediaSession() {
  if (!("mediaSession" in navigator)) return;

  navigator.mediaSession.setActionHandler("play", () => { if (!state.isPlaying) togglePlayPause(); });
  navigator.mediaSession.setActionHandler("pause", () => { if (state.isPlaying) togglePlayPause(); });
  navigator.mediaSession.setActionHandler("previoustrack", () => playPrevious());
  navigator.mediaSession.setActionHandler("nexttrack", () => playNext());
  navigator.mediaSession.setActionHandler("seekto", (details) => {
    if (details.seekTime !== null && isFinite(details.seekTime)) {
      seekTo(details.seekTime);
    }
  });
}

function updateMediaSessionMetadata(track) {
  if (!("mediaSession" in navigator) || !track) return;
  navigator.mediaSession.metadata = new MediaMetadata({
    title: track.title,
    artist: track.artist,
    album: track.album || "MusicBox",
    artwork: [
      { src: track.thumbnail, sizes: "192x192", type: "image/jpeg" },
      { src: track.thumbnail, sizes: "512x512", type: "image/jpeg" }
    ]
  });
}

// ==========================================================================
// Reproducción mediante el motor multimedia del navegador
// ==========================================================================
async function playTrack(track, fromQueue = false, forceLocal = false) {
  if (!track?.id) return;
  if (forceLocal !== true && window.MusicBoxConnect?.isControllingRemote()) {
    if (window.MusicBoxConnect.handleRemotePlayTrack(track)) return;
  }
  window.MusicBoxConnect?.claimLocalPlayback();
  const generation = ++playbackGeneration;
  mediaModeChange.abort();
  mediaModeChange = new AbortController();
  inlineVideoRestore = null;
  trackHasLocalVideo = false;
  streamRetried = false;
  wantsPlayback = true;
  paintInlineVideo(false);
  listeningClock.reset();
  audio.pause();
  audio.removeAttribute("src");
  audio.load();
  state.isPlaying = false;
  state.isOfflinePlayback = false;
  updatePlayPauseButton();
  showOfflineIndicator(false);
  if (currentBlobUrl) { URL.revokeObjectURL(currentBlobUrl); currentBlobUrl = null; }

  state.currentTrack = track;
  if (!fromQueue) {
    const existingIdx = state.queue.findIndex(t => t.id === track.id);
    if (existingIdx !== -1) state.queueIndex = existingIdx;
    else { state.queue.unshift(track); state.queueIndex = 0; }
  }

  updatePlayerBarUI(track);
  updateMediaSessionMetadata(track);
  renderQueue();
  const offlineTrack = await storage.getOfflineTrack(track.id);
  if (generation !== playbackGeneration) return;
  const blob = offlineTrack?.audioBlob;
  if (!blob && (!navigator.onLine || !/^[A-Za-z0-9_-]{11}$/.test(track.id))) {
    showToast(navigator.onLine ? "Este archivo está guardado en otro dispositivo." : "Sin conexión. Las canciones descargadas siguen disponibles.");
    return;
  }

  state.isOfflinePlayback = !!blob;
  trackHasLocalVideo = blob?.type.startsWith("video/") || false;
  showOfflineIndicator(!!blob);
  currentBlobUrl = blob ? URL.createObjectURL(blob) : null;
  useEngine(!blob && serverStreamBlocked());
  if (audio.isYouTube) audio.setVideoVisible(false);
  audio.src = currentBlobUrl || (audio.isYouTube ? "yt:" + track.id : apiUrl("api/stream/" + track.id));
  audio.volume = state.isMuted ? 0 : state.volume;
  audio.play().catch(error => {
    if (generation === playbackGeneration && error.name === "NotAllowedError") showToast("Pulsa Reproducir para iniciar el audio.");
  });
  window.musicboxSession?.warmNextInQueue?.();
  if (offlineTrack?.lyrics) {
    state.lyrics = offlineTrack.lyrics.lines || [];
    renderLyrics(offlineTrack.lyrics);
  } else loadLyrics(track);
  checkAutoplayQueue(track.id, generation);
  highlightPlayingTracks();
}

function togglePlayPause(forceLocal = false) {
  const localOnly = forceLocal === true;
  if (!localOnly && window.MusicBoxConnect?.handleRemoteTogglePlay()) return;
  const track = state.currentTrack || state.queue[0];
  if (!track) return;
  if (!audio.getAttribute("src") || audio.error) { playTrack(track, false, localOnly); return; }
  wantsPlayback = audio.paused;
  if (wantsPlayback) audio.play().catch(() => {});
  else audio.pause();
}

/**
 * Deslizador arrastrable (progreso y volumen): punteros con captura, así funciona igual con ratón, dedo y lápiz,
 * y sigue respondiendo aunque el cursor salga de la barra. onInput(fracción) en cada movimiento; onCommit(fracción|null) al soltar.
 */
function bindDragSlider(wrap, { step, onInput, onCommit }) {
  let pointerId = null;
  const fractionOf = (event) => {
    const rect = wrap.getBoundingClientRect();
    return rect.width > 0 ? Math.max(0, Math.min(1, (event.clientX - rect.left) / rect.width)) : 0;
  };
  wrap.addEventListener("pointerdown", (event) => {
    if (pointerId !== null || (event.pointerType === "mouse" && event.button !== 0)) return;
    pointerId = event.pointerId;
    try { wrap.setPointerCapture(pointerId); } catch {}
    wrap.classList.add("dragging");
    event.preventDefault();
    wrap.focus({ preventScroll: true });
    onInput?.(fractionOf(event));
  });
  wrap.addEventListener("pointermove", (event) => {
    if (event.pointerId === pointerId) onInput?.(fractionOf(event));
  });
  const finish = (event, commit) => {
    if (event.pointerId !== pointerId) return;
    pointerId = null;
    wrap.classList.remove("dragging");
    try { wrap.releasePointerCapture(event.pointerId); } catch {}
    onCommit?.(commit ? fractionOf(event) : null);
  };
  wrap.addEventListener("pointerup", (event) => finish(event, true));
  wrap.addEventListener("pointercancel", (event) => finish(event, false));
  wrap.addEventListener("lostpointercapture", (event) => finish(event, false));
  wrap.addEventListener("keydown", (event) => {
    if (!["ArrowLeft", "ArrowDown", "ArrowRight", "ArrowUp", "Home", "End"].includes(event.key)) return;
    event.preventDefault();
    const max = Number(wrap.getAttribute("aria-valuemax"));
    if (!(max > 0)) return;
    const value = Number(wrap.getAttribute("aria-valuenow"));
    const change = ["ArrowLeft", "ArrowDown"].includes(event.key) ? -step : step;
    const target = event.key === "Home" ? 0 : event.key === "End" ? max : value + change;
    onCommit(Math.max(0, Math.min(1, target / max)));
  });
}

function updateVolumeUI(volume, muted) {
  const percent = muted ? 0 : volume * 100;
  const slider = document.getElementById("volume-wrap");
  const fill = document.getElementById("volume-fill");
  const icon = document.getElementById("volume-icon");
  const iconPath = muted || percent === 0 ? "icons/volume_muted.svg" : "icons/volume.svg";
  if (fill.style.width !== `${percent}%`) fill.style.width = `${percent}%`;
  const value = String(Math.round(percent));
  if (slider.getAttribute("aria-valuenow") !== value) slider.setAttribute("aria-valuenow", value);
  if (icon.getAttribute("src") !== iconPath) icon.setAttribute("src", iconPath);
}

function seekTo(seconds, forceLocal = false) {
  if (forceLocal !== true && window.MusicBoxConnect?.handleRemoteSeek(seconds)) return;
  if (audio.hasAttribute("src") && Number.isFinite(seconds)) {
    audio.currentTime = seconds;
    window.MusicBoxConnect?.schedulePublish(180);
  }
}

function shuffleArrayInPlace(arr) {
  for (let i = arr.length - 1; i > 0; i--) {
    const j = Math.floor(Math.random() * (i + 1));
    [arr[i], arr[j]] = [arr[j], arr[i]];
  }
  return arr;
}

function shuffleQueuePreservingCurrent() {
  if (!state.queue.length) return;
  if (!state.queueOriginal.length) state.queueOriginal = [...state.queue];
  const curIdx = (state.queueIndex >= 0 && state.queueIndex < state.queue.length) ? state.queueIndex : 0;
  const current = state.queue[curIdx];
  const rest = state.queue.filter((_, idx) => idx !== curIdx);
  shuffleArrayInPlace(rest);
  state.queue = current ? [current, ...rest] : rest;
  state.queueIndex = current ? 0 : -1;
}

function restoreOriginalQueueOrder() {
  if (!state.queueOriginal.length) return;
  const currentId = state.currentTrack?.id || state.queue[state.queueIndex]?.id || null;
  const byId = new Map();
  for (const row of state.queue) {
    if (!byId.has(row.id)) byId.set(row.id, row);
  }
  const ordered = [];
  const seen = new Set();
  for (const row of state.queueOriginal) {
    if (byId.has(row.id) && !seen.has(row.id)) {
      ordered.push(byId.get(row.id));
      seen.add(row.id);
    }
  }
  for (const row of state.queue) {
    if (!seen.has(row.id)) {
      ordered.push(row);
      seen.add(row.id);
    }
  }
  state.queue = ordered;
  state.queueOriginal = [];
  const nextIdx = currentId ? state.queue.findIndex((t) => t.id === currentId) : -1;
  state.queueIndex = nextIdx >= 0 ? nextIdx : (state.queue.length ? 0 : -1);
}

function setPlaybackQueue(tracks, startIndex = 0, { forceShuffle = false, respectShuffle = true } = {}) {
  const list = Array.isArray(tracks) ? [...tracks] : [];
  state.queue = list;
  state.queueOriginal = [];
  if (!list.length) {
    state.queueIndex = -1;
    return null;
  }
  const clamped = Math.max(0, Math.min(startIndex, list.length - 1));
  state.queueIndex = clamped;
  if (forceShuffle) {
    state.isShuffle = true;
    document.getElementById("shuffle-btn")?.classList.add("active");
  }
  if ((forceShuffle || (respectShuffle && state.isShuffle)) && state.queue.length > 1) {
    shuffleQueuePreservingCurrent();
  }
  return state.queue[state.queueIndex] || null;
}

function applyShuffleState(enabled, { silent = false } = {}) {
  const next = !!enabled;
  state.isShuffle = next;
  document.getElementById("shuffle-btn")?.classList.toggle("active", state.isShuffle);
  if (state.queue.length > 1) {
    if (state.isShuffle) shuffleQueuePreservingCurrent();
    else restoreOriginalQueueOrder();
  } else if (!state.isShuffle) {
    state.queueOriginal = [];
  }
  renderQueue();
  if (!silent) showToast(state.isShuffle ? "Aleatorio activado" : "Aleatorio desactivado");
}

function applyRepeatMode(mode, { silent = false } = {}) {
  const normalized = mode === "one" || mode === "all" ? mode : "off";
  state.repeatMode = normalized;
  const repeatBtn = document.getElementById("repeat-btn");
  const repeatIcon = document.getElementById("repeat-icon");
  if (repeatBtn) {
    repeatBtn.classList.toggle("active", normalized !== "off");
    repeatBtn.classList.toggle("repeat-one", normalized === "one");
  }
  if (repeatIcon) {
    repeatIcon.src = normalized === "one" ? "icons/repeat_one.svg" : "icons/repeat.svg";
  }
  renderSideQueue();
  if (!silent) {
    showToast(
      normalized === "all" ? "Repetir toda la cola"
        : normalized === "one" ? "Repetir esta canción"
          : "Repetición desactivada"
    );
  }
}

function computeUpcomingEntries(queue, queueIndex, repeatMode, limit = 30) {
  if (!Array.isArray(queue) || !queue.length) return [];
  const entries = [];
  const curIdx = (queueIndex >= 0 && queueIndex < queue.length) ? queueIndex : -1;
  if (repeatMode === "one") {
    if (curIdx >= 0) entries.push({ track: queue[curIdx], index: curIdx, repeating: true });
    for (let i = curIdx + 1; i < queue.length && entries.length < limit; i++) {
      entries.push({ track: queue[i], index: i, repeating: false });
    }
    return entries;
  }
  for (let i = curIdx + 1; i < queue.length && entries.length < limit; i++) {
    entries.push({ track: queue[i], index: i, repeating: false });
  }
  if (repeatMode === "all" && entries.length < limit) {
    const wrapEnd = curIdx >= 0 ? curIdx : 0;
    for (let i = 0; i < wrapEnd && entries.length < limit; i++) {
      entries.push({ track: queue[i], index: i, repeating: false });
    }
    if (entries.length === 0 && curIdx >= 0) {
      entries.push({ track: queue[curIdx], index: curIdx, repeating: true });
    }
  }
  return entries;
}

window.setPlaybackQueue = setPlaybackQueue;
window.applyShuffleState = applyShuffleState;
window.applyRepeatMode = applyRepeatMode;
window.computeUpcomingEntries = computeUpcomingEntries;

function playNext(forceLocal = false) {
  const localOnly = forceLocal === true;
  if (!localOnly && window.MusicBoxConnect?.handleRemoteNext()) return;
  if (state.queue.length === 0) return;
  if (state.queueIndex + 1 < state.queue.length) {
    state.queueIndex++;
    playTrack(state.queue[state.queueIndex], true, localOnly);
  } else if (state.repeatMode === "all") {
    if (state.isShuffle && state.queue.length > 1) {
      const lastId = state.queue[state.queueIndex]?.id;
      shuffleArrayInPlace(state.queue);
      if (state.queue[0]?.id === lastId) {
        const swapIdx = 1 + Math.floor(Math.random() * (state.queue.length - 1));
        [state.queue[0], state.queue[swapIdx]] = [state.queue[swapIdx], state.queue[0]];
      }
      renderQueue();
    }
    state.queueIndex = 0;
    playTrack(state.queue[0], true, localOnly);
  } else {
    state.isPlaying = false;
    updatePlayPauseButton();
    setBrandMarkAnimated(false);
  }
}

function playPrevious(forceLocal = false) {
  const localOnly = forceLocal === true;
  if (!localOnly && window.MusicBoxConnect?.handleRemotePrev()) return;
  const current = audio.currentTime || 0;
  if (current > 3) {
    seekTo(0, localOnly);
    return;
  }
  if (state.queueIndex > 0) {
    state.queueIndex--;
    playTrack(state.queue[state.queueIndex], true, localOnly);
  } else {
    seekTo(0, localOnly);
  }
}

function handleTrackEnded() {
  if (state.repeatMode === "one") {
    playTrack(state.currentTrack,true);
  } else {
    playNext();
  }
}

async function checkAutoplayQueue(videoId, generation = playbackGeneration) {
  if (state.queueIndex >= state.queue.length - 3 && navigator.onLine) {
    try {
      const resp = await fetch(apiUrl(`api/related/${videoId}`));
      const relatedTracks = await resp.json();
      if (generation !== playbackGeneration || state.currentTrack?.id !== videoId) return;
      if (Array.isArray(relatedTracks)) {
        const currentIds = new Set(state.queue.map((t) => t.id));
        const newTracks = relatedTracks.filter((t) => !currentIds.has(t.id) && t.kind !== 'video' && (t.duration || 0) <= 600);
        state.queue.push(...newTracks);
        renderQueue();
      }
    } catch (e) {
      console.warn("No se pudo cargar autoplay:", e);
    }
  }
}

// ==========================================================================
// Descarga Offline en IndexedDB
// ==========================================================================
let lastDownloadFailure = null;
async function downloadTrackForOffline(track, btnElement, quiet = false) {
  if (!track?.id || track.id.startsWith('local:')) return;
  if (!state.webDownloadsEnabled) {
    if (!quiet) showToast(WEB_DOWNLOADS_DISABLED_MSG, { kind: 'info' });
    return false;
  }
  if (downloadJobs.has(track.id)) { showToast('Esta canción ya se está descargando.'); return; }
  if (!navigator.onLine) {
    showToast("Necesitas conexión para descargar");
    return;
  }

  if (!quiet) showToast(`Descargando "${track.title}"...`);
  const job = { track, format:state.downloadFormat, quality:state.downloadQuality, progress: null, controller: new AbortController() };
  downloadJobs.set(track.id, job);
  renderDownloadJobs();
  if (btnElement) {
    btnElement.style.opacity = "0.5";
    btnElement.style.pointerEvents = "none";
  }

  try {
    const streamResp = await fetch(apiUrl(`api/download/${track.id}?format=${state.downloadFormat}&quality=${state.downloadQuality}`), { signal: job.controller.signal });
    if (!streamResp.ok) {
      const error = await streamResp.json().catch(() => ({}));
      throw Object.assign(new Error(error.detail || 'No se pudo descargar. Revisa tu conexión e inténtalo de nuevo.'),
                          { status: streamResp.status });
    }
    if (!(streamResp.headers.get('content-type') || '').match(/^(audio|video)\//)) throw new Error('El servidor no devolvió un archivo de audio válido.');
    const reader = streamResp.body.getReader();
    const total = Number(streamResp.headers.get('content-length'));
    const chunks = []; let received = 0;
    while (true) {
      const { done, value } = await reader.read();
      if (done) break;
      chunks.push(value); received += value.length;
      job.progress = total ? Math.min(99, Math.round(received / total * 100)) : null;
      renderDownloadJobs();
    }
    const audioBlob = new Blob(chunks, { type: streamResp.headers.get('content-type') });
    if (!audioBlob.size) throw new Error('El audio está vacío. Reintenta la descarga.');

    let lyricsData = null;
    try {
      const lyricsResp = await fetch(apiUrl(`api/lyrics/${track.id}?title=${encodeURIComponent(track.title)}&artist=${encodeURIComponent(track.artist)}`));
      lyricsData = await lyricsResp.json();
    } catch (err) {}

    const artwork = await downloadTrackArtwork(track);
    await storage.saveOfflineTrack(track, audioBlob, lyricsData, artwork);
    for (const badge of document.querySelectorAll(`.row-item[data-track-id="${CSS.escape(track.id)}"] .row-download-state`)) {
      badge.dataset.source = "downloaded";
    }
    recordDownload(job,'done');
    if (!quiet) showToast(`Guardada offline: ${track.title}`);

    if (btnElement) {
      btnElement.innerHTML = `<img src="icons/downloaded.svg" class="nav-icon" style="filter: invert(65%) sepia(85%) saturate(400%) hue-rotate(85deg);" />`;
      btnElement.style.opacity = "1";
      btnElement.style.pointerEvents = "auto";
    }

    if (state.activeView === "downloads") {
      loadDownloadsView();
    }
    return true;
  } catch (err) {
    console.error("Error al descargar:", err);
    lastDownloadFailure = { status: err.status || 0, message: err.message };
    recordDownload(job,err.name === 'AbortError' ? 'cancelled' : 'failed',err.message);
    if (!quiet) showToast(err.name === 'AbortError' ? 'Descarga cancelada' : err.message,err.name==='AbortError'?{kind:'info'}:{kind:'error',retry:()=>downloadTrackForOffline(track)});
    if (btnElement) {
      btnElement.style.opacity = "1";
      btnElement.style.pointerEvents = "auto";
    }
    return false;
  } finally { downloadJobs.delete(track.id); renderDownloadJobs(); }
}

// ==========================================================================
// Letras Sincronizadas
// ==========================================================================
async function loadLyrics(track) {
  state.lyrics = [];
  const lyricsBtn = document.getElementById("lyrics-toggle-btn");
  const lyricsDrawer = document.getElementById("lyrics-drawer");
  if (lyricsBtn) {
    lyricsBtn.hidden = true;
    lyricsBtn.classList.remove("active");
  }
  if (lyricsDrawer) lyricsDrawer.classList.remove("open");
  document.body.classList.remove("lyrics-open");
  window.syncSideDrawerState?.();

  const container = document.getElementById("lyrics-body");
  container.innerHTML = `<div class="lyrics-empty">Buscando letra...</div>`;

  try {
    const url = apiUrl(`api/lyrics/${track.id}?title=${encodeURIComponent(track.title)}&artist=${encodeURIComponent(track.artist)}&duration=${track.duration || 0}`);
    const resp = await fetch(url);
    const data = await resp.json();
    const active = window.MusicBoxConnect?.getDisplayTrack?.() || state.currentTrack;
    if (active?.id !== track.id) return;
    renderLyrics(data);
  } catch (err) {
    const active = window.MusicBoxConnect?.getDisplayTrack?.() || state.currentTrack;
    if (active?.id !== track.id) return;
    renderLyrics(null);
  }
}

function renderLyrics(data) {
  const container = document.getElementById("lyrics-body");
  container.innerHTML = "";

  if (!data || !data.lines || data.lines.length === 0) {
    container.innerHTML = `<div class="lyrics-empty">Letra no disponible</div>`;
    state.lyrics = [];
    return;
  }

  state.lyrics = data.lines;

  data.lines.forEach((line, index) => {
    const el = document.createElement("div");
    el.className = "lyric-line";
    el.id = `lyric-${index}`;
    el.textContent = line.text;
    if (line.timeMs >= 0) {
      el.addEventListener("click", () => {
        seekTo(line.timeMs / 1000);
      });
    }
    container.appendChild(el);
  });
}

// Cuándo el usuario desplazó la letra por última vez: durante unos segundos el seguimiento automático no la arrastra de vuelta.
let lyricsUserScrollAt = 0;
const LYRICS_FOLLOW_PAUSE_MS = 4000;

function updateActiveLyric(currentMs) {
  if (!state.lyricsOpen || !state.lyrics || state.lyrics.length === 0) return;

  let activeIndex = -1;
  for (let i = 0; i < state.lyrics.length; i++) {
    if (state.lyrics[i].timeMs >= 0 && currentMs >= state.lyrics[i].timeMs) {
      activeIndex = i;
    } else if (state.lyrics[i].timeMs > currentMs) {
      break;
    }
  }

  if (activeIndex !== -1) {
    const activeEl = document.getElementById(`lyric-${activeIndex}`);
    if (activeEl) {
      if (activeEl.dataset.highlighted === 'true') return;
      document.querySelectorAll('.lyric-line.active').forEach(el => el.classList.remove('active'));
      document.querySelectorAll('.lyric-line').forEach(el => delete el.dataset.highlighted);
      activeEl.dataset.highlighted = 'true';
      activeEl.classList.add("active");
      const body = document.getElementById('lyrics-body');
      if (performance.now() - lyricsUserScrollAt < LYRICS_FOLLOW_PAUSE_MS) return; // el usuario está leyendo otra parte
      const offset = activeEl.getBoundingClientRect().top - body.getBoundingClientRect().top;
      body.scrollTo({ top: Math.max(0, body.scrollTop + offset - body.clientHeight / 2), behavior: matchMedia('(prefers-reduced-motion:reduce)').matches ? 'instant' : 'smooth' });
    }
  }
}

// ==========================================================================
// Vistas Principales (Inicio, Mi Música, Descargas, Historial)
// ==========================================================================

// --- Vista: Inicio (Desktop Calque + caché instantánea entre pestañas) ---
const HOME_CACHE_TTL_MS = 15 * 60 * 1000;
let homeRecommendationRetries = 0;
let homeViewCache = null;
let homeFetchInFlight = null;

function homeCacheAccount() {
  return state.user?.uid || "guest";
}

function homeCacheStorageKey(account = homeCacheAccount()) {
  return `musicbox_home_cache:${verificationMode ? "verification:" : ""}${account}`;
}

function invalidateHomeCache() {
  homeViewCache = null;
}

function getHomeCache(account = homeCacheAccount()) {
  if (homeViewCache && homeViewCache.account === account) return homeViewCache;
  try {
    const raw = localStorage.getItem(homeCacheStorageKey(account));
    if (!raw) return null;
    const parsed = JSON.parse(raw);
    if (parsed && parsed.account === account && (Array.isArray(parsed.songs) || Array.isArray(parsed.mixes))) {
      homeViewCache = parsed;
      return homeViewCache;
    }
  } catch {}
  return null;
}

function saveHomeCache(payload) {
  homeViewCache = payload;
  try {
    const slimTrack = (t) => t ? ({
      id: t.id, title: t.title || "", artist: t.artist || t.channel || t.subtitle || "",
      album: t.album || "", duration: Number(t.duration) || 0, thumbnail: t.thumbnail || "",
      url: t.url || "", kind: t.kind || "song"
    }) : null;
    const serializable = {
      account: payload.account,
      fetchedAt: payload.fetchedAt,
      personalized: Boolean(payload.personalized),
      artists: (payload.artists || []).slice(0, 12),
      songs: (payload.songs || []).slice(0, 24).map(slimTrack).filter(Boolean),
      mixes: (payload.mixes || []).map((mix) => ({
        key: mix.key,
        eyebrow: mix.eyebrow,
        title: mix.title,
        artist: mix.artist || "",
        description: mix.description || "",
        week: mix.week,
        tracks: (mix.tracks || []).slice(0, 50).map(slimTrack).filter(Boolean)
      }))
    };
    localStorage.setItem(homeCacheStorageKey(payload.account), JSON.stringify(serializable));
  } catch {}
}

function renderHomePinned(homeContent, playlists) {
  if (!homeContent?.isConnected || state.searchQuery) return;
  const pinnedList = (playlists || []).filter(p => p.pinned);
  const sig = pinnedList.map(p => `${p.id}:${p.name}:${p.tracks?.[0]?.thumbnail || ""}`).join("|");
  const existing = homeContent.querySelector(".pinned-playlists");
  if (existing && existing.dataset.sig === sig) return;
  existing?.remove();
  if (!pinnedList.length) return;
  const pinned = document.createElement("div");
  pinned.className = "pinned-playlists";
  pinned.dataset.sig = sig;
  pinnedList.forEach(pl => {
    const button = actionButton(pl.name, "", () => loadPlaylistView(pl), "pill-btn");
    button.innerHTML = `<img src="${escapeHTML(pl.tracks?.[0]?.thumbnail || "icons/playlist.svg")}" alt=""><span>${escapeHTML(pl.name)}</span>`;
    pinned.append(button);
  });
  homeContent.prepend(pinned);
}

function renderHomeRecent(recentTracks) {
  const recentSection = document.getElementById("section-recent");
  const recentRow = document.getElementById("recent-row");
  if (!recentSection || !recentRow) return;
  if (!recentTracks || !recentTracks.length) {
    recentSection.style.display = "none";
    recentRow.dataset.sig = "";
    return;
  }
  const sig = recentTracks.map(t => `${t.id}:${t.title}`).join("|");
  recentSection.style.display = "block";
  if (recentRow.dataset.sig === sig) return;
  recentRow.dataset.sig = sig;
  recentRow.replaceChildren(...recentTracks.map(track => createRecentMiniCard(track)));
}

async function readHomeLocalSnapshot() {
  const [playlists, recentTracks, listening, libraryPair, offline] = await Promise.all([
    storage.getAllPlaylists(),
    storage.getRecentHistory(12),
    storage.getRecentHistory(100),
    storage.readLibrary(),
    storage.getAllOfflineTracks()
  ]);
  const [savedLists, favorites] = libraryPair;
  const ownedTracks = [...savedLists.flatMap(playlist => playlist.tracks || []), ...favorites, ...offline];
  const top = [...new Map([...listening, ...ownedTracks].filter(track => track?.id).map(track => [track.id, track])).values()]
    .map(track => ({ track, plays: webTrackPlays(track) })).filter(row => row.plays > 0)
    .sort((a, b) => b.plays - a.plays).slice(0, 30).map(row => row.track);
  const familiar = [
    { key: "most-played", eyebrow: "Vuelve a escuchar", title: "Tus más escuchadas", description: "Lo que más reproduces", tracks: top },
    { key: "favorites", eyebrow: "Vuelve a escuchar", title: "Favoritos", description: "Las canciones que marcaste", tracks: favorites }
  ];
  return { playlists, recentTracks, listening, savedLists, favorites, offline, ownedTracks, top, familiar };
}

function applyCachedHome(homeContent, cached, local = null) {
  if (!homeContent?.isConnected || state.searchQuery || !cached) return;
  const familiar = local?.familiar || cached.familiar || [];
  let mixes = cached.mixes || [];
  if (local) {
    renderHomePinned(homeContent, local.playlists);
    renderHomeRecent(local.recentTracks);
    const exclusions = [...local.ownedTracks, ...local.listening];
    mixes = mixes.map(mix => mix.week !== undefined
      ? { ...mix, tracks: MusicBoxCore.discoveryTracks(mix.tracks || [], exclusions, 24) }
      : mix);
  }
  renderHomeMixes(homeContent, mixes, familiar);
  const subtitle = document.querySelector("#section-for-you .home-section-subtitle");
  if (subtitle) subtitle.textContent = cached.personalized ? "Según lo que escuchas" : "Para empezar a descubrir";
  renderHomeArtists(Array.isArray(cached.artists) ? cached.artists : []);
  let songs = Array.isArray(cached.songs) ? cached.songs : [];
  if (local) {
    const owned = new Set(local.savedLists.flatMap(p => (p.tracks || []).map(t => t?.id)).filter(Boolean));
    songs = songs.filter(song => !owned.has(song?.id));
  }
  renderHomeForYou(songs);
}

async function loadHomeView() {
  homeRecommendationRetries = 0;
  state.activeView = "home";
  updateActiveNavButton("home");

  const account = homeCacheAccount();
  const cached = !state.searchQuery ? getHomeCache(account) : null;
  const hasWarmCache = Boolean(cached && ((cached.songs || []).length || (cached.artists || []).length || (cached.mixes || []).length));

  const container = document.getElementById("main-content");
  container.innerHTML = `
    <h1 class="page-heading">Inicio</h1>

    <!-- Gran Tarjeta de Búsqueda Desktop -->
    <div class="home-search-card" id="home-search-card">
      <img src="icons/search.svg" class="home-search-icon" alt="">
      <input type="text" id="home-search-input" class="home-search-input" placeholder="Canción, artista o enlace" autocomplete="off" spellcheck="false" value="${escapeHTML(state.searchQuery || '')}">
      <button class="search-clear-btn" id="search-clear-btn" style="${state.searchQuery ? 'display:flex;' : 'display:none;'}" title="Limpiar">
        <img src="icons/close.svg" alt="">
      </button>
      <button class="search-action-btn" id="search-action-btn">Buscar</button>
    </div>

    <!-- Tabs de Filtro (Todos, Canciones, Videos, Álbumes, Artistas, Playlists) -->
    <div class="search-filter-tabs" id="search-filter-tabs" style="${state.searchQuery ? 'display:flex;' : 'display:none;'}">
      <button class="filter-tab ${state.searchFilter === 'all' ? 'active' : ''}" data-filter="all">Todos</button>
      <button class="filter-tab ${state.searchFilter === 'songs' ? 'active' : ''}" data-filter="songs">Canciones</button>
      <button class="filter-tab ${state.searchFilter === 'videos' ? 'active' : ''}" data-filter="videos">Videos</button>
      <button class="filter-tab ${state.searchFilter === 'albums' ? 'active' : ''}" data-filter="albums">Álbumes</button>
      <button class="filter-tab ${state.searchFilter === 'artists' ? 'active' : ''}" data-filter="artists">Artistas</button>
      <button class="filter-tab ${state.searchFilter === 'playlists' ? 'active' : ''}" data-filter="playlists">Playlists</button>
    </div>

    <!-- Contenedor Dinámico: Resultados de Búsqueda o Descubrimiento -->
    <div id="home-dynamic-content">
      <div id="home-mixes"></div>
      <div class="home-section" id="section-artists">
        <div class="home-section-header">
          <div class="home-section-title-wrap">
            <span class="home-section-title">Artistas para ti</span>
          </div>
        </div>
        <div class="artists-scroll-row" id="artists-row">
          ${hasWarmCache ? "" : Array(8).fill('<div class="artist-bubble skeleton" style="height:140px;"></div>').join("")}
        </div>
      </div>

      <div class="home-section" id="section-for-you">
        <div class="home-section-header">
          <div class="home-section-title-wrap">
            <span class="home-section-title">Para ti</span>
            <span class="home-section-subtitle">${cached?.personalized ? "Según lo que escuchas" : "Para empezar a descubrir"}</span>
          </div>
          <button class="icon-btn" id="refresh-recommendations-btn" title="Actualizar">
            <img src="icons/refresh.svg" alt="Actualizar">
          </button>
        </div>
        <div class="for-you-grid" id="for-you-grid">
          ${hasWarmCache ? "" : Array(12).fill('<div class="for-you-card skeleton"></div>').join("")}
        </div>
      </div>

      <div class="home-section" id="section-recent" style="display:none;">
        <div class="home-section-header">
          <div class="home-section-title-wrap">
            <span class="home-section-title">Escuchadas recientemente</span>
          </div>
        </div>
        <div class="recent-grid" id="recent-row"></div>
      </div>
    </div>
  `;

  setupHomeSearchListeners();

  if (state.searchQuery && state.searchQuery.trim().length >= 2) {
    performSearch(state.searchQuery, state.searchFilter);
    return;
  }

  const homeContent = document.getElementById("home-dynamic-content");
  if (hasWarmCache) {
    // Pintado instantáneo al volver de otra pestaña o al reabrir: cero esqueletos y cero parpadeos.
    applyCachedHome(homeContent, cached);
    const local = await readHomeLocalSnapshot();
    if (!homeContent?.isConnected || state.searchQuery || homeCacheAccount() !== account) return;
    cached.familiar = local.familiar;
    applyCachedHome(homeContent, cached, local);
    const age = Date.now() - (cached.fetchedAt || 0);
    const weekChanged = (cached.mixes || []).some(m => m.week !== undefined && m.week !== MusicBoxCore.mixWeek(Date.now()));
    if (age < HOME_CACHE_TTL_MS && !weekChanged) return;
    void loadHomeData({ force: true, background: true });
    return;
  }

  loadHomeData({ force: true, background: false });
}

async function loadHomeData(options = {}) {
  const { force = false, background = false } = options || {};
  const homeContent = document.getElementById("home-dynamic-content");
  const account = homeCacheAccount();
  const cached = getHomeCache(account);
  const local = await readHomeLocalSnapshot();
  if (!homeContent?.isConnected || state.searchQuery || homeCacheAccount() !== account) return;

  renderHomePinned(homeContent, local.playlists);
  renderHomeRecent(local.recentTracks);

  const isFresh = cached && (Date.now() - (cached.fetchedAt || 0)) < HOME_CACHE_TTL_MS
    && !(cached.mixes || []).some(m => m.week !== undefined && m.week !== MusicBoxCore.mixWeek(Date.now()));
  if (!force && isFresh) {
    cached.familiar = local.familiar;
    applyCachedHome(homeContent, cached, local);
    return true;
  }

  // En arranque frío sin mixes cacheados mostramos los locales (Vuelve a escuchar) solo si ya hay algo sin desplazar mixes previos.
  if (!background && !cached?.mixes?.length) {
    const savedWeeklyKey = `musicbox_weekly:${verificationMode ? "verification:" : ""}${account}`;
    let savedWeekly = null;
    try { savedWeekly = JSON.parse(localStorage.getItem(savedWeeklyKey)); } catch {}
    const week = MusicBoxCore.mixWeek(Date.now());
    const preMixes = [];
    if (savedWeekly?.week === week && Array.isArray(savedWeekly.tracks)) {
      const weekly = MusicBoxCore.discoveryTracks(savedWeekly.tracks, [...local.ownedTracks, ...local.listening], 24);
      if (weekly.length) preMixes.push({ key: "weekly", eyebrow: "Hecho para ti", title: "Tu mix semanal", description: "Descubrimientos nuevos cada lunes", tracks: weekly, week });
    }
    renderHomeMixes(homeContent, preMixes, local.familiar);
  }

  const seeds = [...new Map([...local.top, ...local.recentTracks, ...local.favorites]
    .filter(t => /^[A-Za-z0-9_-]{11}$/.test(t.id || ""))
    .map(t => [t.id, t])).values()].slice(0, 4);

  if (homeFetchInFlight && homeFetchInFlight.account === account && !force) {
    return homeFetchInFlight.promise;
  }

  const work = (async () => {
    try {
      // Paralelizamos recomendaciones + relacionadas por semilla (antes iban en cascada).
      const recPromise = fetch(apiUrl("api/recommendations")).then(r => {
        if (!r.ok) throw new Error("Recommendations unavailable");
        return r.json();
      });
      const relatedPromise = (seeds.length && navigator.onLine)
        ? Promise.all(seeds.map(t => fetch(apiUrl(`api/related/${t.id}?count=30`)).then(r => r.ok ? r.json() : []).catch(() => [])))
        : Promise.resolve([]);

      const [data, batches] = await Promise.all([recPromise, relatedPromise]);
      if (!homeContent?.isConnected || state.searchQuery || homeCacheAccount() !== account) return false;

      let personalized = false;
      if (seeds.length && batches.length) {
        const seen = new Set(seeds.map(t => t.id));
        const personal = batches.flat().filter(t => {
          if (!t?.id || seen.has(t.id) || t.kind === "video" || (t.duration || 0) > 600) return false;
          seen.add(t.id);
          return true;
        }).slice(0, 20);
        if (personal.length) {
          data.songs = personal;
          personalized = true;
        }
      }

      const mixArtists = new Set();
      const quick = batches.map((tracks, index) => {
        const seed = seeds[index];
        const artist = String(seed.artist || "").split(/,|&| feat\.? | ft\.? /i)[0].trim();
        const label = artist || seed.title;
        if (mixArtists.has(label.toLowerCase())) return null;
        mixArtists.add(label.toLowerCase());
        return {
          key: `quick:${seed.id}`,
          eyebrow: "Mixes rápidos",
          title: `Mix de ${label}`,
          artist,
          description: "Canciones parecidas",
          tracks: MusicBoxCore.discoveryTracks([seed, ...tracks], [], 50)
        };
      }).filter(mix => mix && mix.tracks.length >= 3).slice(0, 4);

      const week = MusicBoxCore.mixWeek(Date.now());
      const key = `musicbox_weekly:${verificationMode ? "verification:" : ""}${account}`;
      let saved;
      try { saved = JSON.parse(localStorage.getItem(key)); } catch {}
      const exclusions = [...local.ownedTracks, ...local.listening];
      if (saved?.week !== week || !Array.isArray(saved.tracks)) {
        const pool = MusicBoxCore.discoveryTracks(batches.flat(), exclusions, 90);
        const start = pool.length ? week * 13 % pool.length : 0;
        const tracks = [...pool.slice(start), ...pool.slice(0, start)].slice(0, 24);
        saved = { week, tracks };
        if (tracks.length) {
          try { localStorage.setItem(key, JSON.stringify(saved)); } catch {}
        }
      }
      const weekly = MusicBoxCore.discoveryTracks(saved.tracks || [], exclusions, 24);
      const mixes = [
        { key: "weekly", eyebrow: "Hecho para ti", title: "Tu mix semanal", description: "Descubrimientos nuevos cada lunes", tracks: weekly, week },
        ...quick
      ];

      // Las recomendaciones no repiten canciones que ya están en alguna playlist de la cuenta.
      const owned = new Set(local.savedLists.flatMap(p => (p.tracks || []).map(item => item?.id)).filter(Boolean));
      const rawSongs = Array.isArray(data?.songs) ? data.songs : (Array.isArray(data) ? data : []);
      const filteredSongs = rawSongs.filter(song => !owned.has(song?.id));
      const artists = Array.isArray(data?.artists) ? data.artists : [];
      if (!homeContent?.isConnected || state.searchQuery || homeCacheAccount() !== account) return false;

      const cachePayload = {
        account,
        fetchedAt: Date.now(),
        personalized,
        artists,
        songs: filteredSongs,
        mixes,
        familiar: local.familiar
      };
      saveHomeCache(cachePayload);
      state.cachedRecommendations = { artists, songs: filteredSongs };

      // Un resultado casi vacío suele ser una respuesta incompleta (p. ej. justo tras iniciar sesión): se reintenta solo.
      if (filteredSongs.length < 6 && homeRecommendationRetries < 2 && navigator.onLine) {
        homeRecommendationRetries++;
        setTimeout(() => { if (homeContent?.isConnected && !state.searchQuery) loadHomeData({ force: true, background: true }); }, 3500);
      }

      const subtitle = document.querySelector("#section-for-you .home-section-subtitle");
      if (subtitle) subtitle.textContent = personalized ? "Según lo que escuchas" : "Para empezar a descubrir";
      renderHomeMixes(homeContent, mixes, local.familiar);
      renderHomeArtists(artists);
      renderHomeForYou(filteredSongs);
      return true;
    } catch (err) {
      console.error("Error al cargar recomendaciones:", err);
      if (!background) {
        const grid = document.getElementById("for-you-grid");
        if (grid) {
          grid.replaceChildren(document.createTextNode("No se pudieron cargar las recomendaciones. "), actionButton("Reintentar", "", () => loadHomeData({ force: true }), "pill-btn"));
          document.getElementById("artists-row")?.replaceChildren();
        }
      }
      return false;
    } finally {
      if (homeFetchInFlight?.promise === work) homeFetchInFlight = null;
    }
  })();

  homeFetchInFlight = { account, promise: work };
  return work;
}

function mixDisplayTitle(mix) {
  const tr = text => typeof window.translateText === "function" ? window.translateText(text) : text;
  return mix.artist ? tr("Mix de {artist}").replace("{artist}", mix.artist) : tr(mix.title || "");
}

function mixDisplayDescription(mix) {
  const tr = text => typeof window.translateText === "function" ? window.translateText(text) : text;
  return mix.artist ? tr("{artist} y artistas similares").replace("{artist}", mix.artist) : tr(mix.description || "");
}

function buildMixArtworkElement(tracks, extraClass = "") {
  const cover = document.createElement("span");
  cover.className = `home-mix-cover${extraClass ? " " + extraClass : ""}`;
  const thumbs = [...new Set((tracks || []).map(track => track?.thumbnail).filter(Boolean))].slice(0, 4);
  if (thumbs.length >= 4) cover.classList.add("is-collage");
  for (const src of thumbs.length >= 4 ? thumbs : thumbs.slice(0, 1)) {
    const image = document.createElement("img");
    image.src = src;
    image.alt = "";
    image.loading = "lazy";
    image.addEventListener("error", () => image.remove(), { once: true });
    cover.append(image);
  }
  return cover;
}

async function resolveMixTracks(mix) {
  let tracks = Array.isArray(mix?.tracks) ? mix.tracks.slice() : [];
  if (mix?.week !== undefined) {
    if (mix.week !== MusicBoxCore.mixWeek(Date.now())) {
      void loadHomeData({ force: true, background: true });
      return [];
    }
    const [playlists, favorites] = await storage.readLibrary();
    const offline = await storage.getAllOfflineTracks();
    tracks = MusicBoxCore.discoveryTracks(tracks, [...playlists.flatMap(p => p.tracks || []), ...favorites, ...offline], 24);
  } else if (mix?.key === "favorites") {
    const favorites = await storage.getAllFavorites();
    favorites.sort((a, b) => (a.position ?? Number.MAX_SAFE_INTEGER) - (b.position ?? Number.MAX_SAFE_INTEGER));
    tracks = favorites;
  }
  return tracks;
}

async function playMixCollection(mix, startIndex = 0, { shuffle = false } = {}) {
  const tracks = await resolveMixTracks(mix);
  if (!tracks.length) return;
  const title = mixDisplayTitle(mix);
  const sourceObj = { id: `mix:${mix.key || title}`, name: title, kind: "mix", tracks };
  if (typeof playbackSource !== "undefined") playbackSource = sourceObj;
  if (window.MusicBoxConnect?.isControllingRemote()) {
    const idx = shuffle ? Math.floor(Math.random() * tracks.length) : Math.max(0, Math.min(startIndex, tracks.length - 1));
    if (window.MusicBoxConnect.handleRemotePlayTrack(tracks[idx], tracks, idx, { shuffle, sourceType: "mix", sourceName: title })) return;
  }
  const idx = shuffle ? Math.floor(Math.random() * tracks.length) : Math.max(0, Math.min(startIndex, tracks.length - 1));
  const first = setPlaybackQueue(tracks, idx, { forceShuffle: shuffle, respectShuffle: !shuffle });
  if (first) playTrack(first, true, true);
}

function renderHomeMixes(home, mixes, familiar) {
  const host = home.querySelector("#home-mixes");
  if (!host) return;
  const groups = [
    ["Hecho para ti", (mixes || []).filter(mix => mix.week !== undefined)],
    ["Mixes rápidos", (mixes || []).filter(mix => mix.week === undefined)],
    ["Vuelve a escuchar", familiar || []]
  ];
  const signature = groups.map(([title, items]) => {
    const avail = items.filter(m => m.tracks?.length);
    return `${title}[${avail.map(m => `${m.key || m.title}:${m.tracks.length}:${m.tracks[0]?.id || ""}`).join(",")}]`;
  }).join("||");
  if (host.dataset.mixSignature === signature && host.childElementCount > 0) return;
  host.dataset.mixSignature = signature;
  host.replaceChildren();

  const tr = text => typeof window.translateText === "function" ? window.translateText(text) : text;
  for (const [title, items] of groups) {
    const available = items.filter(mix => mix.tracks?.length);
    if (!available.length) continue;
    const section = document.createElement("section");
    section.className = "home-section home-mix-section";
    const heading = document.createElement("h2");
    heading.className = "home-section-title";
    heading.textContent = title;
    const row = document.createElement("div");
    row.className = "home-mix-row";
    for (const mix of available) {
      const normalizedMix = { ...mix, eyebrow: mix.eyebrow || title };
      const card = document.createElement("div");
      card.className = "home-mix-card";
      card.setAttribute("role", "button");
      card.tabIndex = 0;
      const openMix = () => { void loadMixView(normalizedMix); };
      card.addEventListener("click", openMix);
      card.addEventListener("keydown", (event) => {
        if (event.key === "Enter" || event.key === " ") {
          event.preventDefault();
          openMix();
        }
      });

      const cover = buildMixArtworkElement(normalizedMix.tracks);
      const play = document.createElement("button");
      play.type = "button";
      play.className = "home-mix-play";
      play.title = tr("Reproducir");
      play.setAttribute("aria-label", `${tr("Reproducir")} ${mixDisplayTitle(normalizedMix)}`);
      const icon = document.createElement("img");
      icon.src = "icons/play.svg";
      icon.alt = "";
      play.append(icon);
      play.addEventListener("click", (event) => {
        event.stopPropagation();
        void playMixCollection(normalizedMix, 0, { shuffle: false });
      });
      cover.append(play);

      const name = document.createElement("strong");
      name.textContent = mixDisplayTitle(normalizedMix);
      const details = document.createElement("small");
      const count = normalizedMix.tracks.length === 1
        ? tr("1 canción")
        : tr("{count} canciones").replace("{count}", normalizedMix.tracks.length);
      const description = mixDisplayDescription(normalizedMix);
      details.textContent = description ? `${description} · ${count}` : count;
      card.replaceChildren(cover, name, details);
      card.setAttribute("aria-label", `${mixDisplayTitle(normalizedMix)}, ${count}`);
      row.append(card);
    }
    section.append(heading, row);
    host.append(section);
  }
}

async function loadMixView(mix) {
  if (!mix) return;
  const tracks = await resolveMixTracks(mix);
  if (!tracks.length) {
    showToast("No hay canciones disponibles en esta lista.");
    return;
  }
  state.activeView = "mix";
  updateActiveNavButton("home");

  const tr = text => typeof window.translateText === "function" ? window.translateText(text) : text;
  const title = mixDisplayTitle(mix);
  const description = mixDisplayDescription(mix);
  const eyebrow = tr(mix.eyebrow || (mix.week !== undefined ? "Hecho para ti" : "Mixes rápidos"));
  const countText = tracks.length === 1
    ? tr("1 canción")
    : tr("{count} canciones").replace("{count}", tracks.length);
  const totalSeconds = tracks.reduce((sum, t) => sum + (Number(t?.duration) || 0), 0);
  const totalMinutes = Math.round(totalSeconds / 60);
  const durationText = totalMinutes >= 60
    ? `${Math.floor(totalMinutes / 60)} h ${totalMinutes % 60} min`
    : (totalMinutes > 0 ? `${totalMinutes} min` : "");
  const metaText = [description, countText, durationText].filter(Boolean).join(" · ");
  const canSave = mix.key !== "favorites";

  const container = document.getElementById("main-content");
  container.innerHTML = `
    <article class="artist-profile mix-page" id="mix-detail-page">
      <button class="icon-btn artist-profile-back" id="mix-back-btn" title="Volver" aria-label="Volver">
        <img src="icons/back.svg" alt="Volver">
      </button>
      <div class="mix-page-header">
        <div id="mix-cover-slot"></div>
        <div class="artist-header-info">
          <div class="mix-page-eyebrow">${escapeHTML(eyebrow)}</div>
          <h1 class="artist-header-name" id="mix-page-title">${escapeHTML(title)}</h1>
          <div class="artist-header-subs" id="mix-page-meta">${escapeHTML(metaText)}</div>
          <div class="mix-page-actions">
            <button type="button" class="pill-btn-accent" id="mix-play-btn">
              <img src="icons/play.svg" style="width:16px;height:16px;filter:brightness(0) invert(1);" alt="">
              <span>Reproducir</span>
            </button>
            <button type="button" class="pill-btn" id="mix-shuffle-btn">
              <img src="icons/shuffle.svg" alt="">
              <span>Aleatorio</span>
            </button>
            ${canSave ? `<button type="button" class="pill-btn" id="mix-save-btn">
              <img src="icons/playlist.svg" alt="">
              <span>Guardar como playlist</span>
            </button>` : ""}
          </div>
        </div>
      </div>
      <div class="tracks-list" id="mix-tracks-list"></div>
    </article>
  `;
  container.scrollTop = 0;

  const coverSlot = container.querySelector("#mix-cover-slot");
  coverSlot?.replaceWith(buildMixArtworkElement(tracks, "mix-page-cover"));

  const resolvedMix = { ...mix, tracks };
  container.querySelector("#mix-back-btn")?.addEventListener("click", () => {
    void loadHomeView();
  });
  container.querySelector("#mix-play-btn")?.addEventListener("click", () => {
    void playMixCollection(resolvedMix, 0, { shuffle: false });
  });
  container.querySelector("#mix-shuffle-btn")?.addEventListener("click", () => {
    void playMixCollection(resolvedMix, 0, { shuffle: true });
  });
  const saveBtn = container.querySelector("#mix-save-btn");
  if (saveBtn) {
    saveBtn.addEventListener("click", async () => {
      saveBtn.disabled = true;
      try {
        const existing = await storage.getAllPlaylists();
        const usedNames = new Set(existing.map(p => String(p.name || "").toLowerCase()));
        let targetName = title;
        let suffix = 2;
        while (usedNames.has(targetName.toLowerCase())) {
          targetName = `${title} (${suffix++})`;
        }
        const now = Date.now();
        const entryAddedAt = Object.fromEntries(tracks.map((t, idx) => [MusicBoxCore.entryKey(t.id), now + idx]));
        await storage.savePlaylist({
          id: "pl_" + crypto.randomUUID().slice(0, 10),
          name: targetName,
          description: description || "",
          tracks: tracks.map(t => ({ ...t })),
          entryAddedAt,
          order: existing.length,
          createdAt: now
        });
        saveBtn.querySelector("span").textContent = tr("Guardada como playlist");
        showToast(tr("Playlist «{name}» guardada").replace("{name}", targetName));
      } catch {
        saveBtn.disabled = false;
        showToast("No se pudo guardar la playlist.");
      }
    });
  }

  const list = container.querySelector("#mix-tracks-list");
  if (list) {
    const rows = tracks.map((track, idx) => {
      const row = createTrackRow(track);
      row.addEventListener("click", (event) => {
        if (event.target.closest(".row-actions")) return;
        event.stopImmediatePropagation();
        void playMixCollection(resolvedMix, idx, { shuffle: false });
      }, true);
      return row;
    });
    list.replaceChildren(...rows);
  }
}
window.loadMixView = loadMixView;

function renderHomeArtists(artists) {
  const section = document.getElementById("section-artists");
  const row = document.getElementById("artists-row");
  if (!row) return;

  if (!artists || artists.length === 0) {
    if (section) section.style.display = "none";
    row.dataset.sig = "";
    row.innerHTML = "";
    return;
  }
  if (section) section.style.display = "";
  const sig = artists.map(a => `${a.browse_id || ""}:${a.name || ""}:${a.photo || ""}`).join("|");
  if (row.dataset.sig === sig && row.childElementCount > 0) return;
  row.dataset.sig = sig;
  row.innerHTML = "";

  artists.forEach((art) => {
    const bubble = document.createElement("div");
    bubble.className = "artist-bubble";
    bubble.innerHTML = `
      <div class="artist-bubble-photo-wrap">
        ${art.photo
          ? `<img src="${escapeHTML(art.photo)}" class="artist-bubble-img" alt="${escapeHTML(art.name)}" loading="lazy" />`
          : `<div class="artist-bubble-fallback">${escapeHTML((art.name || "?").charAt(0).toUpperCase())}</div>`
        }
      </div>
      <div class="artist-bubble-name">${escapeHTML(art.name)}</div>
    `;
    bubble.addEventListener("click", () => {
      loadArtistView(art.browse_id, art.name, art.photo);
    });
    bubble.querySelector(".artist-bubble-img")?.addEventListener("error", (e) => {
      const fallback = document.createElement("div");
      fallback.className = "artist-bubble-fallback";
      fallback.textContent = (art.name || "?").charAt(0).toUpperCase();
      e.currentTarget.replaceWith(fallback);
    }, { once: true });
    row.appendChild(bubble);
  });
}

function renderHomeForYou(songs) {
  const grid = document.getElementById("for-you-grid");
  if (!grid) return;

  if (!Array.isArray(songs) || songs.length === 0) {
    grid.dataset.sig = "";
    grid.innerHTML = `<div style="color:var(--text-muted);grid-column:1/-1;">No hay canciones recomendadas en este momento.</div>`;
    return;
  }

  const sig = songs.map(t => `${t.id || ""}:${t.title || ""}`).join("|");
  if (grid.dataset.sig === sig && grid.childElementCount > 0) return;
  grid.dataset.sig = sig;
  grid.innerHTML = "";

  songs.forEach((track) => {
    grid.appendChild(createForYouCard(track));
  });
}

function createForYouCard(track) {
  const card = document.createElement("div");
  card.className = "for-you-card";
  card.setAttribute("data-track-id", track.id);
  const activeTrack = window.MusicBoxConnect?.getDisplayTrack?.() || state.currentTrack;
  if (activeTrack && activeTrack.id === track.id) {
    card.classList.add("playing");
  }

  card.innerHTML = `
    <div class="for-you-cover-wrap">
      <img src="${escapeHTML(track.thumbnail || 'icons/music.svg')}" class="for-you-cover" loading="lazy" alt="${escapeHTML(track.title)}" />
      <div class="for-you-play-overlay">
        <img src="icons/play.svg" class="for-you-play-icon" alt="Play" />
      </div>
    </div>
    <div class="for-you-title">${escapeHTML(track.title)}</div>
    <div class="for-you-artist">${escapeHTML(track.artist || track.subtitle || '')}</div>
    <div class="for-you-actions">
      <button class="icon-btn fav-btn" title="Favorito">
        <img src="icons/heart.svg" alt="Favorito" />
      </button>
      <button class="icon-btn more-btn" title="Más opciones">
        <img src="icons/more.svg" alt="Opciones" />
      </button>
    </div>
  `;

  card.querySelector(".for-you-cover")?.addEventListener("error", (e) => {
    e.currentTarget.src = "icons/music.svg";
  }, { once: true });

  card.addEventListener("click", (e) => {
    if (e.target.closest(".for-you-actions")) return;
    playTrack(track);
  });

  const favBtn = card.querySelector(".fav-btn");
  storage.isFavorite(track.id).then((isFav) => {
    if (isFav) favBtn.querySelector("img").src = "icons/heart_filled.svg";
  });

  favBtn.addEventListener("click", async (e) => {
    e.stopPropagation();
    const isNowFav = await storage.toggleFavorite(track);
    favBtn.querySelector("img").src = isNowFav ? "icons/heart_filled.svg" : "icons/heart.svg";
    showToast(isNowFav ? "Guardado en Favoritos" : "Eliminado de Favoritos");
  });

  const moreBtn = card.querySelector(".more-btn");
  moreBtn.addEventListener("click", (e) => {
    e.stopPropagation();
    openTrackContextMenu(e, track);
  });

  return card;
}

function createRecentMiniCard(track) {
  const card = document.createElement("div");
  card.className = "for-you-card recent-card";
  if (track?.id) card.setAttribute("data-track-id", track.id);
  const activeTrack = window.MusicBoxConnect?.getDisplayTrack?.() || state.currentTrack;
  if (activeTrack && activeTrack.id === track?.id) {
    card.classList.add("playing");
  }

  const artistText = track.artist || track.channel || track.subtitle || "";
  card.innerHTML = `
    <div class="for-you-cover-wrap recent-cover-wrap">
      <img src="${escapeHTML(track.thumbnail || 'icons/music.svg')}" class="for-you-cover" loading="lazy" alt="${escapeHTML(track.title || '')}" />
      <span class="recent-play-badge" aria-hidden="true">
        <img src="icons/play.svg" alt="" />
      </span>
    </div>
    <div class="for-you-title">${escapeHTML(track.title || '')}</div>
    <div class="for-you-artist">${escapeHTML(artistText)}</div>
    <div class="for-you-actions">
      <button type="button" class="icon-btn fav-btn" title="Favorito" aria-label="Favorito">
        <img src="icons/heart.svg" alt="Favorito" />
      </button>
      <button type="button" class="icon-btn more-btn" title="Más opciones" aria-label="Más opciones">
        <img src="icons/more.svg" alt="Opciones" />
      </button>
    </div>
  `;

  card.querySelector(".for-you-cover")?.addEventListener("error", (e) => {
    e.currentTarget.src = "icons/music.svg";
  }, { once: true });

  card.addEventListener("click", (e) => {
    if (e.target.closest(".for-you-actions")) return;
    playTrack(track);
  });

  const favBtn = card.querySelector(".fav-btn");
  if (favBtn && track?.id) {
    storage.isFavorite(track.id).then((isFav) => {
      if (isFav) favBtn.querySelector("img").src = "icons/heart_filled.svg";
    });
    favBtn.addEventListener("click", async (e) => {
      e.stopPropagation();
      const isNowFav = await storage.toggleFavorite(track);
      favBtn.querySelector("img").src = isNowFav ? "icons/heart_filled.svg" : "icons/heart.svg";
      showToast(isNowFav ? "Guardado en Favoritos" : "Eliminado de Favoritos");
    });
  }

  const moreBtn = card.querySelector(".more-btn");
  moreBtn?.addEventListener("click", (e) => {
    e.stopPropagation();
    openTrackContextMenu(e, track);
  });

  return card;
}

// --- Búsqueda en Inicio ---
function setupHomeSearchListeners() {
  const searchInput = document.getElementById("home-search-input");
  const clearBtn = document.getElementById("search-clear-btn");
  const searchBtn = document.getElementById("search-action-btn");
  const filterTabs = document.getElementById("search-filter-tabs");

  let debounceTimer = null;

  const triggerSearch = () => {
    const q = searchInput.value.trim();
    if (q.length >= 2) {
      clearBtn.style.display = "flex";
      filterTabs.style.display = "flex";
      performSearch(q, state.searchFilter);
    } else if (q.length === 0) {
      clearBtn.style.display = "none";
      filterTabs.style.display = "none";
      state.searchQuery = "";
      loadHomeView();
    }
  };

  searchInput.addEventListener("input", () => {
    clearTimeout(debounceTimer);
    debounceTimer = setTimeout(triggerSearch, 350);
  });

  searchInput.addEventListener("keydown", (e) => {
    if (e.key === "Enter") {
      clearTimeout(debounceTimer);
      triggerSearch();
    }
  });

  searchBtn.addEventListener("click", () => {
    clearTimeout(debounceTimer);
    triggerSearch();
  });

  clearBtn.addEventListener("click", () => {
    searchInput.value = "";
    state.searchQuery = "";
    clearBtn.style.display = "none";
    filterTabs.style.display = "none";
    loadHomeView();
  });

  document.querySelectorAll(".filter-tab").forEach((tab) => {
    tab.addEventListener("click", () => {
      document.querySelectorAll(".filter-tab").forEach((t) => t.classList.remove("active"));
      tab.classList.add("active");
      state.searchFilter = tab.getAttribute("data-filter");
      if (searchInput.value.trim()) {
        performSearch(searchInput.value.trim(), state.searchFilter);
      }
    });
  });

  const refreshBtn = document.getElementById("refresh-recommendations-btn");
  if (refreshBtn) {
    refreshBtn.addEventListener("click", () => runRefresh(refreshBtn, () => loadHomeData({ force: true, background: true })));
  }
}

async function performSearch(query, filter = "all") {
  recordAccountQuery(query);
  const generation = ++searchGeneration;
  state.searchQuery = query;
  state.searchFilter = filter;

  const contentArea = document.getElementById("home-dynamic-content");
  if (!contentArea) return;

  contentArea.innerHTML = `
    <div class="search-loading" role="status"><span class="musicbox-spinner"></span> Buscando…</div>
    <div class="tracks-list" id="search-results-list" aria-busy="true">
      ${Array(8).fill('<div class="row-item skeleton"></div>').join("")}
    </div>
  `;

  try {
    // Todos, canciones, vídeos, álbumes y playlists se piden por páginas (scroll infinito); artistas y enlaces, en una sola respuesta.
    const paged = (filter === "songs" || filter === "videos" || filter === "albums" || filter === "playlists" || filter === "all") && !/^https?:\/\//i.test(query.trim());
    const resp = await fetch(apiUrl(paged
      ? `api/search/page?q=${encodeURIComponent(query)}&type=${filter}`
      : `api/search?q=${encodeURIComponent(query)}&type=${filter}`));
    if (!resp.ok) throw new Error('Search unavailable');
    const payload = await resp.json();
    const results = Array.isArray(payload) ? payload : (payload.items || []);
    const nextPage = Array.isArray(payload) ? "" : (payload.continuation || "");
    if (generation !== searchGeneration || !contentArea.isConnected) return;

    contentArea.innerHTML = "";

    if (!Array.isArray(results) || results.length === 0) {
      contentArea.innerHTML = `<div style="padding:40px;color:var(--text-muted);text-align:center;">No se encontraron resultados para "${escapeHTML(query)}"</div>`;
      return;
    }

    if (filter === "artists") {
      const grid = document.createElement("div");
      grid.className = "for-you-grid";
      results.forEach((art) => {
        const bubble = document.createElement("div");
        bubble.className = "artist-bubble";
        bubble.style.width = "140px";
        bubble.innerHTML = `
          <div class="artist-bubble-photo-wrap" style="width:110px;height:110px;border-radius:55px;">
            ${art.photo
              ? `<img src="${escapeHTML(art.photo)}" class="artist-bubble-img" alt="${escapeHTML(art.name)}" loading="lazy" />`
              : `<div class="artist-bubble-fallback">${escapeHTML((art.name || "?").charAt(0).toUpperCase())}</div>`
            }
          </div>
          <div class="artist-bubble-name" style="font-size:14px;">${escapeHTML(art.name)}</div>
        `;
        bubble.addEventListener("click", () => loadArtistView(art.browse_id, art.name, art.photo));
        grid.appendChild(bubble);
      });
      contentArea.appendChild(grid);
    } else {
      const list = document.createElement("div");
      list.className = "tracks-list";
      results.forEach((item) => {
        list.appendChild(createSearchEntryRow(item, filter));
      });
      contentArea.appendChild(list);
      if (paged && nextPage) attachSearchPaging({ list, contentArea, query, filter, generation, continuation: nextPage, seen: new Set(results.map((item) => item.id || item.browse_id)) });
    }
  } catch (err) {
    if (generation !== searchGeneration || !contentArea.isConnected) return;
    console.error("Error en búsqueda:", err);
    contentArea.innerHTML = `<div style="padding:40px;color:var(--text-muted);text-align:center;">Error al buscar canciones. Inténtalo nuevamente.</div>`;
  }
}

function createSearchEntryRow(item, filter = "all") {
  const kind = item.kind || "song";
  if (kind === "artist" || kind === "album" || kind === "playlist") {
    const row = document.createElement("div");
    row.className = "row-item row-navigable";
    row.setAttribute("data-search-kind", kind);
    const title = item.title || item.name || "";
    const thumb = item.thumbnail || item.photo || "";
    const browseId = item.browse_id || item.browseId || "";
    const fallbackIcon = kind === "playlist" ? "icons/playlist.svg" : "icons/music.svg";
    row.innerHTML = `
      <div class="row-cover-wrap ${kind === 'artist' ? 'is-artist' : ''}">
        ${thumb
          ? `<img src="${escapeHTML(thumb)}" class="row-cover" loading="lazy" alt="${escapeHTML(title)}" />`
          : `<div class="row-cover-fallback"><img src="${fallbackIcon}" alt="" /></div>`
        }
      </div>
      <div class="row-details">
        <div class="row-title">${escapeHTML(title)}</div>
        <div class="row-subtitle">${escapeHTML(item.subtitle || (kind === "artist" ? "Artista" : kind === "album" ? "Álbum" : "Playlist"))}</div>
      </div>
      <img src="icons/forward.svg" class="row-chevron" alt="" aria-hidden="true" />
    `;
    row.addEventListener("click", () => {
      if (!browseId) return;
      if (kind === "artist") loadArtistView(browseId, title, thumb);
      else if (kind === "album") loadAlbumView(browseId);
      else if (kind === "playlist") loadOnlinePlaylistView(browseId, { title, artist: item.artist || item.subtitle || "", thumbnail: thumb });
    });
    return row;
  }
  const row = createTrackRow(item);
  if (kind === "video" || filter === "videos") {
    row.querySelector(".row-cover-wrap")?.classList.add("is-video");
  }
  return row;
}

// Scroll infinito de la búsqueda (como en Android): al acercarse al final se pide la página siguiente con su token.
function attachSearchPaging(context) {
  const { list, contentArea, query, filter, generation, seen } = context;
  let continuation = context.continuation;
  let loading = false;
  const scrollRoot = document.getElementById("main-content");
  const sentinel = document.createElement("div");
  sentinel.className = "search-more";
  sentinel.setAttribute("role", "status");
  contentArea.appendChild(sentinel);
  const checkScroll = () => {
    if (loading || !continuation || !sentinel.isConnected) return;
    if (scrollRoot) {
      if (scrollRoot.scrollTop + scrollRoot.clientHeight >= scrollRoot.scrollHeight - 450) loadMore();
    } else if (window.scrollY + window.innerHeight >= document.documentElement.scrollHeight - 450) {
      loadMore();
    }
  };
  const stop = () => {
    observer.disconnect();
    scrollRoot?.removeEventListener("scroll", checkScroll);
    window.removeEventListener("scroll", checkScroll);
    sentinel.remove();
  };
  async function loadMore() {
    if (loading || !continuation) return;
    if (generation !== searchGeneration || !sentinel.isConnected) { stop(); return; }
    loading = true;
    sentinel.replaceChildren();
    const spinner = document.createElement("span");
    spinner.className = "musicbox-spinner";
    sentinel.append(spinner, " Cargando más…");
    let failed = false;
    try {
      const response = await fetch(apiUrl(`api/search/page?q=${encodeURIComponent(query)}&type=${filter}&continuation=${encodeURIComponent(continuation)}`));
      if (!response.ok) throw new Error("page");
      const page = await response.json();
      if (generation !== searchGeneration) { stop(); return; }
      for (const item of page.items || []) {
        const key = item.id || item.browse_id;
        if (!key || seen.has(key)) continue;
        seen.add(key);
        list.appendChild(createSearchEntryRow(item, filter));
      }
      continuation = page.continuation !== continuation ? (page.continuation || "") : "";
    } catch {
      failed = true;
      // Un fallo no pierde lo ya cargado: se ofrece reintentar.
      sentinel.replaceChildren(actionButton("Reintentar", "retry", () => loadMore(), "pill-btn"));
    }
    loading = false;
    if (failed) return;
    if (!continuation) { stop(); return; }
    sentinel.replaceChildren();
    // Si la lista sigue siendo corta y el final continúa a la vista, se vuelve a evaluar.
    observer.unobserve(sentinel);
    observer.observe(sentinel);
    requestAnimationFrame(checkScroll);
  }
  const observer = new IntersectionObserver(
    (entries) => { if (entries.some((entry) => entry.isIntersecting)) loadMore(); },
    { root: scrollRoot || null, rootMargin: "450px 0px" }
  );
  observer.observe(sentinel);
  scrollRoot?.addEventListener("scroll", checkScroll, { passive: true });
  window.addEventListener("scroll", checkScroll, { passive: true });
  requestAnimationFrame(checkScroll);
}

// --- Fila de Canción (RowItem Desktop) ---
function createTrackRow(track, isOfflineView = false, removeFromPlaylist = null) {
  const row = document.createElement("div");
  row.className = "row-item";
  row.setAttribute("data-track-id", track.id);
  const activeTrack = window.MusicBoxConnect?.getDisplayTrack?.() || state.currentTrack;
  if (activeTrack && activeTrack.id === track.id) {
    row.classList.add("playing");
  }

  const durationStr = formatDuration(track.duration);
  const plays = typeof webTrackPlays === "function" ? webTrackPlays(track) : 0;
  const baseSubtitle = [track.artist || track.subtitle || '', track.album || '', isOfflineView ? (track.format || 'MP3').toString().toUpperCase() : ''].filter(Boolean).join(' · ');

  row.innerHTML = `
    <div class="row-cover-wrap">
      <img src="${escapeHTML(track.thumbnail || 'icons/music.svg')}" class="row-cover" loading="lazy" alt="${escapeHTML(track.title)}" />
    </div>
    <div class="row-details">
      <div class="row-title">${escapeHTML(track.title)}</div>
      <div class="row-subtitle"><span class="row-download-state" hidden></span><span class="row-subtitle-text">${escapeHTML(baseSubtitle)}</span></div>
    </div>
    <span class="row-plays" ${plays > 0 ? '' : 'hidden'} title="${plays} reproducciones"><span class="plays-icon" aria-hidden="true"></span><span class="row-plays-num">${plays}</span></span>
    <div class="row-duration">${durationStr}</div>
    <div class="row-actions">
      <button class="icon-btn fav-btn" title="Favorito">
        <img src="icons/heart.svg" alt="Favorito" />
      </button>
      ${isOfflineView ? `<button class="icon-btn download-btn" title="Eliminar descarga">
        <img src="icons/downloaded.svg" alt="" />
      </button>` : ''}
      <button class="icon-btn more-btn" title="Más opciones">
        <img src="icons/more.svg" alt="Opciones" />
      </button>
    </div>
  `;
  const cover = row.querySelector(".row-cover");
  cover.addEventListener("error", () => { cover.src = "icons/music.svg"; }, { once: true });

  row.addEventListener("click", (e) => {
    if (e.target.closest(".row-actions")) return;
    playTrack(track);
  });

  const favBtn = row.querySelector(".fav-btn");
  storage.isFavorite(track.id).then((isFav) => {
    if (isFav) favBtn.querySelector("img").src = "icons/heart_filled.svg";
  });

  favBtn.addEventListener("click", async (e) => {
    e.stopPropagation();
    const isNowFav = await storage.toggleFavorite(track);
    favBtn.querySelector("img").src = isNowFav ? "icons/heart_filled.svg" : "icons/heart.svg";
    showToast(isNowFav ? "Guardado en Favoritos" : "Eliminado de Favoritos");
    if (state.activeView === "library") loadLibraryView();
  });

  storage.getOfflineTrack(track.id).then(stored => {
    if (!stored?.audioBlob?.size) return;
    const badge = row.querySelector(".row-download-state");
    badge.dataset.source = stored.folder ? "folder" : "downloaded";
    paintTrackDownload(row);
  });
  paintTrackDownload(row);

  const dlBtn = row.querySelector(".download-btn");
  dlBtn?.addEventListener("click", async (e) => {
    e.stopPropagation();
    await storage.removeOfflineTrack(track.id);
    showToast(`Eliminada de descargas: ${track.title}`);
    loadDownloadsView();
  });

  const moreBtn = row.querySelector(".more-btn");
  moreBtn.addEventListener("click", (e) => {
    e.stopPropagation();
    openTrackContextMenu(e, track, removeFromPlaylist);
  });

  row._trackData = track;
  return row;
}

window.refreshVisiblePlayCounts = function () {
  if (typeof webTrackPlays !== "function") return;
  document.querySelectorAll(".row-item").forEach((row) => {
    const t = row._trackData;
    const badge = row.querySelector(".row-plays");
    if (!t || !badge) return;
    const n = webTrackPlays(t);
    badge.hidden = !(n > 0);
    if (n > 0) {
      badge.title = `${n} reproducciones`;
      const numEl = badge.querySelector(".row-plays-num");
      if (numEl) numEl.textContent = String(n);
    }
  });
  document.querySelectorAll(".collection-card").forEach((card) => {
    const col = card._collectionData;
    const badge = card.querySelector(".collection-plays");
    if (!col || !badge || typeof webCollectionPlays !== "function") return;
    const n = webCollectionPlays(col);
    badge.hidden = !(n > 0);
    if (n > 0) {
      const numEl = badge.querySelector(".row-plays-num");
      if (numEl) numEl.textContent = String(n);
    }
  });
  const headerPlays = document.querySelector(".library-heading .collection-plays");
  if (headerPlays && typeof activePlaylist !== "undefined" && activePlaylist && typeof webCollectionPlays === "function") {
    const n = webCollectionPlays(activePlaylist);
    headerPlays.hidden = !(n > 0);
    if (n > 0) {
      const numEl = headerPlays.querySelector(".row-plays-num");
      if (numEl) numEl.textContent = String(n);
    }
  }
};

// --- Vista: Mi Música (Library Desktop) ---
async function loadLibraryView(filter = "songs") {
  activePlaylist = null;
  state.activeView = "library";
  updateActiveNavButton("library");

  const container = document.getElementById("main-content");
  container.innerHTML = `
    <div class="home-section-header">
      <h1 class="page-heading" style="margin-bottom:0;">Mi música</h1>
      <button class="pill-btn-accent" id="new-playlist-top-btn">
        <img src="icons/plus.svg" style="width:16px;height:16px;filter:brightness(0) invert(1);" alt="">
        <span>Nueva Playlist</span>
      </button>
    </div>

    <!-- Barra de Búsqueda en Mi Música (Desktop Main.qml:403) -->
    <div class="home-search-card" style="height:54px;margin-top:14px;">
      <img src="icons/search.svg" style="width:18px;height:18px;opacity:0.6;margin-left:14px;" alt="">
      <input type="text" id="library-search-input" class="home-search-input" placeholder="Buscar en tu música" style="font-size:14px;">
      <button class="search-clear-btn" id="library-search-clear" style="display:none;" title="Limpiar">
        <img src="icons/close.svg" alt="">
      </button>
    </div>

    <!-- Chips de Mi Música: Canciones, Playlists, Favoritas, Descargadas -->
    <div class="search-filter-tabs" style="margin-top:14px;">
      <button class="filter-tab ${filter === 'songs' ? 'active' : ''}" data-lib="songs">Canciones</button>
      <button class="filter-tab ${filter === 'playlists' ? 'active' : ''}" data-lib="playlists">Playlists</button>
      <button class="filter-tab ${filter === 'favorites' ? 'active' : ''}" data-lib="favorites">Favoritas</button>
      <button class="filter-tab ${filter === 'downloads' ? 'active' : ''}" data-lib="downloads">Descargadas</button>
    </div>

    <div class="tracks-list" id="library-content-list" style="margin-top:18px;">
      ${Array(6).fill('<div class="row-item skeleton"></div>').join("")}
    </div>
  `;

  document.querySelectorAll("[data-lib]").forEach((btn) => {
    btn.addEventListener("click", () => {
      loadLibraryView(btn.getAttribute("data-lib"));
    });
  });

  const newPlBtn = document.getElementById("new-playlist-top-btn");
  if (newPlBtn) {
    newPlBtn.addEventListener("click", openNewPlaylistModal);
  }

  const listContainer = document.getElementById("library-content-list");
  const searchInput = document.getElementById("library-search-input");
  const searchClear = document.getElementById("library-search-clear");

  let allLoadedItems = [];

  const renderItems = (items) => {
    const sort = document.getElementById('library-sort')?.value || 'default';
    items = [...items];
    const order = (a, b) => String(a).localeCompare(String(b), document.documentElement.lang, { numeric: true, sensitivity: 'base' });
    if (sort === 'title') items.sort((a,b) => order(a.title || a.name, b.title || b.name));
    if (sort === 'artist') items.sort((a,b) => order(a.artist || '', b.artist || ''));
    if (sort === 'duration') items.sort((a,b) => (a.duration || 0) - (b.duration || 0));
    if (sort === 'recent') items.sort((a,b) => (b.addedAt || b.savedAt || b.createdAt || 0) - (a.addedAt || a.savedAt || a.createdAt || 0));
    if (sort === 'plays') items.sort((a,b) => (b.plays || 0) - (a.plays || 0));
    listContainer.innerHTML = "";
    if (items.length === 0) {
      listContainer.innerHTML = `<div style="padding:40px;color:var(--text-muted);text-align:center;">No se encontraron elementos con este filtro.</div>`;
      return;
    }
    if (filter === "playlists") {
      const grid = document.createElement("div");
      grid.className = "for-you-grid";
      items.forEach((pl) => {
        const card = document.createElement("div");
        card.className = "for-you-card";
        card.innerHTML = `
          <div class="for-you-cover-wrap" style="display:flex;align-items:center;justify-content:center;background:var(--cover-bg);">
            <img src="icons/playlist.svg" style="width:40px;height:40px;opacity:0.7;" alt="">
          </div>
          <div class="for-you-title">${escapeHTML(pl.name)}</div>
          <div class="for-you-artist">${(pl.tracks || []).length} canciones</div>
        `;
        card.addEventListener("click", () => loadPlaylistView(pl));
        grid.appendChild(card);
      });
      listContainer.appendChild(grid);
    } else {
      items.forEach((t) => listContainer.appendChild(createTrackRow(t, filter === "downloads")));
    }
  };

  if (filter === "favorites") {
    allLoadedItems = await storage.getAllFavorites();
  } else if (filter === "downloads") {
    allLoadedItems = await storage.getAllOfflineTracks();
  } else if (filter === "playlists") {
    allLoadedItems = await storage.getAllPlaylists();
  } else {
    const [favs, hist, dls, playlists] = await Promise.all([
      storage.getAllFavorites(),
      storage.getRecentHistory(50),
      storage.getAllOfflineTracks(), storage.getAllPlaylists()
    ]);
    const seen = new Set();
    const songs = [];
    [...dls, ...favs, ...playlists.flatMap(pl => pl.tracks || []), ...hist].forEach((t) => {
      if (t && t.id && !seen.has(t.id)) {
        seen.add(t.id);
        songs.push(t);
      }
    });
    allLoadedItems = songs;
  }

  renderItems(allLoadedItems);
  const toolbar = document.createElement('div'); toolbar.className = 'library-toolbar';
  toolbar.innerHTML = `<label for="library-sort">Ordenar</label><select id="library-sort"><option value="default">Orden original</option><option value="title">Título A–Z</option><option value="artist">Artista A–Z</option><option value="recent">Más recientes</option><option value="plays">Más escuchadas</option><option value="duration">Más cortas</option></select>`;
  listContainer.before(toolbar);
  toolbar.querySelector('select').onchange = () => searchInput.dispatchEvent(new Event('input'));
  toolbar.append(actionButton('Importar canciones', 'plus', importLocalFiles, 'pill-btn'));
  toolbar.append(actionButton('Importar carpeta', 'folder', () => importLocalFiles(true), 'pill-btn'));
  toolbar.append(actionButton('Importar playlist', 'link', importPlaylistDialog, 'pill-btn'));
  const folders = [...new Set(allLoadedItems.map(t => t.folder).filter(Boolean))];
  if (folders.length) {
    const select = document.createElement('select'); select.setAttribute('aria-label', 'Carpeta'); select.id = 'library-folder';
    select.add(new Option('Todas las carpetas', ''));
    folders.forEach(name => select.add(new Option(name, name)));
    select.onchange = () => searchInput.dispatchEvent(new Event('input')); toolbar.append(select);
  }

  // Filtrado en vivo de Mi Música
  searchInput.addEventListener("input", () => {
    const q = searchInput.value.trim().toLowerCase();
    searchClear.style.display = q ? "flex" : "none";
    if (!q) {
      const folder = document.getElementById('library-folder')?.value;
      renderItems(allLoadedItems.filter(t => !folder || t.folder === folder));
    } else {
      const filtered = allLoadedItems.filter((item) => {
        const title = (item.title || item.name || "").toLowerCase();
        const artist = (item.artist || item.subtitle || "").toLowerCase();
        const folder = document.getElementById('library-folder')?.value;
        return (!folder || item.folder === folder) && (title.includes(q) || artist.includes(q));
      });
      renderItems(filtered);
    }
  });

  searchClear.addEventListener("click", () => {
    searchInput.value = "";
    searchClear.style.display = "none";
    renderItems(allLoadedItems);
  });
}

// --- Vista: Descargas (Downloads Desktop) ---
async function loadDownloadsView() {
  state.activeView = "downloads";
  updateActiveNavButton("downloads");

  const container = document.getElementById("main-content");
  container.innerHTML = `
    <div class="home-section-header">
      <div class="home-section-title-wrap">
        <h1 class="page-heading" style="margin-bottom:2px;">Descargas</h1>
        <span class="home-section-subtitle">Música disponible sin conexión (100% Offline)</span>
      </div>
      <div class="offline-pill" id="storage-quota-pill">Calculando...</div>
    </div>

    <div class="tracks-list" id="downloads-content-list" style="margin-top:20px;">
      ${Array(4).fill('<div class="row-item skeleton"></div>').join("")}
    </div>
  `;
  renderDownloadJobs();
  const options = document.createElement('div'); options.className = 'library-toolbar';
  options.innerHTML = `<label for="download-format">Formato</label><select id="download-format"><option value="mp3">MP3</option><option value="mp4">MP4</option></select><label for="download-quality">Calidad</label><select id="download-quality"></select>`;
  document.getElementById('downloads-content-list').before(options);
  const formatSelect = options.querySelector('#download-format'), qualitySelect = options.querySelector('#download-quality');
  const updateQuality = () => {
    const values = formatSelect.value === 'mp3' ? [128,192,256,320] : [360,480,720,1080];
    if (!values.includes(state.downloadQuality)) state.downloadQuality = formatSelect.value === 'mp3' ? 192 : 720;
    qualitySelect.replaceChildren(...values.map(n => new Option(n + (formatSelect.value === 'mp3' ? ' kbps' : 'p'), n)));
    qualitySelect.value = state.downloadQuality;
  };
  formatSelect.value = state.downloadFormat; updateQuality();
  const saveDownloadPreference = () => {
    localStorage.setItem('musicbox_download_format',state.downloadFormat);localStorage.setItem('musicbox_download_quality',state.downloadQuality);
    dirtyPreferences.autoFormat=state.downloadFormat.toUpperCase();dirtyPreferences[state.downloadFormat==='mp3'?'quality_mp3':'quality_mp4']=state.downloadQuality+(state.downloadFormat==='mp3'?' kbps':'p');scheduleCloudSave();
  };
  formatSelect.onchange = () => { state.downloadFormat = formatSelect.value; updateQuality(); saveDownloadPreference(); };
  qualitySelect.onchange = () => { state.downloadQuality = Number(qualitySelect.value); saveDownloadPreference(); };

  const tracks = await storage.getAllOfflineTracks();
  const listContainer = document.getElementById("downloads-content-list");
  const quotaPill = document.getElementById("storage-quota-pill");

  let totalBytes = 0;
  tracks.forEach((t) => {
    totalBytes += t.sizeBytes || 0;
  });
  const mbUsed = (totalBytes / (1024 * 1024)).toFixed(1);
  quotaPill.textContent = `${tracks.length} canciones · ${mbUsed} MB`;

  listContainer.innerHTML = "";
  if (tracks.length === 0) {
    listContainer.innerHTML = `
      <div style="padding:50px;color:var(--text-muted);text-align:center;">
        <img src="icons/download.svg" style="width:48px;height:48px;opacity:0.3;margin-bottom:12px;" alt="" />
        <div style="font-size:16px;font-weight:700;color:var(--text-primary);margin-bottom:6px;">No hay música descargada</div>
        <div>Descarga canciones usando el botón de flecha hacia abajo en cualquier pista para escucharlas sin conexión.</div>
      </div>
    `;
    return;
  }

  tracks.forEach((t) => listContainer.appendChild(createTrackRow(t, true)));
}

// --- Vista: Historial (History Desktop) ---
async function loadHistoryView() {
  state.activeView = "history";
  updateActiveNavButton("history");

  const container = document.getElementById("main-content");
  container.innerHTML = `
    <div class="home-section-header">
      <div class="home-section-title-wrap">
        <h1 class="page-heading" style="margin-bottom:2px;">Historial</h1>
        <span class="home-section-subtitle">Tus reproducciones recientes</span>
      </div>
      <button class="pill-btn-danger" id="clear-hist-btn">
        <img src="icons/trash.svg" style="width:14px;height:14px;" alt="">
        <span>Limpiar historial</span>
      </button>
    </div>

    <div class="tracks-list" id="history-content-list" style="margin-top:20px;">
      ${Array(6).fill('<div class="row-item skeleton"></div>').join("")}
    </div>
  `;

  document.getElementById("clear-hist-btn").addEventListener("click", async () => {
    if (await confirmAction('Limpiar historial', '¿Seguro que deseas borrar el historial de reproducción?')) {
      await storage.clearHistory();
      loadHistoryView('plays');
    }
  });

  const history = await storage.getRecentHistory(60);
  const listContainer = document.getElementById("history-content-list");
  listContainer.innerHTML = "";

  if (history.length === 0) {
    listContainer.innerHTML = `<div style="padding:40px;color:var(--text-muted);text-align:center;">No hay reproducciones recientes registradas.</div>`;
    return;
  }

  history.forEach((t) => listContainer.appendChild(createTrackRow(t)));
}

// --- Vista: Página de Artista (Desktop Parity) ---
async function loadArtistView(browseId, name, photo = "") {
  const container = document.getElementById("main-content");
  container.innerHTML = `
    <article class="artist-profile">
    <button class="icon-btn artist-profile-back" id="artist-back-btn" title="Volver" aria-label="Volver">
      <img src="icons/back.svg" alt="">
    </button>

    <header class="artist-page-header">
      <img src="${escapeHTML(photo || 'logo_complete.png')}" class="artist-header-avatar" id="artist-avatar" alt="" />
      <div class="artist-header-info">
        <h1 class="artist-header-name" id="artist-name">${escapeHTML(name)}</h1>
        <div class="artist-header-subs" id="artist-subs"></div>
      </div>
      <div class="artist-header-actions" id="artist-actions" hidden>
        <button class="pill-btn-accent" id="artist-play-all-btn" hidden>
          <img src="icons/play.svg" alt="">
          <span>Reproducir</span>
        </button>
      </div>
    </header>

    <div class="home-section">
      <div class="home-section-header">
        <h2 class="home-section-title" id="artist-songs-title">Canciones más escuchadas</h2>
      </div>
      <div class="tracks-list" id="artist-top-songs">
        ${Array(5).fill('<div class="row-item skeleton"></div>').join("")}
      </div>
    </div>

    <div class="home-section" id="artist-albums-section" style="display:none;">
      <div class="home-section-header">
        <span class="home-section-title">Álbumes</span>
      </div>
      <div class="albums-scroll-row" id="artist-albums-row"></div>
    </div>

    <div class="home-section" id="artist-singles-section" style="display:none;">
      <div class="home-section-header">
        <span class="home-section-title">Sencillos y EPs</span>
      </div>
      <div class="albums-scroll-row" id="artist-singles-row"></div>
    </div>
    </article>
  `;

  const profile = container.firstElementChild;
  container.scrollTop = 0;
  const avatar = profile.querySelector("#artist-avatar");
  avatar.addEventListener("error", () => {
    if (avatar.getAttribute("src") !== "logo_complete.png") avatar.src = "logo_complete.png";
  });
  const topContainer = profile.querySelector("#artist-top-songs");
  const trackRow = track => {
    const row = createTrackRow(track);
    if (!(Number(track.duration) > 0)) row.querySelector(".row-duration").textContent = "";
    return row;
  };
  profile.querySelector("#artist-back-btn").addEventListener("click", () => {
    loadHomeView();
  });

  try {
    const resp = await fetch(apiUrl(`api/artist/${browseId}`));
    if (!resp.ok) throw new Error(`HTTP ${resp.status}`);
    const data = await resp.json();
    if (!profile.isConnected) return;

    if (data.photo) avatar.src = data.photo;
    if (data.name) document.getElementById("artist-name").textContent = data.name;
    document.getElementById("artist-subs").textContent = data.subscribers ? `${data.subscribers} suscriptores` : "";

    const playAllBtn = document.getElementById("artist-play-all-btn");
    const actions = profile.querySelector("#artist-actions");
    if (data.songs_playlist) {
      const all = actionButton('Todas las canciones', '', async () => {
        all.disabled = true;
        try {
          const response = await fetch(apiUrl(`api/playlist/${encodeURIComponent(data.songs_playlist)}`));
          if (!response.ok) throw new Error();
          const tracks = await response.json();
          if (!profile.isConnected) return;
          if (!tracks.length) throw new Error("Empty artist playlist");
          topContainer.replaceChildren(...tracks.map(trackRow));
          profile.querySelector("#artist-songs-title").textContent = "Todas las canciones";
        } catch { if (profile.isConnected) showToast('No se pudieron cargar las canciones. Reintenta.'); }
        finally { all.disabled = false; }
      }, 'pill-btn');
      playAllBtn.after(all);
      actions.hidden = false;
    }
    if (data.top_songs && data.top_songs.length > 0) {
      actions.hidden = false;
      playAllBtn.hidden = false;
      playAllBtn.onclick = () => {
        if (window.MusicBoxConnect?.isControllingRemote()) {
          window.MusicBoxConnect.handleRemotePlayTrack(data.top_songs[0], data.top_songs, 0, {
            sourceType: "artist",
            sourceName: data.name || name || ""
          });
          return;
        }
        const first = setPlaybackQueue(data.top_songs, 0);
        if (first) playTrack(first, true);
      };
    }

    // Top canciones
    topContainer.replaceChildren(...(data.top_songs || []).map(trackRow));
    if (!topContainer.childElementCount) topContainer.textContent = "No hay canciones destacadas.";

    // Álbumes
    if (data.albums && data.albums.length > 0) {
      document.getElementById("artist-albums-section").style.display = "block";
      const albRow = document.getElementById("artist-albums-row");
      albRow.innerHTML = "";
      data.albums.forEach((alb) => {
        const card = document.createElement("div");
        card.className = "album-card";
        card.innerHTML = `
          <img src="${escapeHTML(alb.thumbnail)}" class="album-cover" loading="lazy" alt="${escapeHTML(alb.title)}" />
          <div class="album-title">${escapeHTML(alb.title)}</div>
          <div class="album-subtitle">${alb.year || ''}</div>
        `;
        card.addEventListener("click", () => loadAlbumView(alb.browse_id));
        albRow.appendChild(card);
      });
    }

    // Sencillos
    if (data.singles && data.singles.length > 0) {
      document.getElementById("artist-singles-section").style.display = "block";
      const sngRow = document.getElementById("artist-singles-row");
      sngRow.innerHTML = "";
      data.singles.forEach((sng) => {
        const card = document.createElement("div");
        card.className = "album-card";
        card.innerHTML = `
          <img src="${escapeHTML(sng.thumbnail)}" class="album-cover" loading="lazy" alt="${escapeHTML(sng.title)}" />
          <div class="album-title">${escapeHTML(sng.title)}</div>
          <div class="album-subtitle">${sng.year || 'Sencillo'}</div>
        `;
        card.addEventListener("click", () => loadAlbumView(sng.browse_id));
        sngRow.appendChild(card);
      });
    }
  } catch (err) {
    if (!profile.isConnected) return;
    topContainer.textContent = "No se pudo cargar el artista.";
    console.error("Error al cargar artista:", err);
  }
}

// --- Vista: Página de Álbum (Desktop Parity) ---
async function loadAlbumView(browseId) {
  const container = document.getElementById("main-content");
  container.innerHTML = `
    <button class="icon-btn" id="album-back-btn" style="margin-bottom:16px;" title="Volver">
      <img src="icons/back.svg" alt="Volver">
    </button>

    <div class="artist-page-header">
      <img src="logo_complete.png" class="album-cover" id="album-cover-img" style="width:140px;height:140px;border-radius:16px;" />
      <div class="artist-header-info">
        <h1 class="artist-header-name" id="album-title">Cargando álbum...</h1>
        <div class="artist-header-subs" id="album-meta"></div>
        <div style="margin-top:10px;">
          <button class="pill-btn-accent" id="album-play-all-btn" style="display:none;">
            <img src="icons/play.svg" style="width:16px;height:16px;filter:brightness(0) invert(1);" alt="">
            <span>Reproducir álbum</span>
          </button>
        </div>
      </div>
    </div>

    <div class="tracks-list" id="album-tracks-list" style="margin-top:20px;">
      ${Array(6).fill('<div class="row-item skeleton"></div>').join("")}
    </div>
  `;

  document.getElementById("album-back-btn").addEventListener("click", () => {
    loadHomeView();
  });

  try {
    const resp = await fetch(apiUrl(`api/album/${browseId}`));
    const data = await resp.json();

    if (data.thumbnail) document.getElementById("album-cover-img").src = data.thumbnail;
    document.getElementById("album-title").textContent = data.title;
    document.getElementById("album-meta").textContent = `${data.artist || ''} · ${data.year || ''}`;

    const playAllBtn = document.getElementById("album-play-all-btn");
    if (data.tracks && data.tracks.length > 0) {
      playAllBtn.style.display = "inline-flex";
      playAllBtn.onclick = () => {
        if (window.MusicBoxConnect?.isControllingRemote()) {
          window.MusicBoxConnect.handleRemotePlayTrack(data.tracks[0], data.tracks, 0, {
            sourceType: "album",
            sourceName: data.title || ""
          });
          return;
        }
        const first = setPlaybackQueue(data.tracks, 0);
        if (first) playTrack(first, true);
      };
    }

    const list = document.getElementById("album-tracks-list");
    list.innerHTML = "";
    (data.tracks || []).forEach((t) => {
      list.appendChild(createTrackRow(t));
    });
  } catch (err) {
    console.error("Error al cargar álbum:", err);
  }
}

async function loadOnlinePlaylistView(browseId, fallback = {}) {
  const container = document.getElementById("main-content");
  container.innerHTML = `
    <button class="icon-btn" id="online-pl-back-btn" style="margin-bottom:16px;" title="Volver">
      <img src="icons/back.svg" alt="Volver">
    </button>

    <div class="artist-page-header">
      <img src="${escapeHTML(fallback.thumbnail || 'logo_complete.png')}" class="album-cover" id="online-pl-cover-img" style="width:140px;height:140px;border-radius:16px;" />
      <div class="artist-header-info">
        <h1 class="artist-header-name" id="online-pl-title">${escapeHTML(fallback.title || 'Cargando playlist...')}</h1>
        <div class="artist-header-subs" id="online-pl-meta">${escapeHTML(fallback.artist || '')}</div>
        <div style="margin-top:10px;">
          <button class="pill-btn-accent" id="online-pl-play-all-btn" style="display:none;">
            <img src="icons/play.svg" style="width:16px;height:16px;filter:brightness(0) invert(1);" alt="">
            <span>Reproducir playlist</span>
          </button>
        </div>
      </div>
    </div>

    <div class="tracks-list" id="online-pl-tracks-list" style="margin-top:20px;">
      ${Array(6).fill('<div class="row-item skeleton"></div>').join("")}
    </div>
  `;

  document.getElementById("online-pl-back-btn").addEventListener("click", () => {
    loadHomeView();
  });

  try {
    const resp = await fetch(apiUrl(`api/playlist-page/${encodeURIComponent(browseId)}`));
    const data = await resp.json();

    if (data.thumbnail) document.getElementById("online-pl-cover-img").src = data.thumbnail;
    if (data.title) document.getElementById("online-pl-title").textContent = data.title;
    const meta = [data.artist || fallback.artist || '', data.year || ''].filter(Boolean).join(' · ');
    if (meta) document.getElementById("online-pl-meta").textContent = meta;

    const playAllBtn = document.getElementById("online-pl-play-all-btn");
    if (data.tracks && data.tracks.length > 0) {
      playAllBtn.style.display = "inline-flex";
      playAllBtn.onclick = () => {
        if (window.MusicBoxConnect?.isControllingRemote()) {
          window.MusicBoxConnect.handleRemotePlayTrack(data.tracks[0], data.tracks, 0, {
            sourceType: "playlist",
            sourceName: data.title || fallback.title || ""
          });
          return;
        }
        const first = setPlaybackQueue(data.tracks, 0);
        if (first) playTrack(first, true);
      };
    }

    const list = document.getElementById("online-pl-tracks-list");
    list.innerHTML = "";
    (data.tracks || []).forEach((t) => {
      list.appendChild(createTrackRow(t));
    });
  } catch (err) {
    console.error("Error al cargar playlist:", err);
  }
}

// --- Vista: Playlist Detalle ---
function loadPlaylistView(playlist) {
  const container = document.getElementById("main-content");
  container.innerHTML = `
    <button class="icon-btn" id="playlist-back-btn" style="margin-bottom:16px;" title="Volver">
      <img src="icons/back.svg" alt="Volver">
    </button>
    <div class="home-section-header">
      <div class="home-section-title-wrap">
        <h1 class="page-heading" style="margin-bottom:2px;">${escapeHTML(playlist.name)}</h1>
        <span class="home-section-subtitle">${(playlist.tracks || []).length} canciones</span>
      </div>
      <button class="pill-btn-accent" id="playlist-play-btn" ${(!playlist.tracks || playlist.tracks.length === 0) ? 'disabled' : ''}>
        <img src="icons/play.svg" style="width:16px;height:16px;filter:brightness(0) invert(1);" alt="">
        <span>Reproducir</span>
      </button>
    </div>
    <div class="tracks-list" id="playlist-tracks-list" style="margin-top:20px;"></div>
  `;

  document.getElementById("playlist-back-btn").addEventListener("click", () => {
    loadLibraryView("playlists");
  });

  const playBtn = document.getElementById("playlist-play-btn");
  if (playlist.tracks && playlist.tracks.length > 0) {
    playBtn.onclick = () => {
      if (window.MusicBoxConnect?.isControllingRemote()) {
        window.MusicBoxConnect.handleRemotePlayTrack(playlist.tracks[0], playlist.tracks, 0, {
          sourceType: playlist.kind || "playlist",
          sourceName: playlist.name || ""
        });
        return;
      }
      const first = setPlaybackQueue(playlist.tracks, 0);
      if (first) playTrack(first, true);
    };
  }

  const list = document.getElementById("playlist-tracks-list");
  if (!playlist.tracks || playlist.tracks.length === 0) {
    list.innerHTML = `<div style="padding:40px;color:var(--text-muted);text-align:center;">Playlist vacía. Agrega canciones usando el menú de 3 puntos.</div>`;
    return;
  }

  playlist.tracks.forEach((t) => {
    list.appendChild(createTrackRow(t));
  });
}

// ==========================================================================
// UI del Reproductor Inferior
// ==========================================================================
function updatePlayerBarUI(track) {
  const thumbnail = document.getElementById("player-thumb");
  const original = track.thumbnail || "logo_complete.png";
  const fullSize = sizedArtwork(original, artworkPreferences.staticArtworkQuality);
  thumbnail.onerror = fullSize === original ? null : () => {
    thumbnail.onerror = null;
    thumbnail.src = original;
  };
  thumbnail.src = fullSize;
  document.getElementById("player-title").textContent = track.title;
  document.getElementById("player-artist").textContent = `${track.artist || ''}${track.album ? ' · ' + track.album : ''}`;
  document.getElementById("total-time").textContent = formatDuration(track.duration);

  storage.isFavorite(track.id).then((isFav) => {
    document.getElementById("player-fav-btn").querySelector("img").src = isFav ? "icons/heart_filled.svg" : "icons/heart.svg";
  });

  highlightPlayingTracks();
  renderSideQueue();
}

function highlightPlayingTracks() {
  const active = window.MusicBoxConnect?.getDisplayTrack?.() || state.currentTrack;
  document.querySelectorAll(".row-item").forEach((el) => {
    el.classList.toggle("playing", Boolean(active && el.getAttribute("data-track-id") === active.id));
  });
  document.querySelectorAll(".for-you-card").forEach((el) => {
    el.classList.toggle("playing", Boolean(active && el.getAttribute("data-track-id") === active.id));
  });
}

function updatePlayPauseButton() {
  const icon = document.getElementById("play-pause-icon");
  icon.src = state.isPlaying ? "icons/pause.svg" : "icons/play.svg";
  document.getElementById('play-pause-btn').setAttribute('aria-label', state.isPlaying ? 'Pausar' : 'Reproducir');
}

function updateProgress(current, duration) {
  // Mientras se arrastra la barra, el usuario manda: el bucle de sincronización no la pisa.
  if (state.scrubbing) return;
  // En plena mezcla los tiempos y la barra siguen a la canción que sale hasta que termina.
  if (typeof outgoingAudio !== 'undefined' && outgoingAudio && Number.isFinite(outgoingAudio.duration)) {
    current = outgoingAudio.currentTime; duration = outgoingAudio.duration;
  }
  const currentText = formatDuration(current);
  const currentEl = document.getElementById("current-time");
  if (currentEl && currentEl.textContent !== currentText) currentEl.textContent = currentText;
  const wrap = document.getElementById('progress-wrap');
  const maxVal = String(duration || 0);
  const nowVal = String(Math.round(current));
  if (wrap) {
    if (wrap.getAttribute('aria-valuemax') !== maxVal) wrap.setAttribute('aria-valuemax', maxVal);
    if (wrap.getAttribute('aria-valuenow') !== nowVal) wrap.setAttribute('aria-valuenow', nowVal);
  }
  const fill = document.getElementById("progress-fill");
  if (duration > 0) {
    const totalText = formatDuration(duration);
    const totalEl = document.getElementById("total-time");
    if (totalEl && totalEl.textContent !== totalText) totalEl.textContent = totalText;
    const percent = Number.isFinite(current) ? Math.max(0, Math.min(100, (current / duration) * 100)) : 0;
    const widthVal = `${percent}%`;
    if (fill && fill.style.width !== widthVal) fill.style.width = widthVal;
  } else if (fill && fill.style.width !== '0%') fill.style.width = '0%';
}

/** La insignia "Offline" se retiró del reproductor: la fuente de reproducción no es información que el usuario necesite. */
function showOfflineIndicator() {}

function renderQueue() {
  const list = document.getElementById("queue-body");
  list.innerHTML = "";

  if (state.queue.length === 0) {
    list.innerHTML = `<div style="color:var(--text-muted);text-align:center;padding:30px;">La cola está vacía</div>`;
    return;
  }

  state.queue.forEach((track, idx) => {
    const row = document.createElement("div");
    row.className = `row-item ${idx === state.queueIndex ? 'playing' : ''}`;
    row.style.height = "56px";
    row.style.padding = "6px 12px";
    row.innerHTML = `
      <div class="row-cover-wrap" style="width:40px;height:40px;min-width:40px;">
        <img src="${escapeHTML(track.thumbnail)}" class="row-cover" loading="lazy" />
      </div>
      <div class="row-details">
        <div class="row-title" style="font-size:13px;">${escapeHTML(track.title)}</div>
        <div class="row-subtitle" style="font-size:11px;">${escapeHTML(track.artist || '')}</div>
      </div>
    `;
    row.addEventListener("click", () => {
      state.queueIndex = idx;
      playTrack(track, true);
    });
    list.appendChild(row);
  });
  renderSideQueue();
}

// «A continuación»: refleja el orden real que sonará según Aleatorio y Repetir (local o remoto).
function renderSideQueue() {
  const container = document.getElementById("side-queue");
  const titleEl = document.getElementById("side-queue-title");
  const list = document.getElementById("side-queue-list");
  if (!container || !list) return;
  const connect = window.MusicBoxConnect;
  const remoteMode = Boolean(connect?.isControllingRemote?.());
  const displayQueue = remoteMode ? connect.getDisplayQueue() : state.queue;
  const displayQueueIndex = remoteMode ? connect.getDisplayQueueIndex() : state.queueIndex;
  const displayRepeat = remoteMode ? connect.getDisplayRepeatMode() : state.repeatMode;
  const displayShuffle = remoteMode ? connect.getDisplayShuffle() : state.isShuffle;
  const upcoming = computeUpcomingEntries(displayQueue, displayQueueIndex, displayRepeat, 30);
  list.textContent = "";
  container.hidden = upcoming.length === 0;
  if (titleEl) {
    const t = (text) => (typeof window.translateText === "function" ? window.translateText(text) : text);
    const badges = [];
    if (displayShuffle) badges.push(t("Aleatorio"));
    if (displayRepeat === "one") badges.push(t("Repetir canción"));
    else if (displayRepeat === "all") badges.push(t("Repetir cola"));
    titleEl.innerHTML = `<span class="side-queue-heading">${escapeHTML(t("A continuación"))}</span>${
      badges.length
        ? `<span class="side-queue-badges">${badges.map((label) => `<span class="side-queue-badge">${escapeHTML(label)}</span>`).join("")}</span>`
        : ""
    }`;
  }
  if (!upcoming.length) return;
  upcoming.forEach((entry) => {
    const track = entry.track;
    if (!track) return;
    const item = document.createElement("div");
    item.className = "side-queue-item" + (entry.repeating ? " is-repeating" : "");
    item.innerHTML = `
      <img src="${escapeHTML(track.thumbnail || "logo_complete.png")}" alt="" loading="lazy" />
      <div class="side-queue-meta">
        <div class="side-queue-name">${escapeHTML(track.title || "")}</div>
        <div class="side-queue-artist">${escapeHTML(track.artist || "")}</div>
      </div>
      ${entry.repeating ? `<span class="side-queue-repeat-icon" aria-hidden="true"></span>` : ""}`;
    item.addEventListener("click", () => {
      if (entry.repeating) {
        seekTo(0);
        const playingNow = remoteMode ? Boolean(connect?.getControlledDevice?.()?.isPlaying) : state.isPlaying;
        if (!playingNow) togglePlayPause();
        return;
      }
      if (remoteMode && connect?.handleRemotePlayQueueIndex?.(entry.index)) return;
      if (entry.index >= 0 && entry.index < state.queue.length) {
        state.queueIndex = entry.index;
        playTrack(state.queue[entry.index], true);
      }
    });
    list.appendChild(item);
  });
}

// ==========================================================================
// Menú Contextual de Pista
// ==========================================================================
function openTrackContextMenu(e, track, removeFromPlaylist = null) {
  state.contextMenuTrack = track;
  const menu = document.getElementById("track-context-menu");

  storage.isFavorite(track.id).then((isFav) => {
    document.getElementById("ctx-fav-icon").src = isFav ? "icons/heart_filled.svg" : "icons/heart.svg";
    document.getElementById("ctx-fav-text").textContent = isFav ? "Quitar de favoritas" : "Agregar a favoritas";
  });

  // Como en Windows, Reproducir/Pausar y Crossfade solo están en el menú «Más opciones» del reproductor.
  const fromPlayer = !!e.currentTarget?.closest("#bottom-player");
  const play = document.getElementById("ctx-play");
  const activeTrack = window.MusicBoxConnect?.getDisplayTrack?.() || state.currentTrack;
  const activePlaying = window.MusicBoxConnect?.isControllingRemote?.()
    ? Boolean(window.MusicBoxConnect.getControlledDevice?.()?.isPlaying)
    : state.isPlaying;
  const current = activeTrack?.id === track.id;
  const canPause = current && activePlaying;
  play.hidden = !fromPlayer;
  play.querySelector("span").textContent = canPause ? "Pausar" : "Reproducir";
  play.querySelector("img").src = canPause ? "icons/pause.svg" : "icons/play.svg";
  play.onclick = () => { closeTrackContextMenu(); if (current) togglePlayPause(); else playTrack(track); };
  const crossfade = document.getElementById("crossfade-menu-toggle");
  if (crossfade) crossfade.hidden = !fromPlayer;
  const remove = document.getElementById("ctx-remove-playlist");
  if (remove) {
    remove.hidden = !removeFromPlaylist;
    remove.onclick = () => { closeTrackContextMenu(); removeFromPlaylist?.(); };
  }
  const move = document.getElementById("ctx-move-playlist");
  if (move) {
    move.hidden = !removeFromPlaylist?.playlistId;
    move.onclick = () => { closeTrackContextMenu(); openAddToPlaylistModal(track, removeFromPlaylist); };
  }
  const download = document.getElementById("ctx-download");
  download.hidden = !/^[A-Za-z0-9_-]{11}$/.test(track.id);
  const downloadDisabled = !state.webDownloadsEnabled;
  download.classList.toggle("disabled", downloadDisabled);
  download.setAttribute("aria-disabled", String(downloadDisabled));
  download.title = downloadDisabled ? WEB_DOWNLOADS_DISABLED_MSG : "Descargar canción";
  const downloadBadge = document.getElementById("ctx-download-badge");
  if (downloadBadge) downloadBadge.hidden = !downloadDisabled;
  const deleteFromDevice = document.getElementById("ctx-delete-device");
  if (deleteFromDevice) {
    deleteFromDevice.hidden = true;
    deleteFromDevice.onclick = () => { closeTrackContextMenu(); deleteTrackFromDevice(track); };
  }
  menu.style.display = "block";
  const triggerElement = e.currentTarget, pointer = { x: e.clientX, y: e.clientY };
  const place = () => {
    const rect = menu.getBoundingClientRect();
    const trigger = triggerElement?.getBoundingClientRect();
    const left = trigger ? trigger.right - rect.width : pointer.x;
    const below = trigger ? trigger.bottom + 4 : pointer.y;
    const above = (trigger?.top ?? pointer.y) - rect.height - 4;
    const x = Math.max(12, Math.min(window.innerWidth - rect.width - 12, left));
    const y = Math.max(12, below + rect.height <= window.innerHeight - 12 ? below : above);
    menu.style.left = `${x}px`;
    menu.style.top = `${y}px`;
  };
  place();
  // «Eliminar del dispositivo» solo aparece si la canción tiene una copia guardada en este navegador.
  storage.getOfflineTrack(track.id).then((stored) => {
    if (!deleteFromDevice || state.contextMenuTrack !== track || menu.style.display !== "block") return;
    deleteFromDevice.hidden = !stored;
    place();
  }).catch(() => {});
}

async function deleteTrackFromDevice(track) {
  const stored = await storage.getOfflineTrack(track.id);
  if (!stored) return;
  const local = !/^[A-Za-z0-9_-]{11}$/.test(track.id);
  const accepted = await confirmAction("Eliminar del dispositivo", local
    ? "Se eliminará el archivo guardado en este navegador y se quitará de tus playlists."
    : "Se eliminará la copia guardada en este navegador. La canción seguirá en tus playlists.");
  if (!accepted) return;
  await storage.removeOfflineTrack(track.id);
  if (local) {
    for (const playlist of await storage.getAllPlaylists()) {
      if (!(playlist.tracks || []).some((item) => item.id === track.id)) continue;
      playlist.tracks = playlist.tracks.filter((item) => item.id !== track.id);
      await storage.savePlaylist(playlist);
    }
    if (await storage.isFavorite(track.id)) await storage.toggleFavorite(track);
  }
  showToast(`Eliminada del dispositivo: ${track.title}`);
  if (local || state.activeView === "downloads") {
    if (state.activeView === "downloads") loadDownloadsView();
    else if (state.activeView === "library") loadLibraryView();
    return;
  }
  document.querySelectorAll(`.row-item[data-track-id="${CSS.escape(track.id)}"] .row-download-state`).forEach((badge) => {
    delete badge.dataset.source;
  });
  scheduleDownloadFeedback();
}

function closeTrackContextMenu() {
  const menu = document.getElementById("track-context-menu");
  if (menu) menu.style.display = "none";
}

document.addEventListener("click", (e) => {
  if (!e.target.closest("#track-context-menu") && !e.target.closest(".more-btn")) {
    closeTrackContextMenu();
  }
});

document.addEventListener("keydown", (e) => {
  if (e.key !== "Escape" || document.getElementById("track-context-menu").style.display !== "block") return;
  closeTrackContextMenu();
  e.stopImmediatePropagation();
});

// ==========================================================================
// Setup Listeners y Controles Globales
// ==========================================================================
function setupUIListeners() {
  // Toggle del Sidebar Flotante (Desktop Parity)
  const sidebarToggleBtn = document.getElementById("sidebar-toggle-btn");
  const sidebar = document.getElementById("app-sidebar");
  sidebarToggleBtn.addEventListener("click", () => {
    state.sidebarCollapsed = !state.sidebarCollapsed;
    sidebar.classList.toggle("collapsed", state.sidebarCollapsed);
    localStorage.setItem("musicbox_sidebar_collapsed", state.sidebarCollapsed ? "true" : "false");

    const toggleIcon = document.getElementById("sidebar-toggle-icon");
    if (state.sidebarCollapsed) {
      toggleIcon.src = "icons/sidebar_expand.svg";
      sidebarToggleBtn.title = "Expandir panel";
    } else {
      toggleIcon.src = "icons/sidebar_collapse.svg";
      sidebarToggleBtn.title = "Contraer panel";
    }
  });

  // Navegación Sidebar (Inicio, Mi música, Descargas, Historial)
  document.getElementById("nav-home").addEventListener("click", loadHomeView);
  document.getElementById("nav-library").addEventListener("click", () => loadLibraryView("songs"));
  document.getElementById("nav-downloads").addEventListener("click", loadDownloadsView);
  document.getElementById("nav-history").addEventListener("click", loadHistoryView);

  // Logo BrandMark click vuelve a inicio
  document.getElementById("brand-mark").addEventListener("click", loadHomeView);

  // Reproductor Controles
  document.getElementById("play-pause-btn").addEventListener("click", togglePlayPause);
  document.getElementById("next-btn").addEventListener("click", playNext);
  document.getElementById("prev-btn").addEventListener("click", playPrevious);

  // Barra de Progreso Seek: se arrastra (ratón, dedo o lápiz) con vista previa inmediata y se busca al soltar.
  const progressWrap = document.getElementById("progress-wrap");
  const scrubDuration = () => {
    const remote = window.MusicBoxConnect?.getControlledDevice();
    return remote
      ? Number(remote.durationMs || remote.track?.durationMs || 0) / 1000
      : (Number.isFinite(audio.duration) ? audio.duration : state.currentTrack?.duration || 0);
  };
  bindDragSlider(progressWrap, {
    step: 5,
    onInput(fraction) {
      const duration = scrubDuration();
      if (!(duration > 0)) return;
      state.scrubbing = true;
      const fill = document.getElementById("progress-fill");
      if (fill) fill.style.width = `${fraction * 100}%`;
      const currentEl = document.getElementById("current-time");
      if (currentEl) currentEl.textContent = formatDuration(fraction * duration);
    },
    onCommit(fraction) {
      state.scrubbing = false;
      const duration = scrubDuration();
      if (fraction !== null && duration > 0) {
        seekTo(fraction * duration);
        updateProgress(fraction * duration, duration);
      }
    }
  });

  // Control de Volumen: también se arrastra, con respuesta inmediata (y sin saturar a un dispositivo remoto).
  const volumeWrap = document.getElementById("volume-wrap");
  const setVolumeFraction = (vol, final) => {
    if (window.MusicBoxConnect?.getControlledDevice()) {
      updateVolumeUI(vol, vol === 0);
      if (final) window.MusicBoxConnect.handleRemoteVolume(vol);
      return;
    }
    if (vol > 0) state.volume = vol;
    state.isMuted = vol === 0;
    audio.volume = vol;
    updateVolumeUI(vol, state.isMuted);
    if (final) window.MusicBoxConnect?.schedulePublish(250);
  };
  bindDragSlider(volumeWrap, {
    step: 5,
    onInput(fraction) { setVolumeFraction(fraction, false); },
    onCommit(fraction) {
      if (fraction !== null) setVolumeFraction(fraction, true);
      else if (window.MusicBoxConnect?.getControlledDevice()) window.MusicBoxConnect.renderUI();
      else window.MusicBoxConnect?.schedulePublish(250);
    }
  });

  document.getElementById("mute-btn").addEventListener("click", () => {
    if (window.MusicBoxConnect?.handleRemoteMute()) return;
    state.isMuted = !state.isMuted;
    audio.volume = state.isMuted ? 0 : state.volume;
    updateVolumeUI(state.volume, state.isMuted);
    window.MusicBoxConnect?.schedulePublish(180);
  });

  // Aleatorio y Repetición
  const shuffleBtn = document.getElementById("shuffle-btn");
  shuffleBtn.addEventListener("click", () => {
    if (window.MusicBoxConnect?.handleRemoteShuffle()) return;
    applyShuffleState(!state.isShuffle);
    window.MusicBoxConnect?.schedulePublish(180);
  });

  const repeatBtn = document.getElementById("repeat-btn");
  repeatBtn.addEventListener("click", () => {
    if (window.MusicBoxConnect?.handleRemoteRepeat()) return;
    const nextMode = state.repeatMode === "off" ? "all" : (state.repeatMode === "all" ? "one" : "off");
    applyRepeatMode(nextMode);
    window.MusicBoxConnect?.schedulePublish(180);
  });
  window.MusicBoxConnect?.bindUI();

  // En pantallas anchas el reproductor pasa a la derecha y la barra inferior desaparece.
  const sidePlayerQuery = window.matchMedia("(min-width: 1200px)");
  const syncPlayerSide = () => {
    const side = sidePlayerQuery.matches;
    if (document.body.classList.contains("player-side") === side) return;
    document.body.classList.toggle("player-side", side);
    const bar = document.getElementById("bottom-player");
    if (bar) {
      bar.classList.remove("player-switch");
      void bar.offsetWidth;
      bar.classList.add("player-switch");
    }
  };
  if (sidePlayerQuery.addEventListener) sidePlayerQuery.addEventListener("change", syncPlayerSide);
  else if (sidePlayerQuery.addListener) sidePlayerQuery.addListener(syncPlayerSide);
  syncPlayerSide();


  // Cajones de Letras y Cola
  const lyricsBtn = document.getElementById("lyrics-toggle-btn");
  const lyricsDrawer = document.getElementById("lyrics-drawer");
  const queueBtn = document.getElementById("queue-toggle-btn");
  const queueDrawer = document.getElementById("queue-drawer");

  const syncSideDrawerState = () => {
    const lyricsVisible = !!(
      state.lyricsOpen
      && state.lyrics?.length > 0
      && lyricsDrawer?.classList.contains("open")
    );
    const queueVisible = !!(state.queueOpen && queueDrawer?.classList.contains("open"));
    document.body.classList.toggle("side-drawer-open", lyricsVisible || queueVisible);
  };
  window.syncSideDrawerState = syncSideDrawerState;

  const closeQueueDrawer = () => {
    state.queueOpen = false;
    queueDrawer.classList.remove("open");
    queueBtn.classList.remove("active");
    finishQueueDrag(true);
    syncSideDrawerState();
  };

  // El botón de letra solo se muestra cuando la pista actual realmente tiene letra disponible.
  lyricsBtn.hidden = !(state.lyrics && state.lyrics.length > 0);
  if (localStorage.getItem("musicbox_lyrics_open") === "1") {
    state.lyricsOpen = true;
    const ready = !!(state.lyrics && state.lyrics.length > 0);
    lyricsDrawer.classList.toggle("open", ready);
    lyricsBtn.classList.toggle("active", ready);
    syncSideDrawerState();
  }
  lyricsBtn.addEventListener("click", () => {
    const hasLyrics = !!(state.lyrics && state.lyrics.length > 0);
    if (!hasLyrics) {
      lyricsDrawer.classList.remove("open");
      lyricsBtn.classList.remove("active");
      lyricsBtn.hidden = true;
      document.body.classList.remove("lyrics-open");
      syncSideDrawerState();
      return;
    }
    state.lyricsOpen = !state.lyricsOpen;
    localStorage.setItem("musicbox_lyrics_open", state.lyricsOpen ? "1" : "0");accountPreference("lyricsShown",state.lyricsOpen);
    lyricsDrawer.classList.toggle("open", state.lyricsOpen);
    lyricsBtn.classList.toggle("active", state.lyricsOpen);
    document.body.classList.toggle("lyrics-open", state.lyricsOpen);
    if (state.lyricsOpen) {
      closeQueueDrawer();
    }
    syncSideDrawerState();
  });

  const closeLyricsDrawer = () => {
    state.lyricsOpen = false;
    localStorage.setItem("musicbox_lyrics_open", "0");accountPreference("lyricsShown",false);
    lyricsDrawer.classList.remove("open");
    lyricsBtn.classList.remove("active");
    document.body.classList.remove("lyrics-open");
    syncSideDrawerState();
  };
  document.getElementById("close-lyrics-btn").addEventListener("click", closeLyricsDrawer);
  for (const type of ["wheel", "touchstart", "pointerdown"]) {
    document.getElementById("lyrics-body").addEventListener(type, () => { lyricsUserScrollAt = performance.now(); }, { passive: true });
  }
  // Como el Drawer de Windows, el panel de letras se cierra al tocar fuera cuando flota sobre el contenido.
  // En modo lateral acoplado (player-side) o reproductor ampliado convive con el contenido sin taparlo.
  document.addEventListener("pointerdown", (event) => {
    if (!state.lyricsOpen || document.body.classList.contains("player-expanded") || document.body.classList.contains("player-side")) return;
    if (event.target.closest("#lyrics-drawer, #lyrics-toggle-btn, #bottom-player, dialog, .modal-backdrop, .context-menu")) return;
    closeLyricsDrawer();
  });

  queueBtn.addEventListener("click", () => {
    state.queueOpen = !state.queueOpen;
    queueDrawer.classList.toggle("open", state.queueOpen);
    queueBtn.classList.toggle("active", state.queueOpen);
    if (!state.queueOpen) finishQueueDrag(true);
    if (state.queueOpen) {
      closeLyricsDrawer();
      renderQueue();
    }
    syncSideDrawerState();
  });

  document.getElementById("close-queue-btn").addEventListener("click", closeQueueDrawer);

  document.getElementById("clear-queue-btn").addEventListener("click", () => {
    if (window.MusicBoxConnect?.handleRemoteClearQueue?.()) {
      showToast("Cola limpiada");
      return;
    }
    state.queue = state.currentTrack ? [state.currentTrack] : [];
    state.queueOriginal = [];
    state.queueIndex = state.currentTrack ? 0 : -1;
    renderQueue();
    window.MusicBoxConnect?.schedulePublish?.(250);
    showToast("Cola limpiada");
  });

  // Favorito en Reproductor
  document.getElementById("player-fav-btn").addEventListener("click", async () => {
    const targetTrack = window.MusicBoxConnect?.getDisplayTrack?.() || state.currentTrack;
    if (!targetTrack) return;
    const isNowFav = await storage.toggleFavorite(targetTrack);
    document.getElementById("player-fav-btn").querySelector("img").src = isNowFav ? "icons/heart_filled.svg" : "icons/heart.svg";
    showToast(isNowFav ? "Guardado en Favoritos" : "Eliminado de Favoritos");
    highlightPlayingTracks();
  });

  // Configuración Modal
  setupSettingsModal();

  // Acciones de Menú Contextual
  setupContextMenuActions();
}

function updateActiveNavButton(viewName) {
  document.querySelectorAll(".nav-item").forEach((item) => {
    item.classList.toggle("active", item.getAttribute("data-view") === viewName);
  });
  window.syncSidebarPlaylistActive?.();
}

function setupContextMenuActions() {
  document.getElementById("ctx-play-next").addEventListener("click", () => {
    if (state.contextMenuTrack) {
      if (window.MusicBoxConnect?.handleRemoteEnqueue?.(state.contextMenuTrack, true)) {
        showToast(`A continuación: ${state.contextMenuTrack.title}`);
        closeTrackContextMenu();
        return;
      }
      state.queue.splice(state.queueIndex + 1, 0, state.contextMenuTrack);
      showToast(`A continuación: ${state.contextMenuTrack.title}`);
      renderQueue();
      window.MusicBoxConnect?.schedulePublish?.(250);
    }
    closeTrackContextMenu();
  });

  document.getElementById("ctx-add-queue").addEventListener("click", () => {
    if (state.contextMenuTrack) {
      if (window.MusicBoxConnect?.handleRemoteEnqueue?.(state.contextMenuTrack, false)) {
        showToast(`Agregada a la cola: ${state.contextMenuTrack.title}`);
        closeTrackContextMenu();
        return;
      }
      state.queue.push(state.contextMenuTrack);
      showToast(`Agregada a la cola: ${state.contextMenuTrack.title}`);
      renderQueue();
      window.MusicBoxConnect?.schedulePublish?.(250);
    }
    closeTrackContextMenu();
  });

  document.getElementById("ctx-toggle-fav").addEventListener("click", async () => {
    if (state.contextMenuTrack) {
      const isNowFav = await storage.toggleFavorite(state.contextMenuTrack);
      showToast(isNowFav ? "Guardado en Favoritos" : "Eliminado de Favoritos");
      if (state.activeView === "library") loadLibraryView("favorites");
    }
    closeTrackContextMenu();
  });

  document.getElementById("ctx-download").addEventListener("click", () => {
    if (!state.webDownloadsEnabled) {
      showToast(WEB_DOWNLOADS_DISABLED_MSG, { kind: "info" });
      closeTrackContextMenu();
      return;
    }
    if (state.contextMenuTrack) {
      downloadTrackForOffline(state.contextMenuTrack);
    }
    closeTrackContextMenu();
  });

  document.getElementById("ctx-add-playlist").addEventListener("click", () => {
    if (state.contextMenuTrack) {
      openAddToPlaylistModal(state.contextMenuTrack);
    }
    closeTrackContextMenu();
  });
}

// ==========================================================================
// Modal: Configuración (Desktop Main.qml:568-710 EXACTO)
// ==========================================================================
function setDarkMode(enabled, save = true) {
  state.theme = enabled ? "dark" : "light";
  document.documentElement.setAttribute("data-theme", state.theme);
  localStorage.setItem("musicbox_theme", state.theme);
  if (save) { dirtyPreferences.darkMode = enabled; scheduleCloudSave(); }
  const icon = document.getElementById("settings-theme-icon");
  if (icon) icon.src = state.theme === "dark" ? "icons/moon.svg" : "icons/sun.svg";
  const sw = document.getElementById("settings-dark-switch");
  if (sw) sw.checked = enabled;
  stopBrandAnimation();
  if (brandIsAnimated || brandIsHovered) startBrandAnimation();
}

function applyPrimaryColor(color, save = true) {
  state.accent = color === "orange" ? "orange" : "blue";
  if (state.accent === "orange") {
    document.documentElement.setAttribute("data-accent", "orange");
  } else {
    document.documentElement.removeAttribute("data-accent");
  }
  localStorage.setItem("musicbox_accent", state.accent);
  const blueBtn = document.getElementById("color-blue-btn");
  const orangeBtn = document.getElementById("color-orange-btn");
  if (blueBtn && orangeBtn) {
    if (state.accent === "orange") {
      orangeBtn.classList.add("active");
      blueBtn.classList.remove("active");
    } else {
      blueBtn.classList.add("active");
      orangeBtn.classList.remove("active");
    }
  }
  if (save) { dirtyPreferences.accentColor = state.accent; scheduleCloudSave(); }
  stopBrandAnimation();
  if (brandIsAnimated || brandIsHovered) startBrandAnimation();
}


function setupSettingsModal() {
  const modal = document.getElementById("settings-modal");
  document.getElementById("settings-btn").addEventListener("click", () => {
    modal.style.display = "flex";
    modal.querySelector('.modal-scroll-body').scrollTop=0;
    checkCookiesStatus();
    updateOfflineStorageInfo();
    updateStatsSummary();
  });

  document.getElementById("close-settings-btn").addEventListener("click", () => {
    modal.style.display = "none";
  });

  modal.addEventListener("click", (e) => {
    if (e.target === modal) modal.style.display = "none";
  });

  // Tema Switch (Desktop Main.qml:597)
  const themeSwitch = document.getElementById("settings-dark-switch");
  themeSwitch.checked = state.theme === "dark";
  themeSwitch.onchange = () => {
    setDarkMode(themeSwitch.checked);
  };

  // Color Primario: Azul / Naranjo (Desktop Main.qml:604)
  const blueBtn = document.getElementById("color-blue-btn");
  const orangeBtn = document.getElementById("color-orange-btn");

  if (state.accent === "orange") {
    orangeBtn.classList.add("active");
    blueBtn.classList.remove("active");
  } else {
    blueBtn.classList.add("active");
    orangeBtn.classList.remove("active");
  }

  blueBtn.onclick = () => applyPrimaryColor("blue");
  orangeBtn.onclick = () => applyPrimaryColor("orange");

  // Idioma (Desktop Main.qml:611)
  document.querySelectorAll(".segment-btn").forEach((btn) => {
    if (btn.getAttribute("data-lang") === state.language) {
      btn.classList.add("active");
    }
    btn.onclick = () => {
      document.querySelectorAll(".segment-btn").forEach((b) => b.classList.remove("active"));
      btn.classList.add("active");
      state.language = btn.getAttribute("data-lang");
      dirtyPreferences.language = state.language;
      localStorage.setItem("musicbox_lang", state.language);
      scheduleCloudSave();
      applyLanguage();
      showToast(`Idioma cambiado a: ${btn.textContent}`);
    };
  });

  // Subir cookies.txt
  const fileInput = document.getElementById("cookies-file-input");
  fileInput.addEventListener("change", async (e) => {
    const file = e.target.files[0];
    if (!file) return;
    const formData = new FormData();
    formData.append("file", file);

    showToast("Subiendo cookies al servidor...");
    try {
      const resp = await fetch(apiUrl("api/cookies/upload"), {
        method: "POST",
        body: formData
      });
      if (resp.ok) {
        showToast("Cookies de YouTube guardadas correctamente");
        checkCookiesStatus();
      } else {
        showToast("Error al guardar cookies");
      }
    } catch (err) {
      showToast("Error de conexión al subir cookies");
    }
  });

  // Borrar descargas offline
  document.getElementById("clear-offline-btn").addEventListener("click", async () => {
    if (await confirmAction('Borrar descargas', '¿Eliminar todas las canciones guardadas en este navegador?')) {
      await storage.clearAllOfflineTracks();
      updateOfflineStorageInfo();
      showToast("Descargas eliminadas");
      if (state.activeView === "downloads") loadDownloadsView();
    }
  });

  // Clic en Estadísticas
  document.getElementById("stats-block-btn").onclick = () => {
    modal.style.display = "none";
    openStatsModal();
  };
}

async function openStatsModal() {
  const modal = document.getElementById("stats-modal");
  if (!modal) return;
  modal.style.display = "flex";

  const closeBtn = document.getElementById("close-stats-btn");
  const close = () => { modal.style.display = "none"; };
  if (closeBtn) closeBtn.onclick = close;
  modal.onclick = (e) => {
    if (e.target === modal) close();
  };

  const timeVal = document.getElementById("stats-time-val");
  const playsVal = document.getElementById("stats-plays-val");
  const listEl = document.getElementById("stats-ranked-list");

  const hist = webStatsRows();
  let totalMs = 0;
  let totalPlays = 0;
  hist.forEach((t) => {
    const plays = t.plays || 1;
    totalPlays += plays;
    totalMs += t.listenedMs || 0;
  });

  const durationStr = (ms) => {
    const sec = Math.floor((ms || 0) / 1000);
    const min = Math.floor(sec / 60);
    if (min >= 60) {
      return `${Math.floor(min / 60)} h ${min % 60} min`;
    } else if (min > 0) {
      return `${min} min`;
    }
    return `${sec} s`;
  };

  if (timeVal) timeVal.textContent = durationStr(totalMs);
  if (playsVal) playsVal.textContent = String(totalPlays);

  if (listEl) {
    listEl.innerHTML = "";
    if (hist.length === 0) {
      listEl.innerHTML = `
        <div style="text-align:center;padding:36px 16px;color:var(--text-muted);font-size:14px;">
          Reproduce tu primera canción y empieza tu historia musical.
        </div>
      `;
      return;
    }

    const sorted = [...hist].sort((a, b) => (b.plays || 1) - (a.plays || 1));
    const maxPlays = Math.max(1, sorted[0].plays || 1);

    sorted.slice(0, 50).forEach((t, idx) => {
      const plays = t.plays || 1;
      const songMs = t.listenedMs || 0;
      const percent = Math.max(2, Math.min(100, Math.round((plays / maxPlays) * 100)));

      const row = document.createElement("div");
      row.className = "row-item";
      row.style.cursor = "pointer";
      row.style.marginBottom = "6px";
      row.innerHTML = `
        <div style="width:24px;text-align:center;font-weight:700;color:var(--text-muted);font-size:13px;flex-shrink:0;">${idx + 1}</div>
        <div class="row-cover-wrap" style="width:42px;height:42px;flex-shrink:0;">
          <img src="${t.thumbnail || 'icons/music.svg'}" class="row-cover" onerror="this.src='icons/music.svg'" />
        </div>
        <div class="row-details" style="flex:1;min-width:0;">
          <div class="row-title" style="font-weight:600;font-size:14px;">${escapeHTML(t.title)}</div>
          <div class="row-subtitle" style="font-size:12px;color:var(--text-muted);margin-bottom:4px;">
            ${t.artist ? t.artist + ' &middot; ' : ''}${plays} reproducciones &middot; ${durationStr(songMs)}
          </div>
          <div style="width:100%;height:3px;background:var(--border-color);border-radius:2px;overflow:hidden;">
            <div style="width:${percent}%;height:100%;background:var(--accent-color);border-radius:2px;"></div>
          </div>
        </div>
      `;
      row.addEventListener("click", () => {
        close();
        playTrack(t, sorted);
      });
      listEl.appendChild(row);
    });
  }
}

async function updateStatsSummary() {
  const summaryEl = document.getElementById("stats-clicks-summary");
  if (!summaryEl) return;
  const hist = webStatsRows();
  let totalPlays = 0;
  hist.forEach((t) => (totalPlays += t.plays || 1));
  summaryEl.textContent = `${totalPlays} reproducciones en ${hist.length} canciones`;
}

async function checkCookiesStatus() {
  const desc = document.getElementById("cookies-status-desc");
  try {
    const resp = await fetch(apiUrl("api/cookies/status"));
    const data = await resp.json();
    const upload = document.querySelector('label[for="cookies-file-input"]');
    if (upload) upload.style.display = 'none';
    if (data.active) {
      desc.textContent = "Cookies configuradas por el administrador del servidor";
      desc.style.color = "var(--green)";
    } else {
      desc.textContent = "El acceso de YouTube del servidor lo configura el administrador. La reproducción en línea sigue disponible.";
      desc.style.color = "var(--text-muted)";
    }
  } catch (err) {
    desc.textContent = "No se pudo verificar el estado del servidor";
  }
}

async function updateOfflineStorageInfo() {
  const desc = document.getElementById("offline-storage-desc");
  const tracks = await storage.getAllOfflineTracks();
  let totalBytes = 0;
  tracks.forEach((t) => (totalBytes += t.sizeBytes || 0));
  const mb = (totalBytes / (1024 * 1024)).toFixed(1);
  desc.textContent = `${tracks.length} canciones almacenadas localmente (${mb} MB)`;
}

// --- Crear y Añadir a Playlists ---
function openNewPlaylistModal() {
  const modal = document.getElementById("new-playlist-modal");
  const input = document.getElementById("new-playlist-name");
  input.value = "";
  modal.style.display = "flex";

  const close = () => (modal.style.display = "none");
  document.getElementById("close-new-playlist-btn").onclick = close;
  document.getElementById("cancel-new-playlist-btn").onclick = close;

  document.getElementById("confirm-new-playlist-btn").onclick = async () => {
    const name = input.value.trim();
    if (!name) return;
    if (name === 'Favoritos' || (await storage.getAllPlaylists()).some(pl => pl.name.toLocaleLowerCase() === name.toLocaleLowerCase())) {
      showToast('Ya existe una playlist con ese nombre.'); input.focus(); return;
    }
    const pl = {
      id: "pl_" + Date.now(),
      name,
      createdAt: Date.now(),
      tracks: []
    };
    await storage.savePlaylist(pl);
    showToast(`Playlist creada: ${name}`);
    close();
    if (state.activeView === "library") loadLibraryView("playlists");
  };
}

// Both actions use the same picker. The storage transaction checks that the selected playlists still exist.
async function openAddToPlaylistModal(track, moveFrom = null) {
  const modal = document.getElementById("add-to-playlist-modal");
  const pickerList = document.getElementById("playlists-picker-list");
  const translate = text => window.translateText?.(text) || text;
  const source = moveFrom && { id: moveFrom.playlistId, favorite: moveFrom.favorite };
  const request = {};
  modal.playlistRequest = request;
  pickerList.replaceChildren();
  modal.querySelector(".modal-title").textContent = translate(source ? "Mover a otra playlist" : "Agregar a playlist");
  modal.style.display = "flex";

  const close = () => {
    modal.playlistRequest = null;
    modal.style.display = "none";
  };
  document.getElementById("close-add-playlist-btn").onclick = close;
  document.getElementById("cancel-add-playlist-btn").onclick = close;

  const [playlists, favorites] = await Promise.all([storage.getAllPlaylists(), storage.getAllFavorites()]);
  if (modal.playlistRequest !== request) return;
  const destinations = [{ id: "favorites", name: "Favoritos", favorite: true, tracks: favorites }, ...playlists]
    .filter(playlist => playlist.id !== source?.id);
  if (!destinations.length) {
    const empty = document.createElement("p");
    empty.className = "text-muted";
    empty.textContent = translate("Crea otra playlist para mover la canción");
    pickerList.append(empty);
  }
  let saving = false;
  for (const playlist of destinations) {
    const item = document.createElement("button");
    item.type = "button";
    item.className = "context-item";
    const image = document.createElement("img");
    image.className = "playlist-picker-cover";
    image.alt = "";
    const fallback = playlist.favorite ? "icons/heart_filled.svg" : "icons/playlist.svg";
    const candidates = [...new Set([playlist.thumbnail, ...(playlist.tracks || []).map(row => row.thumbnail)].filter(Boolean)), fallback];
    const nextCover = () => {
      const url = candidates.shift();
      image.onerror = candidates.length ? nextCover : null;
      image.src = url;
    };
    nextCover();
    const label = document.createElement("span");
    label.textContent = (playlist.favorite ? translate(playlist.name) : playlist.name) + " (" + (playlist.tracks?.length || 0) + ")";
    item.append(image, label);
    item.addEventListener("click", async () => {
      if (saving || modal.playlistRequest !== request) return;
      saving = true;
      pickerList.setAttribute("aria-busy", "true");
      try {
        const result = await storage.changePlaylistMembership(track, playlist, source);
        if (!result) throw new Error("Playlist membership changed");
        if (modal.playlistRequest === request) close();
        if (source) {
          const message = translate("Movida a «{name}»").replace("{name}", playlist.name);
          showToast(message);
          await moveFrom(result);
        } else {
          const pattern = result.added ? "Agregada a «{name}»" : "Ya estaba en «{name}»";
          showToast(translate(pattern).replace("{name}", playlist.name));
        }
        if (result.added && result.autoDownload && !verificationMode) runAutoDownloads();
      } catch (error) {
        console.warn("[MusicBox] No se pudo actualizar la playlist:", error);
        showToast(translate(source ? "No se pudo mover la canción." : "No se pudo agregar la canción."));
      } finally {
        saving = false;
        pickerList.removeAttribute("aria-busy");
      }
    });
    pickerList.append(item);
  }
}

function formatDuration(sec) {
  if (!sec || isNaN(sec)) return "0:00";
  const m = Math.floor(sec / 60);
  const s = Math.floor(sec % 60);
  return `${m}:${s < 10 ? "0" : ""}${s}`;
}

function showToast(message, options = {}) {
  const kind=options.kind||(/^(No (se |pud|hay|encontr)|Error|Couldn't|Could not|Unable)/i.test(message)?'error':'info');
  let container=document.getElementById('toast-container');
  if(!container){container=document.createElement('div');container.id='toast-container';container.className='toast-container';document.body.append(container);}
  const toast=document.createElement('div');toast.className='toast';toast.dataset.kind=kind;
  toast.setAttribute('role',kind==='error'?'alert':'status');
  const dot=document.createElement('span');dot.className='notice-dot';dot.setAttribute('aria-hidden','true');
  const text=document.createElement('span');text.className='notice-text';text.textContent=message;
  const close=document.createElement('button');close.className='notice-close';close.setAttribute('aria-label','Cerrar aviso');
  const icon=document.createElement('img');icon.src='icons/close.svg';icon.alt='';close.append(icon);
  toast.append(dot,text);
  if(options.retry){const retry=document.createElement('button');retry.className='notice-retry';retry.textContent=typeof Tr==='function'?Tr('REINTENTAR'):'REINTENTAR';retry.onclick=()=>{dismiss();Promise.resolve().then(options.retry).catch(()=>showToast(message,options));};toast.append(retry);}
  toast.append(close);container.replaceChildren(toast);
  let remaining=options.retry?9000:kind==='error'?7000:4500,started=performance.now(),timer;
  const dismiss=()=>{clearTimeout(timer);toast.classList.add('notice-leaving');toast.addEventListener('transitionend',()=>toast.remove(),{once:true});setTimeout(()=>toast.remove(),260);};
  let hovered=false,focused=false;
  const arm=()=>{if(hovered||focused)return;clearTimeout(timer);started=performance.now();timer=setTimeout(dismiss,Math.max(0,remaining));};
  const pause=()=>{if(timer){clearTimeout(timer);timer=null;remaining-=performance.now()-started;}};
  close.onclick=dismiss;
  toast.addEventListener('pointerenter',()=>{hovered=true;pause();});
  toast.addEventListener('pointerleave',()=>{hovered=false;arm();});
  toast.addEventListener('focusin',()=>{focused=true;pause();});
  toast.addEventListener('focusout',()=>{focused=false;arm();});
  arm();setTimeout(dismiss,14000);
}
