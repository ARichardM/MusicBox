/* Browser interactions following the existing QML interface. */
const downloadJobs = new Map();
const autoDownloadBatches = new Map();
let downloadPaintFrame = 0;

function paintTrackDownload(row) {
  const badge = row.querySelector('.row-download-state');
  if (!badge) return;
  const id = row.dataset.trackId;
  const job = downloadJobs.get(id);
  const source = badge.dataset.source || '';
  badge.hidden = !job && !source;
  badge.className = 'row-download-state ' + (job ? (job.progress === null ? 'transfer transfer-unknown' : 'transfer') : source);
  badge.style.setProperty('--track-progress', (job?.progress || 0) + '%');
  badge.title = job ? (job.progress === null ? 'Descargando…' : 'Descargando · ' + job.progress + '%')
    : source === 'folder' ? 'Archivo importado' : 'Descargada';
  badge.setAttribute('aria-label', badge.title);
}

function scheduleDownloadFeedback() {
  if (downloadPaintFrame) return;
  downloadPaintFrame = requestAnimationFrame(() => {
    downloadPaintFrame = 0;
    document.querySelectorAll('.row-item[data-track-id]').forEach(paintTrackDownload);
    document.querySelector('.playlist-auto-download')?.updateProgress();
  });
}
function downloadHistory() { try { return JSON.parse(localStorage.getItem('musicbox_download_history') || '[]'); } catch { return []; } }
function recordDownload(job, status, message='') {
  const entries=downloadHistory();entries.unshift({track:{id:job.track.id,title:job.track.title,artist:job.track.artist,thumbnail:job.track.thumbnail},format:job.format,quality:job.quality,status,message,at:Date.now()});
  localStorage.setItem('musicbox_download_history',JSON.stringify(entries.slice(0,100)));
}
const loadPlaybackHistoryView=loadHistoryView;
loadHistoryView = async function(mode='downloads') {
  if(mode==='plays') {
    await loadPlaybackHistoryView();
    addHistoryTabs('plays');return;
  }
  state.activeView='history';updateActiveNavButton('history');
  const main=document.getElementById('main-content');
  main.innerHTML='<h1 class="page-heading">Historial</h1><div id="download-history-list" class="tracks-list"></div>';
  addHistoryTabs('downloads');
  const list=document.getElementById('download-history-list');
  const entries=downloadHistory();
  for(const entry of entries) {
    const row=document.createElement('div');row.className='row-item';
    const status={done:'Completada',failed:'Error',cancelled:'Cancelada'}[entry.status] || entry.status;
    row.innerHTML=`<div class="row-details"><div class="row-title">${escapeHTML(entry.track.title)}</div><div class="row-subtitle">${escapeHTML(`${entry.format?.toUpperCase()} · ${entry.quality} · ${status}`)}</div><small>${escapeHTML(new Date(entry.at).toLocaleString())}</small></div>`;
    if(entry.status!=='done'){
      const retry=actionButton('Reintentar descarga','retry',()=>downloadTrackForOffline(entry.track));
      if(!state.webDownloadsEnabled){retry.disabled=true;retry.title=WEB_DOWNLOADS_DISABLED_MSG;}
      row.append(retry);
    }
    list.append(row);
  }
  if(!entries.length)list.textContent='Todavía no hay descargas en este navegador.';
  const clear=actionButton('Limpiar historial','trash',async()=>{if(await confirmAction('Limpiar historial','¿Borrar el registro de descargas? Los archivos guardados se conservan.')){localStorage.removeItem('musicbox_download_history');loadHistoryView();}},'pill-btn-danger');
  main.append(clear);
};
function addHistoryTabs(mode) {
  const tabs=document.createElement('div');tabs.className='library-toolbar';
  for(const [key,label] of [['downloads','Descargas'],['plays','Reproducciones']])tabs.append(actionButton(label,'',()=>loadHistoryView(key),key===mode?'pill-btn-accent':'pill-btn'));
  document.getElementById('main-content').querySelector('h1').after(tabs);
}
function renderDownloadJobs() {
  scheduleDownloadFeedback();
  if (state.activeView !== 'downloads') return;
  let panel = document.getElementById('active-download-jobs');
  if (!panel) { panel = document.createElement('div'); panel.id = 'active-download-jobs'; document.getElementById('main-content').append(panel); }
  panel.replaceChildren();
  for (const job of downloadJobs.values()) {
    const row = document.createElement('div'); row.className = 'row-item';
    const title = document.createElement('span'); title.className = 'row-details'; title.textContent = job.track.title;
    const progress = document.createElement('span'); progress.className = 'download-progress'; progress.textContent = job.progress === null ? 'Descargando…' : `${job.progress}%`;
    row.append(title, progress, actionButton('Cancelar descarga', 'close', () => job.controller.abort()));
    panel.append(row);
  }
}
function actionButton(label, icon, action, className = 'icon-btn') {
  const button = document.createElement('button');
  button.className = className;
  button.type = 'button';
  button.title = label;
  button.setAttribute('aria-label', label);
  if (icon) button.innerHTML = `<img src="icons/${icon}.svg" alt="">`;
  else button.textContent = label;
  if (icon && /context-item|pill-btn|nav-item/.test(className)) {
    const text=document.createElement('span');text.textContent=label;
    if(className.includes('nav-item'))text.className='nav-label';
    button.append(text);
  }
  button.onclick = action;
  return button;
}

function openDialog(title, content) {
  const previous = document.activeElement;
  const dialog = document.createElement('dialog');
  dialog.className = 'musicbox-dialog';
  const header = document.createElement('div');
  header.className = 'modal-header';
  const heading = document.createElement('h2');
  heading.textContent = title;
  header.append(heading, actionButton('Cerrar', 'close', () => dialog.close()));
  dialog.append(header, content);
  const nativeClose = dialog.close.bind(dialog);
  dialog.close = value => { nativeClose(value); dialog.remove(); previous?.focus(); };
  dialog.addEventListener('click', e => { if (e.target === dialog) dialog.close(); });
  dialog.addEventListener('close', () => { dialog.remove(); previous?.focus(); });
  document.body.append(dialog);
  dialog.showModal();
  return dialog;
}

async function confirmAction(title, description) {
  return new Promise(resolve => {
    const body = document.createElement('div');
    body.className = 'modal-body';
    const text = document.createElement('p');
    text.textContent = description;
    const actions = document.createElement('div');
    actions.className = 'modal-actions';
    const dialog = openDialog(title, body);
    let accepted = false;
    actions.append(actionButton('Cancelar', '', () => dialog.close(), 'pill-btn-ghost'),
      actionButton('Confirmar', '', () => { accepted = true; dialog.close(); }, 'pill-btn-danger'));
    body.append(text, actions);
    dialog.addEventListener('close', () => resolve(accepted));
  });
}

// Cola: se arrastra desde el asa con ratón, dedo o lápiz (punteros, no HTML5 drag), con vista previa en vivo,
// desplazamiento automático en los bordes y reordenamiento con el teclado (flechas sobre el asa).
const QUEUE_GRIP_SVG = '<svg viewBox="0 0 24 24" width="18" height="18" aria-hidden="true"><path fill="currentColor" d="M9 6.5a1.5 1.5 0 1 1-3 0 1.5 1.5 0 0 1 3 0Zm0 5.5a1.5 1.5 0 1 1-3 0 1.5 1.5 0 0 1 3 0Zm0 5.5a1.5 1.5 0 1 1-3 0 1.5 1.5 0 0 1 3 0Zm9-11a1.5 1.5 0 1 1-3 0 1.5 1.5 0 0 1 3 0Zm0 5.5a1.5 1.5 0 1 1-3 0 1.5 1.5 0 0 1 3 0Zm0 5.5a1.5 1.5 0 1 1-3 0 1.5 1.5 0 0 1 3 0Z"/></svg>';
let queueDrag = null;

