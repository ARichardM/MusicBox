/* Same grow-only per-device counters as desktop click_stats.py. */
let webStatsOwner = null;
let webStatsCache = {};
let webStatsIndex = null;
let statsUnflushed = 0;
function normalizeStatsTitle(title) {
  return String(title || '').normalize('NFKD').replace(/[\u0300-\u036f]/g, '').toLowerCase().replace(/[(\[][^)\]]*[)\]]/g, ' ').replace(/[\W_]+/g, ' ').trim();
}
function statsStorageKey() { return 'musicbox_stats:' + (verificationMode ? 'verification:' : '') + (state.user?.uid || 'guest'); }
function getWebStats() {
  const owner=statsStorageKey();
  if (owner !== webStatsOwner) {
    webStatsOwner=owner;
    webStatsIndex=null;
    try {webStatsCache=JSON.parse(localStorage.getItem(owner) || '{}');} catch {webStatsCache={};}
  }
  return webStatsCache;
}
function getWebStatsIndex() {
  const stats = getWebStats();
  if (webStatsIndex) return webStatsIndex;
  const byKey = new Map();
  const byTitle = new Map();
  for (const bucket of Object.values(stats.devices || {})) {
    for (const [key, count] of Object.entries(bucket || {})) {
      const n = Number(count) || 0;
      if (n <= 0) continue;
      byKey.set(key, (byKey.get(key) || 0) + n);
    }
  }
  // Si hay reproducciones en listening que no figuran en devices, tomamos el máximo.
  for (const bucket of Object.values(stats.listening || {})) {
    for (const [key, value] of Object.entries(bucket || {})) {
      const p = Number(value?.plays) || 0;
      if (p > (byKey.get(key) || 0)) byKey.set(key, p);
    }
  }
  for (const [key, count] of byKey.entries()) {
    if (key.startsWith('t:')) {
      const t = key.slice(2);
      if (t) byTitle.set(t, Math.max(byTitle.get(t) || 0, count));
    } else if (stats.titles?.[key]) {
      const t = normalizeStatsTitle(stats.titles[key]);
      if (t) byTitle.set(t, Math.max(byTitle.get(t) || 0, count));
    }
  }
  webStatsIndex = { byKey, byTitle };
  return webStatsIndex;
}
function webTrackPlays(track) {
  if (!track) return 0;
  const { byKey, byTitle } = getWebStatsIndex();
  const id = String(track.id || '').trim();
  const local = id.startsWith('local:');
  let best = 0;
  if (!local && id) {
    best = Math.max(best, byKey.get('yt:' + id) || 0, byKey.get(id) || 0);
  }
  const norm = normalizeStatsTitle(track.title);
  if (norm) {
    best = Math.max(best, byKey.get('t:' + norm) || 0, byTitle.get(norm) || 0);
  }
  return best;
}
function webCollectionPlays(collection) {
  const tracks = collection?.tracks || [];
  let total = 0;
  const seen = new Set();
  for (const track of tracks) {
    if (!track) continue;
    const dedupeKey = track.id || ('t:' + normalizeStatsTitle(track.title));
    if (seen.has(dedupeKey)) continue;
    seen.add(dedupeKey);
    total += webTrackPlays(track);
  }
  return total;
}
function mergeWebStats(remote) {
  const prev = getWebStats();
  const merged = MusicBoxCore.mergeStats(remote || {}, prev);
  if (JSON.stringify(merged) === JSON.stringify(prev)) return;
  webStatsCache = merged;
  webStatsIndex = null;
  localStorage.setItem(statsStorageKey(), JSON.stringify(webStatsCache));
  window.scheduleSidebarPlaylistsRefresh?.();
  window.refreshVisiblePlayCounts?.();
}
function recordWebStats(track, millis=0, start=false) {
  const stats=getWebStats();
  const local=track.id?.startsWith('local:');
  const titleKey=normalizeStatsTitle(track.title);
  const key=!local && track.id ? 'yt:'+track.id : 't:'+titleKey;
  stats.v=1; stats.devices ||= {}; stats.daily ||= {}; stats.listening ||= {}; stats.titles ||= {};
  const counts=stats.devices[webDeviceId] ||= {};
  const daily=(stats.daily[webDeviceId] ||= {})[key] ||= {};
  const row=(stats.listening[webDeviceId] ||= {})[key] ||= {title:track.title,artist:track.artist || '',thumbnail:track.thumbnail || '',ms:0,plays:0};
  row.title=track.title; row.artist=track.artist || ''; row.thumbnail=track.thumbnail || ''; row.ms=(row.ms || 0)+Math.max(0,Math.round(millis));
  stats.titles[key]=track.title;
  if (start) { counts[key]=(counts[key] || 0)+1; const day=new Date().toISOString().slice(0,10);daily[day]=(daily[day] || 0)+1;row.plays=(row.plays || 0)+1; webStatsIndex=null; }
  statsUnflushed+=millis;
  if (start || statsUnflushed>=10000) { statsUnflushed=0;localStorage.setItem(statsStorageKey(),JSON.stringify(stats));scheduleCloudSave(); if (start) { window.scheduleSidebarPlaylistsRefresh?.(); window.refreshVisiblePlayCounts?.(); } }
}
function webStatsRows() {
  const stats=getWebStats(), rows={};
  for (const bucket of Object.values(stats.listening || {})) for(const [key,value] of Object.entries(bucket)) {
    const row=rows[key] ||= {id:key.startsWith('yt:')?key.slice(3):'',key,title:value.title || stats.titles?.[key] || '',artist:value.artist || '',thumbnail:value.thumbnail || 'logo_complete.png',plays:0,listenedMs:0};
    row.listenedMs+=Number(value.ms) || 0;
  }
  for (const bucket of Object.values(stats.devices || {})) for(const [key,count] of Object.entries(bucket)) {
    const row=rows[key] ||= {id:key.startsWith('yt:')?key.slice(3):'',key,title:stats.titles?.[key] || key,artist:'',thumbnail:'logo_complete.png',plays:0,listenedMs:0};
    row.plays+=Number(count) || 0;
  }
  return Object.values(rows).sort((a,b)=>b.plays-a.plays || b.listenedMs-a.listenedMs);
}
window.addEventListener('pagehide',()=>{if(webStatsOwner)localStorage.setItem(webStatsOwner,JSON.stringify(webStatsCache));});