function moveQueue(from, to, focusGrip = false, forceLocal = false) {
  if (!forceLocal && window.MusicBoxConnect?.handleRemoteMoveQueue?.(from, to)) {
    if (focusGrip) document.querySelectorAll('#queue-body .queue-grip')[to]?.focus({ preventScroll: true });
    return;
  }
  if (from < 0 || from >= state.queue.length || to < 0 || to >= state.queue.length || from === to) return;
  const playing = state.queueIndex;
  const [item] = state.queue.splice(from, 1);
  state.queue.splice(to, 0, item);
  if (from === playing) state.queueIndex = to;
  else if (from < playing && playing <= to) state.queueIndex--;
  else if (to <= playing && playing < from) state.queueIndex++;
  renderQueue();
  window.MusicBoxConnect?.schedulePublish?.(400);
  window.musicboxSession?.save?.();
  if (focusGrip) document.querySelectorAll('#queue-body .queue-grip')[to]?.focus({ preventScroll: true });
}

function beginQueueDrag(event, row, index) {
  if (queueDrag || (event.button !== undefined && event.button > 0)) return;
  const list = document.getElementById('queue-body');
  const rows = [...list.querySelectorAll('.queue-row')];
  if (rows.length < 2) return;
  event.preventDefault();
  event.stopPropagation();
  const rects = rows.map(node => node.getBoundingClientRect());
  const step = rects.length > 1 ? rects[1].top - rects[0].top : rects[0].height;
  const grip = event.currentTarget;
  const drag = queueDrag = {
    list, rows, row, index, target: index, step, grip, pointerId: event.pointerId,
    startY: event.clientY, lastY: event.clientY, startScroll: list.scrollTop, raf: 0
  };
  try { grip.setPointerCapture(event.pointerId); } catch {}
  document.body.classList.add('queue-dragging-active');
  list.classList.add('queue-sorting');
  row.classList.add('queue-dragging');
  rows.forEach(node => { if (node !== row) node.classList.add('queue-shifting'); });
  const place = () => {
    const delta = drag.lastY - drag.startY + (list.scrollTop - drag.startScroll);
    const limit = (rows.length - 1) * step;
    const clamped = Math.max(-drag.index * step, Math.min(limit - drag.index * step, delta));
    row.style.transform = `translateY(${clamped}px)`;
    const target = Math.max(0, Math.min(rows.length - 1, Math.round(drag.index + clamped / step)));
    if (target !== drag.target) {
      drag.target = target;
      rows.forEach((node, i) => {
        if (node === row) return;
        let shift = 0;
        if (drag.index < target && i > drag.index && i <= target) shift = -step;
        else if (drag.index > target && i < drag.index && i >= target) shift = step;
        node.style.transform = shift ? `translateY(${shift}px)` : '';
      });
    }
  };
  const autoScroll = () => {
    const box = list.getBoundingClientRect();
    const edge = 56;
    let speed = 0;
    if (drag.lastY < box.top + edge) speed = -Math.ceil((box.top + edge - drag.lastY) / 4);
    else if (drag.lastY > box.bottom - edge) speed = Math.ceil((drag.lastY - (box.bottom - edge)) / 4);
    if (speed) { list.scrollTop += Math.max(-18, Math.min(18, speed)); place(); }
    drag.raf = requestAnimationFrame(autoScroll);
  };
  drag.raf = requestAnimationFrame(autoScroll);
  drag.onMove = e => { if (e.pointerId === drag.pointerId) { drag.lastY = e.clientY; place(); } };
  drag.onEnd = e => {
    if (e.pointerId !== drag.pointerId) return;
    if (e.type === 'pointerup') {
      drag.lastY = e.clientY;
      place();
    }
    finishQueueDrag(e.type !== 'pointerup');
  };
  grip.addEventListener('pointermove', drag.onMove);
  grip.addEventListener('pointerup', drag.onEnd);
  grip.addEventListener('pointercancel', drag.onEnd);
  grip.addEventListener('lostpointercapture', drag.onEnd);
  place();
}

function finishQueueDrag(cancelled) {
  const drag = queueDrag;
  if (!drag) return;
  queueDrag = null;
  cancelAnimationFrame(drag.raf);
  const { grip, rows, list } = drag;
  grip.removeEventListener('pointermove', drag.onMove);
  grip.removeEventListener('pointerup', drag.onEnd);
  grip.removeEventListener('pointercancel', drag.onEnd);
  grip.removeEventListener('lostpointercapture', drag.onEnd);
  try { grip.releasePointerCapture(drag.pointerId); } catch {}
  document.body.classList.remove('queue-dragging-active');
  list.classList.remove('queue-sorting');
  rows.forEach(node => { node.classList.remove('queue-dragging', 'queue-shifting'); node.style.transform = ''; });
  if (!cancelled) moveQueue(drag.index, drag.target);
}

renderQueue = function () {
  const list = document.getElementById('queue-body');
  if (queueDrag) finishQueueDrag(true);
  if (typeof renderSideQueue === 'function') renderSideQueue();
  if (!list || !state.queueOpen) return;
  list.replaceChildren();
  const connect = window.MusicBoxConnect;
  const remoteMode = Boolean(connect?.isControllingRemote?.());
  const displayQueue = remoteMode ? connect.getDisplayQueue() : state.queue;
  const displayQueueIndex = remoteMode ? connect.getDisplayQueueIndex() : state.queueIndex;
  if (!displayQueue.length) { list.textContent = 'La cola está vacía'; return; }
  const fragment = document.createDocumentFragment();
  displayQueue.forEach((track, index) => {
    const row = document.createElement('div');
    row.className = `row-item queue-row ${index === displayQueueIndex ? 'playing' : ''}`;
    const play = actionButton(`Reproducir ${track.title}`, '', () => {
      if (remoteMode && connect?.handleRemotePlayQueueIndex?.(index)) return;
      state.queueIndex = index;
      playTrack(track, true);
    }, 'queue-track');
    play.innerHTML = `<img src="${escapeHTML(track.thumbnail || 'logo_complete.png')}" alt="" draggable="false"><span><strong>${escapeHTML(track.title)}</strong><small>${escapeHTML(track.artist || '')}</small></span>`;
    const controls = document.createElement('div');
    controls.className = 'row-actions queue-actions';
    const remove = actionButton('Quitar de la cola', 'close', () => {
      if (index === displayQueueIndex) return;
      if (remoteMode && connect?.handleRemoteRemoveQueue?.(index)) return;
      state.queue.splice(index, 1);
      if (index < state.queueIndex) state.queueIndex--;
      renderQueue();
      window.MusicBoxConnect?.schedulePublish?.(400);
    });
    remove.disabled = index === displayQueueIndex;
    const grip = document.createElement('button');
    grip.type = 'button';
    grip.className = 'queue-grip';
    grip.title = 'Arrastra para reordenar';
    grip.setAttribute('aria-label', `${translateText('Reordenar')} ${track.title}. ${translateText('Usa las flechas arriba y abajo')}`);
    grip.innerHTML = QUEUE_GRIP_SVG;
    grip.addEventListener('pointerdown', event => beginQueueDrag(event, row, index));
    grip.addEventListener('click', event => event.stopPropagation());
    grip.addEventListener('keydown', event => {
      if (event.key !== 'ArrowUp' && event.key !== 'ArrowDown') return;
      event.preventDefault();
      moveQueue(index, index + (event.key === 'ArrowUp' ? -1 : 1), true);
    });
    controls.append(remove, grip);
    row.append(play, controls);
    fragment.append(row);
  });
  list.append(fragment);
};

async function playlistSettings(playlist) {
  const form = document.createElement('form');
  form.className = 'modal-body playlist-form';
  const downloadsEnabled = Boolean(state.webDownloadsEnabled);
  form.innerHTML = `<label>Nombre<input name="name" class="modal-input" required maxlength="80" value="${escapeHTML(playlist.name)}"></label>
    <label>Descripción<textarea name="description" class="modal-input" maxlength="500">${escapeHTML(playlist.description || '')}</textarea></label>
    <label class="check-row">Fijar en Inicio <input name="pinned" type="checkbox" role="switch" ${playlist.pinned ? 'checked' : ''}></label>
    <label class="check-row"><span>Descargar canciones nuevas${downloadsEnabled ? '' : ' <small style="color:var(--text-muted)">(Solo Android y Windows)</small>'}</span> <input name="autoDownload" type="checkbox" role="switch" ${playlist.autoDownload ? 'checked' : ''} ${downloadsEnabled ? '' : 'disabled'}></label>
    <p class="setting-desc">Las canciones locales de otro dispositivo se conservan y se reproducen desde ese dispositivo.</p>
    <div class="modal-actions"><button type="button" class="pill-btn-danger" id="delete-playlist">Eliminar playlist</button><button class="pill-btn-accent" type="submit">Guardar</button></div>`;
  const dialog = openDialog('Configurar playlist', form);
  form.onsubmit = async e => {
    e.preventDefault();
    const name = form.elements.name.value.trim();
    if (!name || name === 'Favoritos') { showToast('Elige otro nombre para la playlist.'); return; }
    if ((await storage.getAllPlaylists()).some(pl => pl.id !== playlist.id && pl.name.toLocaleLowerCase() === name.toLocaleLowerCase())) {
      showToast('Ya existe una playlist con ese nombre.'); return;
    }
    playlist.name = name;
    playlist.description = form.elements.description.value.trim();
    playlist.pinned = form.elements.pinned.checked;
    if (downloadsEnabled) playlist.autoDownload = form.elements.autoDownload.checked;
    await storage.savePlaylist(playlist);
    dialog.close();
    loadPlaylistView(playlist);
    if (downloadsEnabled && playlist.autoDownload) runAutoDownloads();
  };
  form.querySelector('#delete-playlist').onclick = async () => {
    if (!await confirmAction('Eliminar playlist', `¿Eliminar «${playlist.name}»? Las canciones descargadas se conservan.`)) return;
    const tx = storage.db.transaction('playlists', 'readwrite');
    tx.objectStore('playlists').delete(playlist.id);
    tx.oncomplete = () => { scheduleCloudSave(); dialog.close(); loadLibraryView('playlists'); };
  };
}

function exportPlaylist(playlist) {
  const quote = s => '"' + String(s || '').replaceAll('"', '""') + '"';
  const rows = [['Título', 'Artista', 'URL'], ...(playlist.tracks || []).map(t => [t.title, t.artist, t.url || `https://www.youtube.com/watch?v=${t.id}`])];
  saveBlob(new Blob(['\ufeff' + rows.map(r => r.map(quote).join(',')).join('\r\n')], { type: 'text/csv;charset=utf-8' }), playlist.name + '.csv');
}

function saveBlob(blob, name) {
  const url = URL.createObjectURL(blob);
  const link = document.createElement('a');
  link.href = url; link.download = name; link.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

loadPlaylistView = function (playlist) {
  state.activeView = 'library';
  activePlaylist = playlist;
  updateActiveNavButton('library');
  const main = document.getElementById('main-content');
  main.innerHTML = `<button class="icon-btn" id="playlist-back-btn" aria-label="Volver a playlists"><img src="icons/back.svg" alt=""></button>
    <div class="collection-header"><div class="collection-cover"><img src="${escapeHTML(playlist.tracks?.[0]?.thumbnail || 'icons/playlist.svg')}" alt=""></div>
    <div class="collection-info"><h1 class="page-heading">${escapeHTML(playlist.name)}</h1><p>${escapeHTML(playlist.description || '')}</p>
    <small>${playlist.tracks?.length || 0} canciones${playlist.unavailableEntries?.length ? ` · ${playlist.unavailableEntries.length} en otro dispositivo` : ''}</small></div></div>
    <div class="collection-toolbar" id="playlist-toolbar"></div>
    <label class="sr-only" for="playlist-search">Buscar en la playlist</label><input id="playlist-search" class="modal-input" placeholder="Buscar en la playlist">
    <div id="playlist-tracks-list" class="tracks-list"></div>`;
  document.getElementById('playlist-back-btn').onclick = () => { activePlaylist = null; loadLibraryView('playlists'); };
  const toolbar = document.getElementById('playlist-toolbar');
  const play = actionButton('Reproducir', 'play', () => {
    state.queue = [...playlist.tracks]; state.queueIndex = 0; playTrack(state.queue[0], true);
  }, 'pill-btn-accent');
  play.disabled = !playlist.tracks?.length;
  toolbar.append(play, actionButton('Aleatorio', 'shuffle', () => {
    if (!playlist.tracks?.length) return;
    state.queue = [...playlist.tracks]; state.queueIndex = Math.floor(Math.random() * state.queue.length);
    state.isShuffle = true; document.getElementById('shuffle-btn').classList.add('active'); playTrack(state.queue[state.queueIndex], true);
  }, 'pill-btn'), actionButton('Configurar playlist', 'more', () => playlistSettings(playlist)),
  actionButton('Compartir playlist (CSV)', 'external', () => exportPlaylist(playlist)));
  const render = () => {
    const list = document.getElementById('playlist-tracks-list');
    list.replaceChildren();
    const query = document.getElementById('playlist-search').value.toLocaleLowerCase();
    (playlist.tracks || []).forEach((track, index) => {
      if (!`${track.title} ${track.artist}`.toLocaleLowerCase().includes(query)) return;
      const row = createTrackRow(track);
      row.querySelector('.row-actions').append(actionButton('Quitar de la playlist', 'close', async () => {
        playlist.tracks.splice(index, 1); await storage.savePlaylist(playlist); loadPlaylistView(playlist);
      }));
      row.draggable = !query;
      row.ondragstart = e => e.dataTransfer.setData('text/plain', String(index));
      row.ondragover = e => e.preventDefault();
      row.ondrop = async e => {
        e.preventDefault(); if (query) return;
        const from = Number(e.dataTransfer.getData('text/plain'));
        if (!Number.isInteger(from) || from < 0 || from >= playlist.tracks.length) return;
        const [item] = playlist.tracks.splice(from, 1); playlist.tracks.splice(index, 0, item);
        await storage.savePlaylist(playlist); render();
      };
      list.append(row);
    });
    if (!list.children.length) list.textContent = query ? 'No se encontraron canciones.' : 'Agrega canciones desde el menú Más opciones.';
  };
  document.getElementById('playlist-search').oninput = render;
  render();
};

async function showTrackInfo(track) {
  const body = document.createElement('div');
  body.className = 'modal-body';
  body.innerHTML = `<h3>${escapeHTML(track.title)}</h3><p>${escapeHTML(track.artist || '')}</p><p>${escapeHTML(track.album || '')}</p>
    <p>${formatDuration(track.duration)} · ${await storage.getOfflineTrack(track.id) ? 'Descargada' : 'YouTube Music'}</p>`;
  const link = document.createElement('a');
  link.textContent = 'Abrir en YouTube'; link.href = `https://www.youtube.com/watch?v=${encodeURIComponent(track.id)}`;
  link.target = '_blank'; link.rel = 'noopener'; link.className = 'pill-btn';
  body.append(link);
  openDialog('Información de la canción', body);
}

function createDialogPreview(dialog) {
  const previewAudio = new Audio();
  previewAudio.preload = 'none';
  let activeId = '';
  let loading = false;
  let pausedMain = false;
  let switchedMain = false;
  const rowsById = new Map();

  const paintRow = (id) => {
    const entry = rowsById.get(id);
    if (!entry) return;
    const isActive = id === activeId;
    const isPlaying = isActive && !loading && !previewAudio.paused;
    entry.row.classList.toggle('is-previewing', isActive);
    entry.row.classList.toggle('is-loading', isActive && loading);
    entry.playBtn.setAttribute('aria-label', isPlaying ? 'Pausar' : 'Escuchar');
    entry.playBtn.title = isPlaying ? 'Pausar' : 'Escuchar';
    entry.playIcon.src = isPlaying ? 'icons/pause.svg' : 'icons/play.svg';
    const frac = isActive && Number.isFinite(previewAudio.duration) && previewAudio.duration > 0
      ? Math.max(0, Math.min(1, previewAudio.currentTime / previewAudio.duration))
      : 0;
    entry.bar.style.transform = `scaleX(${frac})`;
  };

  const stop = (resumeMain = false) => {
    const prev = activeId;
    activeId = '';
    loading = false;
    previewAudio.pause();
    previewAudio.removeAttribute('src');
    previewAudio.load();
    if (prev) paintRow(prev);
    if (resumeMain && pausedMain && !switchedMain && typeof audio !== 'undefined' && audio) {
      pausedMain = false;
      audio.play().catch(() => {});
    }
  };

  const toggle = (track) => {
    const id = String(track?.id || '').replace(/^local:/, '');
    if (!/^[A-Za-z0-9_-]{11}$/.test(id)) return;
    if (activeId === id) {
      if (loading || !previewAudio.paused) {
        previewAudio.pause();
        loading = false;
        paintRow(id);
      } else {
        previewAudio.play().catch(() => {});
        paintRow(id);
      }
      return;
    }
    const prev = activeId;
    activeId = id;
    loading = true;
    if (prev) paintRow(prev);
    if (typeof audio !== 'undefined' && audio && !audio.paused) {
      pausedMain = true;
      audio.pause();
    }
    previewAudio.volume = typeof state !== 'undefined' && Number.isFinite(state.volume) ? state.volume : 0.8;
    previewAudio.muted = typeof state !== 'undefined' ? !!state.isMuted : false;
    previewAudio.src = apiUrl(`api/stream/${encodeURIComponent(id)}`);
    paintRow(id);
    previewAudio.play().catch(() => {
      if (activeId === id) {
        loading = false;
        paintRow(id);
      }
    });
  };

  previewAudio.addEventListener('playing', () => { loading = false; if (activeId) paintRow(activeId); });
  previewAudio.addEventListener('waiting', () => { loading = true; if (activeId) paintRow(activeId); });
  previewAudio.addEventListener('pause', () => { if (activeId) paintRow(activeId); });
  previewAudio.addEventListener('timeupdate', () => { if (activeId) paintRow(activeId); });
  previewAudio.addEventListener('ended', () => {
    const prev = activeId;
    activeId = '';
    loading = false;
    if (prev) paintRow(prev);
  });
  previewAudio.addEventListener('error', () => {
    const prev = activeId;
    activeId = '';
    loading = false;
    if (prev) paintRow(prev);
    if (typeof showToast === 'function') showToast('No se pudo reproducir la vista previa.');
  });

  const restoreContextMenu = () => {
    const menu = document.getElementById('track-context-menu');
    if (menu && menu.parentElement === dialog) {
      menu.style.display = 'none';
      document.body.appendChild(menu);
    }
  };

  dialog.addEventListener('close', () => {
    restoreContextMenu();
    stop(true);
  });

  const seedCard = (seed) => {
    const card = document.createElement('div');
    card.className = 'preview-seed-card';
    const thumb = escapeHTML(seed.thumbnail || (seed.id ? `https://i.ytimg.com/vi/${seed.id}/hqdefault.jpg` : 'logo_complete.png'));
    card.innerHTML = `
      <img src="${thumb}" class="preview-seed-cover" alt="${escapeHTML(seed.title || '')}" />
      <div class="preview-seed-meta">
        <div class="preview-seed-title">${escapeHTML(seed.title || '')}</div>
        <div class="preview-seed-artist">${escapeHTML(seed.artist || seed.channel || '')}</div>
      </div>
      <span class="preview-seed-badge">Actual</span>
    `;
    return card;
  };

  const buildRow = (track, list, index) => {
    const id = String(track.id || '').replace(/^local:/, '');
    const row = document.createElement('div');
    row.className = 'preview-track-row';
    const thumb = escapeHTML(track.thumbnail || (id ? `https://i.ytimg.com/vi/${id}/hqdefault.jpg` : 'logo_complete.png'));
    const dur = formatDuration(track.duration);
    const plays = typeof webTrackPlays === 'function' ? webTrackPlays(track) : 0;
    const artistText = track.artist || track.channel || '';
    row.innerHTML = `
      <img src="${thumb}" class="preview-row-cover" loading="lazy" alt="${escapeHTML(track.title || '')}" />
      <div class="preview-row-meta">
        <div class="preview-row-title">${escapeHTML(track.title || '')}</div>
        <div class="preview-row-sub">${escapeHTML(artistText)}</div>
      </div>
      <span class="row-plays preview-row-plays" ${plays > 0 ? '' : 'hidden'} title="${plays} reproducciones"><span class="plays-icon" aria-hidden="true"></span><span class="row-plays-num">${plays}</span></span>
      <div class="row-duration preview-row-dur">${dur && dur !== '0:00' ? dur : ''}</div>
      <div class="preview-row-actions">
        <button type="button" class="preview-play-btn" title="Escuchar" aria-label="Escuchar">
          <img src="icons/play.svg" alt="" />
        </button>
        <button type="button" class="icon-btn fav-btn" title="Favorito" aria-label="Favorito">
          <img src="icons/heart.svg" alt="Favorito" />
        </button>
        <button type="button" class="icon-btn more-btn" title="Más opciones" aria-label="Más opciones">
          <img src="icons/more.svg" alt="Opciones" />
        </button>
      </div>
      <div class="preview-row-progress"></div>
    `;
    const playBtn = row.querySelector('.preview-play-btn');
    const playIcon = playBtn.querySelector('img');
    const favBtn = row.querySelector('.fav-btn');
    const favIcon = favBtn.querySelector('img');
    const moreBtn = row.querySelector('.more-btn');
    const bar = row.querySelector('.preview-row-progress');
    rowsById.set(id, { row, playBtn, playIcon, bar });

    if (typeof storage !== 'undefined' && storage?.isFavorite) {
      storage.isFavorite(track.id).then((isFav) => {
        favIcon.src = isFav ? 'icons/heart_filled.svg' : 'icons/heart.svg';
      }).catch(() => {});
    }

    playBtn.addEventListener('click', (e) => { e.stopPropagation(); toggle(track); });
    row.addEventListener('click', (e) => {
      if (e.target.closest('.preview-row-actions')) return;
      toggle(track);
    });
    favBtn.addEventListener('click', async (e) => {
      e.stopPropagation();
      if (typeof storage === 'undefined' || !storage?.toggleFavorite) return;
      const isNowFav = await storage.toggleFavorite(track);
      favIcon.src = isNowFav ? 'icons/heart_filled.svg' : 'icons/heart.svg';
      if (typeof showToast === 'function') showToast(isNowFav ? 'Guardado en Favoritos' : 'Eliminado de Favoritos');
    });
    moreBtn.addEventListener('click', (e) => {
      e.stopPropagation();
      const menu = document.getElementById('track-context-menu');
      if (menu && typeof openTrackContextMenu === 'function') {
        dialog.appendChild(menu);
        openTrackContextMenu(e, track);
        const onMenuPick = (ev) => {
          const item = ev.target.closest('#ctx-add-playlist, #ctx-play-toggle');
          if (item) {
            if (item.id === 'ctx-play-toggle') switchedMain = true;
            setTimeout(() => { restoreContextMenu(); stop(false); dialog.close(); }, 0);
          }
          menu.removeEventListener('click', onMenuPick);
        };
        menu.addEventListener('click', onMenuPick);
      }
    });
    return row;
  };

  return { seedCard, buildRow, stop, markSwitched: () => { switchedMain = true; } };
}

async function showAlternatives(track) {
  const wrap = document.createElement('div'); wrap.className = 'modal-body preview-modal-body';
  const listEl = document.createElement('div'); listEl.className = 'tracks-list preview-tracks-list'; listEl.textContent = 'Buscando alternativas…';
  const dialog = openDialog('Ver alternativas', wrap);
  const preview = createDialogPreview(dialog);
  wrap.append(preview.seedCard(track), listEl);
  try {
    const response = await fetch(apiUrl(`api/search?q=${encodeURIComponent(`${track.title} ${track.artist || ''}`)}&type=songs`));
    if (!response.ok) throw new Error();
    const tracks = (await response.json()).filter(t => t && t.id && t.id !== track.id);
    listEl.replaceChildren();
    tracks.forEach((t, idx) => listEl.append(preview.buildRow(t, tracks, idx)));
    if (!listEl.children.length) listEl.textContent = 'No se encontraron otras grabaciones.';
  } catch { listEl.textContent = 'No se pudo buscar. Revisa tu conexión e inténtalo de nuevo.'; }
}

async function showSimilar(track) {
  const videoId = String(track.id || '').replace(/^local:/, '');
  const wrap = document.createElement('div'); wrap.className = 'modal-body preview-modal-body';
  const listEl = document.createElement('div'); listEl.className = 'tracks-list preview-tracks-list'; listEl.textContent = 'Buscando canciones similares…';
  const dialog = openDialog('Canciones similares', wrap);
  const preview = createDialogPreview(dialog);
  wrap.append(preview.seedCard(track), listEl);
  if (!/^[A-Za-z0-9_-]{11}$/.test(videoId)) { listEl.textContent = 'Esta canción no tiene similares disponibles.'; return; }
  try {
    const response = await fetch(apiUrl(`api/related/${videoId}?count=15`));
    if (!response.ok) throw new Error();
    const raw = await response.json();
    const tracks = (Array.isArray(raw) ? raw : []).filter(t => t && t.id && t.id !== track.id && t.kind !== 'video').slice(0, 15);
    listEl.replaceChildren();
    tracks.forEach((t, idx) => listEl.append(preview.buildRow(t, tracks, idx)));
    if (!listEl.children.length) listEl.textContent = 'No se encontraron canciones similares.';
  } catch { listEl.textContent = 'No se pudo buscar. Revisa tu conexión e inténtalo de nuevo.'; }
}

function setupAccessibility() {
  const enhance = root => {
    root.querySelectorAll('button').forEach(button => {
      if (!button.textContent.trim() && !button.hasAttribute('aria-label')) button.setAttribute('aria-label', button.title || button.querySelector('img')?.alt || 'Cerrar');
    });
    root.querySelectorAll('.artist-bubble,.for-you-card,.album-card,.row-item').forEach(item => {
      if (item.hasAttribute('tabindex')) return;
      item.tabIndex = 0;
      item.addEventListener('keydown', e => {
        if (e.target !== item) return;
        if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); item.click(); }
      });
    });
    root.querySelectorAll('.modal-backdrop').forEach(modal => {
      modal.setAttribute('role', 'dialog'); modal.setAttribute('aria-modal', 'true');
      const heading = modal.querySelector('h2');
      if (heading) { heading.id ||= modal.id + '-title'; modal.setAttribute('aria-labelledby', heading.id); }
    });
  };
  enhance(document);
  new MutationObserver(mutations => {
    for (const mutation of mutations) for (const node of mutation.addedNodes) if (node.nodeType === 1) enhance(node.parentElement || node);
  }).observe(document.body, { childList: true, subtree: true });
  document.addEventListener('keydown', e => {
    const modal = [...document.querySelectorAll('.modal-backdrop')].reverse().find(el => el.style.display !== 'none');
    if (e.key === 'Escape') {
      closeTrackContextMenu();
      if (modal) modal.style.display = 'none';
      for (const id of ['close-queue-btn', 'close-lyrics-btn']) document.getElementById(id).click();
      return;
    }
    if (modal && e.key === 'Tab') {
      const controls = [...modal.querySelectorAll('button,input,textarea,select,a[href]')].filter(el => el.getClientRects().length && !el.disabled);
      const first = controls[0], last = controls.at(-1);
      if (e.shiftKey && (document.activeElement === first || !modal.contains(document.activeElement))) { e.preventDefault(); last?.focus(); }
      else if (!e.shiftKey && (document.activeElement === last || !modal.contains(document.activeElement))) { e.preventDefault(); first?.focus(); }
      return;
    }
    if (e.code === 'Space' && !modal && !document.querySelector('dialog[open]') && !e.target.closest('input,textarea,select,button,[tabindex]')) { e.preventDefault(); togglePlayPause(); }
  });
}

document.addEventListener('DOMContentLoaded', () => {
  const menu = document.getElementById('track-context-menu');
  const save = actionButton('Guardar archivo', 'save', async () => {
    const track = state.contextMenuTrack; closeTrackContextMenu();
    const stored = track && await storage.getOfflineTrack(track.id);
    if (!stored?.audioBlob) { showToast('Primero descarga o importa esta canción.'); return; }
    const mime = stored.audioBlob.type.split(';')[0];
    const extension = {'audio/mpeg':'mp3','video/mp4':'mp4','audio/mp4':'m4a','audio/wav':'wav','audio/webm':'webm','audio/ogg':'ogg','audio/flac':'flac'}[mime] || 'audio';
    saveBlob(stored.audioBlob, (track.title || track.id).replace(/[\\/:*?"<>|]/g, '_') + '.' + extension);
  }, 'context-item');
  save.id='ctx-save-file'; menu.append(save);
  for (const [label, icon, action] of [['Canciones similares', 'music', showSimilar], ['Ver alternativas', 'sparkle', showAlternatives], ['Información de la canción', 'info', showTrackInfo]]) {
    menu.append(actionButton(label, icon, () => { const track = state.contextMenuTrack; closeTrackContextMenu(); if (track) action(track); }, 'context-item'));
  }
  const nav = document.getElementById('nav-library');
  nav.querySelector('.nav-label').dataset.desktopLabel = 'Mi música';
  const mobileHeader = document.createElement('div'); mobileHeader.className = 'mobile-player-top';
  mobileHeader.append(actionButton('Cerrar reproductor', 'collapse', () => document.body.classList.remove('player-expanded'), 'icon-btn close-expanded-player'));
  const modes = document.createElement('div'); modes.className = 'mobile-player-modes';
  modes.append(actionButton('MP3', '', () => setInlineVideo(false), 'pill-btn-sm'),
    actionButton('MP4', '', () => setInlineVideo(true), 'pill-btn-sm'),
    actionButton('Letra', '', () => document.getElementById('lyrics-toggle-btn').click(), 'pill-btn-sm'));
  mobileHeader.append(modes, actionButton('Favorito', 'heart', () => document.getElementById('player-fav-btn').click(), 'icon-btn mobile-player-action'),
    actionButton('Más opciones', 'more', e => {
      const active = window.MusicBoxConnect?.getDisplayTrack?.() || state.currentTrack;
      if (active) openTrackContextMenu(e, active);
    }, 'icon-btn more-btn mobile-player-action'));
  document.getElementById('bottom-player').prepend(mobileHeader);
  const modeButtons = [...modes.children];
  let modeTrack = null;
  let modeLyricsReady = false;
  let updateModes = () => {
    const track = window.MusicBoxConnect?.getDisplayTrack?.() || state.currentTrack;
    const remoteMode = Boolean(window.MusicBoxConnect?.isControllingRemote?.());
    const noClip = remoteMode || (!!track && videoClips.get(track.id) === false);
    const toggle = document.getElementById('video-toggle-btn');
    if (toggle) toggle.hidden = noClip;
    const lyricsBtn = document.getElementById('lyrics-toggle-btn');
    if (lyricsBtn) lyricsBtn.hidden = !(!!track && modeLyricsReady);
    const available = [true, !!track && !noClip && (!track.id.startsWith('local:') || audio.videoWidth > 0),
      !!track && modeLyricsReady];
    // Los chips aparecen al instante con su animación, pero solo se ocultan si la ausencia se mantiene: así no parpadean al cambiar de canción.
    modeButtons.forEach((button, index) => {
      const apply = (hidden) => {
        button.classList.toggle('mode-unavailable', hidden);
        button.setAttribute('aria-hidden', String(hidden));
        button.tabIndex = hidden ? -1 : 0;
      };
      clearTimeout(button._hideTimer);
      if (available[index]) apply(false);
      else if (button.classList.contains('mode-unavailable')) apply(true);
      else button._hideTimer = setTimeout(() => { if (!button.classList.contains('mode-unavailable')) apply(true); }, 1800);
    });
  };
  const priorPlayerUI = updatePlayerBarUI;
  updatePlayerBarUI = function(track) {
    const changed = modeTrack !== track?.id;
    priorPlayerUI(track);
    if (changed) {
      modeTrack = track?.id;
      modeLyricsReady = false;
      const drawer = document.getElementById('lyrics-drawer');
      const btn = document.getElementById('lyrics-toggle-btn');
      if (drawer) drawer.classList.remove('open');
      if (btn) { btn.classList.remove('active'); btn.hidden = true; }
      document.body.classList.remove('lyrics-open');
      window.syncSideDrawerState?.();
    }
    updateModes();
  };
  const priorRenderLyrics = renderLyrics;
  renderLyrics = function(data) {
    priorRenderLyrics(data);
    modeLyricsReady = !!data?.lines?.length;
    const wantsLyrics = localStorage.getItem('musicbox_lyrics_open') !== '0';
    if (document.body.classList.contains('player-expanded') && localStorage.getItem('musicbox_lyrics_open') === null) {
      state.lyricsOpen = true;
    } else {
      state.lyricsOpen = localStorage.getItem('musicbox_lyrics_open') === '1' || (document.body.classList.contains('player-expanded') && wantsLyrics);
    }
    const drawer = document.getElementById('lyrics-drawer');
    const btn = document.getElementById('lyrics-toggle-btn');
    if (drawer) drawer.classList.toggle('open', !!state.lyricsOpen && modeLyricsReady);
    if (btn) {
      btn.hidden = !modeLyricsReady;
      btn.classList.toggle('active', !!state.lyricsOpen && modeLyricsReady);
    }
    document.body.classList.toggle('lyrics-open', !!state.lyricsOpen && modeLyricsReady);
    window.syncSideDrawerState?.();
    updateModes();
  };
  audio.addEventListener('loadedmetadata', () => updateModes());
  document.addEventListener('musicbox:video-clip', () => updateModes());
  updateModes();
  // El chip activo se rellena y los demás mantienen buen contraste (igual que en escritorio y Android).
  const paintModes = () => {
    const video = document.getElementById('video-toggle-btn')?.classList.contains('active') && document.getElementById('video-dock') && !document.getElementById('video-dock').classList.contains('dock-hidden');
    const lyrics = document.getElementById('lyrics-toggle-btn')?.classList.contains('active') && !document.getElementById('lyrics-drawer')?.classList.contains('mode-unavailable');
    [!video, !!video, !!lyrics].forEach((on, index) => { modeButtons[index].classList.toggle('mode-active', on); modeButtons[index].setAttribute('aria-pressed', String(on)); });
  };
  const modeObserver = new MutationObserver(paintModes);
  for (const id of ['video-toggle-btn', 'lyrics-toggle-btn', 'video-dock']) { const node = document.getElementById(id); if (node) modeObserver.observe(node, { attributes: true, attributeFilter: ['class'] }); }
  const afterModes = updateModes;
  updateModes = () => { afterModes(); paintModes(); };
  paintModes();
  document.querySelector('.now-playing-cover-wrap').tabIndex = 0;
  const openPlayer = () => {
    const active = window.MusicBoxConnect?.getDisplayTrack?.() || state.currentTrack;
    if (matchMedia('(max-width:680px), (pointer:coarse) and (max-height:600px)').matches && active) document.body.classList.add('player-expanded');
  };
  document.querySelector('.player-left').addEventListener('click', e => { if (!e.target.closest('button,.player-source')) openPlayer(); });
  document.querySelector('.now-playing-cover-wrap').addEventListener('keydown', e => { if (e.key === 'Enter') openPlayer(); });
  const miniQueue = actionButton('Abrir cola', 'queue', () => document.getElementById('queue-toggle-btn').click(), 'control-btn mini-queue');
  document.querySelector('.player-controls').insertBefore(miniQueue, document.getElementById('next-btn'));
  const miniMore = actionButton('Más opciones', 'more', e => {
    const active = window.MusicBoxConnect?.getDisplayTrack?.() || state.currentTrack;
    if (active) openTrackContextMenu(e, active);
  }, 'control-btn mini-more more-btn');
  document.querySelector('.player-controls').append(miniMore);
  let lastCompactNav = null;
  const updateMobile = () => {
    const compact = matchMedia('(max-width:680px), (pointer:coarse) and (max-height:600px)').matches;
    if (compact !== lastCompactNav) {
      lastCompactNav = compact;
      nav.querySelector('.nav-label').textContent = compact ? 'Música' : 'Mi música';
    }
    const active = window.MusicBoxConnect?.getDisplayTrack?.() || state.currentTrack;
    document.body.classList.toggle('has-track', !!active);
    if (!document.body.classList.contains('player-expanded')) document.body.classList.remove('cover-zoom');
    const main = document.getElementById('main-content');
    const accountButton = main.querySelector('.mobile-account');
    if (state.activeView === 'library') accountButton?.remove();
    else if (main.querySelector('h1') && !accountButton) {
      const account = actionButton('Cuenta', 'account', () => document.getElementById('settings-btn').click(), 'icon-btn mobile-account');
      main.prepend(account);
    }
  };
  new MutationObserver(updateMobile).observe(document.getElementById('main-content'), { childList:true });
  new MutationObserver(updateMobile).observe(document.getElementById('player-title'), { childList:true });
  window.addEventListener('resize', updateMobile);
  updateMobile();
  let touchStart = null;
  const cover = document.querySelector('.now-playing-cover-wrap');
  const lyricsDrawer = document.getElementById('lyrics-drawer');
  const lyricsHome = document.querySelector('.main-view-wrap');
  const syncLyricsHost = () => {
    if (!lyricsDrawer || !lyricsHome) return;
    const expanded = document.body.classList.contains('player-expanded');
    const playerCenter = document.querySelector('.player-center');
    if (expanded) {
      if (playerCenter && lyricsDrawer.parentElement !== playerCenter.parentElement) playerCenter.before(lyricsDrawer);
    } else if (lyricsDrawer.parentElement !== lyricsHome) {
      lyricsHome.append(lyricsDrawer);
    }
  };
  syncLyricsHost();
  const slot = document.createElement('div'); slot.style.display = 'contents'; cover.before(slot); slot.append(cover);
  let coverRest = null, coverAnimation = null, zoomed = false;
  const coverFrame = () => {
    const { left, top, width, height } = cover.getBoundingClientRect();
    return { left: left + 'px', top: top + 'px', width: width + 'px', height: height + 'px',
      borderRadius: getComputedStyle(cover).borderRadius };
  };
  const animateCover = (from, to, finish) => {
    coverAnimation?.cancel();
    Object.assign(cover.style, to);
    if (matchMedia('(prefers-reduced-motion:reduce)').matches) { finish?.(); return; }
    const animation = cover.animate([from, to], {duration:320,easing:'cubic-bezier(.2,.8,.2,1)'});
    coverAnimation = animation;
    animation.finished.then(() => {
      if (coverAnimation === animation) { coverAnimation = null; finish?.(); }
    }).catch(() => {});
  };
  const zoomKey = () => state.videoDockOpen ? 'musicbox_zoom_mp4' : 'musicbox_zoom_mp3';
  const zoomWidth = () => {
    const drawer = document.getElementById('lyrics-drawer');
    const besideLyrics = matchMedia('(min-width:681px) and (min-height:601px), (min-width:681px) and (pointer:fine)').matches && drawer.classList.contains('open');
    return besideLyrics ? Math.max(1, drawer.getBoundingClientRect().left - 19) : innerWidth;
  };
  // En modo inmersivo la portada ocupa todo el alto libre entre la cabecera y los controles; antes quedaba un hueco muerto
  // porque el título seguía a la altura de la portada pequeña.
  const fillFreeHeight = () => {
    if (!coverRest) return;
    const info=document.querySelector('.now-playing-info'),center=document.querySelector('.player-center');
    const compact=matchMedia('(max-width:680px)').matches&&state.lyricsOpen;
    const end=compact?document.getElementById('lyrics-drawer').getBoundingClientRect().top:center.getBoundingClientRect().top;
    const available=end-slot.getBoundingClientRect().top-info.getBoundingClientRect().height-44;
    const height=Math.max(1,compact?Math.min(innerHeight*.24,available):available);
    slot.style.height=height+'px';slot.style.width='100%';
  };
  const expandedFrame = () => ({
    left:'0px', top:'0px', width:zoomWidth()+'px',
    height:Math.max(1, document.querySelector('.now-playing-info').getBoundingClientRect().top)+'px',
    borderRadius:'0px'
  });
  const restoreCover = (animate = true) => {
    if (animate) {localStorage.setItem(zoomKey(), '0');if(zoomKey()==='musicbox_zoom_mp3')accountPreference('zoomMp3',false);}
    zoomed = false;
    const finish = () => {
      coverAnimation?.cancel();
      coverAnimation = null;
      cover.removeAttribute('style');
      slot.style.cssText = 'display:contents';
      document.body.classList.remove('cover-zoom');
      coverRest = null;
    };
    if (!coverRest || !animate) { finish(); return; }
    slot.style.height = coverRest.height;
    const {left,top,width,height} = slot.getBoundingClientRect();
    animateCover(coverFrame(), {left:left+'px', top:top+'px', width:width+'px', height:height+'px',
      borderRadius:coverRest.borderRadius}, finish);
  };
  const toggleCover = (remember = true) => {
    if (zoomed) { restoreCover(); return; }
    if (remember) {localStorage.setItem(zoomKey(), '1');if(zoomKey()==='musicbox_zoom_mp3')accountPreference('zoomMp3',true);}
    const before = coverFrame();
    if (!coverRest) {
      coverRest = before;
      Object.assign(slot.style, {display:'block', flex:'none', alignSelf:'center', width:before.width, height:before.height});
      Object.assign(cover.style, {position:'fixed', margin:'0', maxWidth:'none', minWidth:'0', zIndex:'1'});
    }
    zoomed = true;
    document.body.classList.add('cover-zoom');
    fillFreeHeight();
    animateCover(before, expandedFrame());
  };
  // El zoom elegido se recuerda: al abrir de nuevo el reproductor grande vuelve como se dejó.
  let wasPlayerExpanded = document.body.classList.contains('player-expanded');
  new MutationObserver(()=>{
    syncLyricsHost();
    const expanded=document.body.classList.contains('player-expanded');
    const exitedExpanded = wasPlayerExpanded && !expanded;
    wasPlayerExpanded = expanded;
    if(expanded&&localStorage.getItem('musicbox_lyrics_open')!=='0'&&modeLyricsReady&&!state.lyricsOpen){
      state.lyricsOpen=true;
      document.getElementById('lyrics-drawer')?.classList.add('open');
      document.getElementById('lyrics-toggle-btn')?.classList.add('active');
      document.body.classList.add('lyrics-open');
      paintModes();
    } else if (exitedExpanded && state.lyricsOpen && matchMedia('(max-width:680px), (pointer:coarse) and (max-height:600px)').matches) {
      state.lyricsOpen = false;
      document.getElementById('lyrics-drawer')?.classList.remove('open');
      document.getElementById('lyrics-toggle-btn')?.classList.remove('active');
      document.body.classList.remove('lyrics-open');
      window.syncSideDrawerState?.();
      paintModes();
    }
    if(coverRest&&!expanded)restoreCover(false);
    else if(expanded&&!coverRest&&localStorage.getItem(zoomKey())==='1')requestAnimationFrame(()=>requestAnimationFrame(()=>{if(document.body.classList.contains('player-expanded')&&!coverRest)toggleCover(false);}));
  }).observe(document.body,{attributes:true,attributeFilter:['class']});
  let zoomLayoutFrame=0;
  const fitZoom = () => {
    if(zoomLayoutFrame)return;
    zoomLayoutFrame=requestAnimationFrame(()=>{
      zoomLayoutFrame=0;
      if(zoomed){fillFreeHeight();Object.assign(cover.style,expandedFrame());}
    });
  };
  window.addEventListener('resize',fitZoom);
  const zoomObserver=new ResizeObserver(fitZoom);
  for(const selector of ['.player-left','.player-center','.now-playing-info','#lyrics-drawer']){
    const element=document.querySelector(selector);if(element)zoomObserver.observe(element);
  }
  document.getElementById('lyrics-drawer').addEventListener('transitionend',fitZoom);
  new MutationObserver(fitZoom).observe(document.getElementById('video-dock'),{attributes:true,attributeFilter:['class']});
  document.addEventListener('keydown',event=>{if(event.key==='Escape'&&coverRest){event.stopImmediatePropagation();restoreCover();}},true);
  document.querySelector('.now-playing-cover-wrap').addEventListener('pointerdown', e => { touchStart = {x:e.clientX,y:e.clientY}; });
  document.querySelector('.now-playing-cover-wrap').addEventListener('pointerup', e => {
    if (!touchStart) return;
    const dx=e.clientX-touchStart.x,dy=e.clientY-touchStart.y; touchStart=null;
    if (document.body.classList.contains('player-expanded') && Math.abs(dx)<10 && Math.abs(dy)<10) toggleCover();
    else if (document.body.classList.contains('player-expanded') && dy>80 && Math.abs(dx)<60) document.body.classList.remove('player-expanded');
    else if (Math.abs(dx)>80 && Math.abs(dy)<50) dx<0 ? playNext() : playPrevious();
  });
  const settingsBody = document.querySelector('#settings-modal .modal-scroll-body');
  mountArtworkPreferences(settingsBody);
  document.addEventListener('pointerdown', () => document.body.classList.add('pointer-input'), true);
  document.addEventListener('keydown', () => document.body.classList.remove('pointer-input'), true);
  const links = document.createElement('div'); links.className = 'collection-toolbar mobile-account-links';
  links.append(actionButton('Descargas', 'download', () => { document.getElementById('settings-modal').style.display = 'none'; loadDownloadsView(); }, 'pill-btn'),
    actionButton('Historial', 'history', () => { document.getElementById('settings-modal').style.display = 'none'; loadHistoryView(); }, 'pill-btn'));
  links.append(actionButton('Dispositivos', 'info', showDevices, 'pill-btn'));
  settingsBody.querySelector('.settings-user-card').after(links);
  setupAccessibility();
  // Keep the iframe visible only after a song has actually been selected.
  document.getElementById('video-dock').classList.add('dock-hidden');
  state.videoDockOpen = false;
});

async function showDevices() {
  const body=document.createElement('div'); body.className='modal-body';
  const dialog=openDialog('Dispositivos',body);
  if (!state.user?.authenticated || !fbDb) { body.textContent='Inicia sesión con Google para ver los dispositivos de tu cuenta.'; return; }
  const uid=state.user.uid;
  try {
    const ref=fbDb.collection('users').doc(uid).collection('state').doc('musicbox');
    const snap=await ref.get(); const remote=snap.exists?JSON.parse(snap.data().payload || '{}'):{};
    for (const [id,device] of Object.entries(remote.devices || {})) {
      const row=document.createElement('div'); row.className='settings-row';
      const name=document.createElement('span'); name.textContent=`${device.name || device.platform || 'Dispositivo'}${id === webDeviceId ? ' · Este navegador' : ''}`;
      row.append(name);
      if (id !== webDeviceId) row.append(actionButton('Desconectar', 'logout', async () => {
        if (!await confirmAction('Desconectar dispositivo',`¿Cerrar la sesión de «${device.name || device.platform || 'Dispositivo'}»?`)) return;
        try {
          if (state.user?.uid !== uid) return;
          await fbDb.collection('users').doc(uid).collection('state').doc('revocations').set({['d_'+id]:Date.now()},{merge:true});
          await fbDb.runTransaction(async transaction=>{
            const current=await transaction.get(ref); const payload=JSON.parse(current.data().payload || '{}');
            delete payload.devices?.[id]; transaction.set(ref,{payload:JSON.stringify(payload)},{merge:true});
          });
          row.remove(); showToast('Dispositivo desconectado');
        } catch { showToast('No se pudo desconectar el dispositivo. Reintenta.'); }
      }, 'pill-btn-danger'));
      body.append(row);
    }
    if (!body.children.length) body.textContent='No hay dispositivos registrados.';
  } catch { body.textContent='No se pudo consultar la cuenta. Revisa tu conexión.'; }
}

async function importLocalFiles(folder = false) {
  const input = document.createElement('input'); input.type = 'file'; input.accept = 'audio/*,video/mp4'; input.multiple = true;
  if (folder === true) input.webkitdirectory = true;
  input.onchange = async () => {
    let count = 0;
    for (const file of input.files) {
      if (!file.type.startsWith('audio/') && file.type !== 'video/mp4') continue;
      const id = 'local:' + (file.webkitRelativePath || file.name) + ':' + file.size + ':' + file.lastModified;
      const track = { id, title: file.name.replace(/\.[^.]+$/, ''), artist:'Archivo local', duration:0,
        thumbnail:'logo_complete.png', folder: file.webkitRelativePath?.split('/').slice(0,-1).join('/') || 'Archivos importados' };
      try { await storage.saveOfflineTrack(track, file, null); count++; }
      catch { showToast('No hay espacio suficiente para importar más archivos.'); break; }
    }
    showToast(`${count} canciones importadas`); loadLibraryView();
  };
  input.click();
}

async function importPlaylistDialog() {
  const form = document.createElement('form'); form.className = 'modal-body playlist-form';
  form.innerHTML = `<p>Pega el enlace de una playlist pública de YouTube, Spotify, Deezer, Apple Music o SoundCloud.</p>
    <label>Enlace<input name="url" type="url" class="modal-input" required placeholder="https://…"></label>
    <div id="import-preview"></div><p id="import-status" role="status"></p>
    <div class="modal-actions"><button class="pill-btn-accent" type="submit">Revisar playlist</button></div>`;
  const dialog = openDialog('Importar playlist', form);
  const status = form.querySelector('#import-status');
  const submit = form.querySelector('[type=submit]');
  const controller = new AbortController();
  dialog.addEventListener('close', () => controller.abort());
  let preview = null;
  form.onsubmit = async e => {
    e.preventDefault(); submit.disabled = true;
    try {
      if (!preview) {
        status.textContent = 'Leyendo playlist…';
        const response = await fetch(apiUrl(`api/import/preview?url=${encodeURIComponent(form.elements.url.value)}`), {signal:controller.signal});
        const data = await response.json();
        if (!response.ok) throw new Error(data.detail || 'No se pudo leer la playlist.');
        preview = data;
        form.elements.url.disabled = true;
        const panel = form.querySelector('#import-preview');
        panel.innerHTML = `<label>Nombre<input name="name" class="modal-input" required maxlength="80" value="${escapeHTML(preview.name)}"></label>
          <div class="import-range"><label>Desde<input type="number" name="first" min="1" max="${preview.tracks.length}" value="1" class="modal-input"></label>
          <label>Hasta<input type="number" name="last" min="1" max="${preview.tracks.length}" value="${preview.tracks.length}" class="modal-input"></label></div>`;
        const list = document.createElement('div'); list.className = 'import-preview-list';
        preview.tracks.forEach((track,index) => { const row = document.createElement('p'); row.textContent = `${index + 1}. ${track.title} · ${track.artist}`; list.append(row); });
        panel.append(list);
        status.textContent = `${preview.tracks.length} canciones. Revisa el nombre y el rango antes de importar.`;
        submit.textContent = 'Importar canciones';
      } else {
        const name = form.elements.name.value.trim();
        if (!name || name === 'Favoritos' || (await storage.getAllPlaylists()).some(pl => pl.name.toLocaleLowerCase() === name.toLocaleLowerCase())) throw new Error('Elige un nombre de playlist que no exista.');
        const first = Number(form.elements.first.value), last = Number(form.elements.last.value);
        if (first > last) throw new Error('El rango de canciones no es válido.');
        const selected = preview.tracks.slice(first - 1,last), tracks = [], seen = new Set(); let skipped = 0;
        for (let i = 0; i < selected.length; i++) {
          if (controller.signal.aborted || !dialog.open) return;
          status.textContent = `Buscando coincidencias: ${i + 1} / ${selected.length}`;
          const source = selected[i]; let track = source.direct;
          if (!track) {
            const response = await fetch(apiUrl('api/import/match'), {method:'POST', headers:{'Content-Type':'application/json'}, body:JSON.stringify({title:source.title,artist:source.artist,seconds:source.seconds}),signal:controller.signal});
            if (!response.ok) throw new Error('No se pudo buscar una coincidencia. Reintenta la importación.');
            track = await response.json();
          }
          if (track?.id && !seen.has(track.id)) { seen.add(track.id); tracks.push(track); } else skipped++;
        }
        if (!tracks.length) throw new Error('No se encontraron coincidencias seguras. No se creó una playlist vacía.');
        const playlist = {id:'pl_' + Date.now(),name,tracks,createdAt:Date.now()};
        await storage.savePlaylist(playlist);
        dialog.close(); loadPlaylistView(playlist); showToast(`${tracks.length} canciones importadas${skipped ? ` · ${skipped} sin coincidencia segura` : ''}`);
      }
    } catch (error) { if (error.name !== 'AbortError') status.textContent = error.message; }
    finally { submit.disabled = false; }
  };
}

// The dictionary is shared with desktop; dynamic DOM is translated when it renders.
function applyLanguage() {
  const language = state.language === 'auto' ? navigator.language.slice(0, 2) : state.language;
  const nextLang = language === 'en' ? 'en' : 'es';
  if (document.documentElement.lang !== nextLang) document.documentElement.lang = nextLang;
  document.querySelectorAll('[data-lang]').forEach(button=>button.classList.toggle('active',button.dataset.lang===state.language));
  if (window.musicboxTranslate) window.musicboxTranslate(document.body, language);
}

let reconcilingDownloads=false;
let reconcileDownloadsAgain=false;
let reconcileInFlight=null;
// Si ya hay una pasada en curso se pide otra y se devuelve la misma promesa: quien espera obtiene el resultado completo,
// no un retorno inmediato mientras la descarga todavía no empezó.
function runAutoDownloads() {
  if (!navigator.onLine || !state.webDownloadsEnabled) return Promise.resolve();
  if (reconcilingDownloads) {
    reconcileDownloadsAgain=true;
    return reconcileInFlight;
  }
  reconcilingDownloads=true;
  reconcileInFlight=reconcileAutoDownloads();
  return reconcileInFlight;
}
const AUTO_DOWNLOAD_REFUSALS = 3;
let autoDownloadPausedNotice = false, autoDownloadRetryTimer = 0;
async function reconcileAutoDownloads() {
  try {
    for (const playlist of await storage.getAllPlaylists()) {
      if (!playlist.autoDownload) continue;
      const tracks = [];
      for (const track of playlist.tracks || []) {
        if (/^[A-Za-z0-9_-]{11}$/.test(track.id) && !(await storage.getOfflineTrack(track.id))?.audioBlob?.size) tracks.push(track);
      }
      if (!tracks.length) continue;
      const batch = { total: tracks.length, done: 0, activeId: '', phase: 'running' };
      autoDownloadBatches.set(playlist.id, batch);
      scheduleDownloadFeedback();
      let blocked = false, refusals = 0;
      for (const track of tracks) {
        if (!navigator.onLine) break;
        batch.activeId = track.id;
        lastDownloadFailure = null;
        const saved = (await storage.getOfflineTrack(track.id))?.audioBlob?.size ||
          (!downloadJobs.has(track.id) && await downloadTrackForOffline(track, null, true));
        if (saved) batch.done++;
        scheduleDownloadFeedback();
        // Varios 503 seguidos: YouTube no deja descargar al servidor. Seguir solo repetiría el mismo error con cada
        // canción. Un fallo suelto (un vídeo concreto) no detiene el resto.
        refusals = saved ? 0 : lastDownloadFailure?.status === 503 ? refusals + 1 : refusals;
        if (refusals >= AUTO_DOWNLOAD_REFUSALS) { blocked = true; break; }
      }
      if (blocked) {
        batch.activeId = '';
        batch.phase = 'failed';
        scheduleDownloadFeedback();
        if (!autoDownloadPausedNotice) {
          autoDownloadPausedNotice = true;
          showToast('Auto-descarga en pausa: el servidor no puede descargar desde YouTube ahora. Se reintentará en unos minutos.', { kind: 'error' });
        }
        clearTimeout(autoDownloadRetryTimer);
        autoDownloadRetryTimer = setTimeout(() => { autoDownloadPausedNotice = false; runAutoDownloads(); }, 10 * 60 * 1000);
        break;
      }
      batch.activeId = '';
      batch.phase = batch.done === batch.total ? 'complete' : 'failed';
      scheduleDownloadFeedback();
    }
  } finally {
    reconcilingDownloads=false;
    if (reconcileDownloadsAgain) {
      reconcileDownloadsAgain=false;
      await runAutoDownloads();
    }
  }
}
window.addEventListener('online',()=>{if(!verificationMode)runAutoDownloads();});
