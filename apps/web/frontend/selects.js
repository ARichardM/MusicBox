/*
 * Selectores desplegables con el mismo aspecto y comportamiento que los del escritorio (Combo.qml): campo redondeado con
 * flecha que gira, lista flotante con opciones de 38 px y la elegida en negrita. El <select> nativo se conserva oculto
 * (valor, eventos y accesibilidad) y el botón lo refleja.
 */
(function () {
  let openSelect = null;
  const reduced = () => matchMedia('(prefers-reduced-motion: reduce)').matches;
  const artistPhotoCache = new Map();
  const artistPhotoPending = new Map();
  const norm = (s) => String(s || '').normalize('NFD').replace(/[\u0300-\u036f]/g, '').toLowerCase();

  function fetchArtistPhoto(name) {
    if (!name || !navigator.onLine || typeof apiUrl !== 'function') return Promise.resolve('');
    const key = name.toLowerCase();
    if (artistPhotoCache.has(key)) return Promise.resolve(artistPhotoCache.get(key));
    if (artistPhotoPending.has(key)) return artistPhotoPending.get(key);
    const req = fetch(apiUrl(`api/search?q=${encodeURIComponent(name)}&type=artists`))
      .then((r) => (r.ok ? r.json() : []))
      .then((rows) => {
        const list = Array.isArray(rows) ? rows : rows?.artists || rows?.results || [];
        const exact = list.find((a) => norm(a.name || a.title) === norm(name)) || list[0];
        const url = exact?.thumbnail || exact?.photo || '';
        artistPhotoCache.set(key, url);
        return url;
      })
      .catch(() => '')
      .finally(() => artistPhotoPending.delete(key));
    artistPhotoPending.set(key, req);
    return req;
  }

  function buildAvatar(name, fallbackUrl, sizeClass = '') {
    const wrap = document.createElement('span');
    wrap.className = 'mb-artist-avatar' + (sizeClass ? ' ' + sizeClass : '');
    wrap.setAttribute('aria-hidden', 'true');
    const applyImg = (url) => {
      if (!url) return false;
      const img = document.createElement('img');
      img.referrerPolicy = 'no-referrer';
      img.alt = '';
      img.src = url;
      img.onerror = () => { img.remove(); };
      wrap.replaceChildren(img);
      return true;
    };
    if (!name) {
      wrap.classList.add('mb-artist-all');
      const icon = document.createElement('img');
      icon.src = 'icons/music.svg';
      icon.alt = '';
      wrap.append(icon);
      return wrap;
    }
    const letter = document.createElement('span');
    letter.className = 'mb-artist-initial';
    letter.textContent = name.trim().charAt(0).toUpperCase() || '?';
    wrap.append(letter);
    const cached = artistPhotoCache.get(name.toLowerCase());
    if (cached) applyImg(cached);
    else if (fallbackUrl) applyImg(fallbackUrl);
    if (cached === undefined) {
      fetchArtistPhoto(name).then((url) => { if (url && wrap.isConnected) applyImg(url); });
    }
    return wrap;
  }

  function close(restoreFocus = true) {
    if (!openSelect) return;
    const { button, popup, onOutside, onKey, onScroll } = openSelect;
    document.removeEventListener('pointerdown', onOutside, true);
    document.removeEventListener('keydown', onKey, true);
    window.removeEventListener('resize', onScroll);
    document.removeEventListener('scroll', onScroll, true);
    button.setAttribute('aria-expanded', 'false');
    button.parentElement.classList.remove('open');
    popup.classList.remove('shown');
    const gone = () => popup.remove();
    if (reduced()) gone(); else setTimeout(gone, 140);
    if (restoreFocus) button.focus({ preventScroll: true });
    openSelect = null;
  }

  function labelOf(select) {
    const option = select.selectedOptions[0];
    return option ? option.textContent : '';
  }

  function enhance(select) {
    if (select.dataset.mbSelect || select.multiple || select.closest('.mb-select')) return;
    select.dataset.mbSelect = '1';
    const searchable = select.dataset.searchable === '1';
    const isArtist = select.dataset.artistSelect === '1';
    const wrap = document.createElement('div');
    wrap.className = 'mb-select' + (select.className ? ' ' + select.className.split(/\s+/).map((c) => 'mb-' + c).join(' ') : '');
    if (/sort/.test(select.className + select.id)) wrap.classList.add('mb-sort');
    if (isArtist) wrap.classList.add('mb-artist-select');
    select.before(wrap);
    wrap.append(select);
    select.classList.add('mb-native');
    select.tabIndex = -1;
    select.setAttribute('aria-hidden', 'true');
    const button = document.createElement('button');
    button.type = 'button';
    button.className = 'mb-select-button';
    button.setAttribute('aria-haspopup', 'listbox');
    button.setAttribute('aria-expanded', 'false');
    const label = select.getAttribute('aria-label') || (select.id && document.querySelector(`label[for="${select.id}"]`)?.textContent) || '';
    if (label) button.setAttribute('aria-label', label);
    button.innerHTML = '<span class="mb-select-icon" aria-hidden="true"></span><span class="mb-select-text"></span><svg class="mb-select-chevron" viewBox="0 0 24 24" width="14" height="14" aria-hidden="true"><path d="M9 6l6 6-6 6" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round"/></svg>';
    wrap.append(button);
    const iconSlot = button.querySelector('.mb-select-icon');
    const text = button.querySelector('.mb-select-text');
    const refresh = () => {
      const opt = select.selectedOptions[0];
      text.textContent = labelOf(select);
      button.title = text.textContent;
      wrap.classList.toggle('mb-disabled', select.disabled);
      wrap.classList.toggle('mb-filtering', isArtist && !!select.value);
      button.disabled = select.disabled;
      if (isArtist) {
        iconSlot.replaceChildren(buildAvatar(select.value ? opt?.value : '', opt?.dataset?.photo || '', 'sm'));
      }
    };
    refresh();
    new MutationObserver(refresh).observe(select, { childList: true, subtree: true, attributes: true, attributeFilter: ['disabled'] });
    select.addEventListener('change', refresh);
    // El código de la aplicación asigna `select.value = …` sin disparar eventos: se refleja también.
    const proto = Object.getOwnPropertyDescriptor(HTMLSelectElement.prototype, 'value');
    Object.defineProperty(select, 'value', { get() { return proto.get.call(this); }, set(v) { proto.set.call(this, v); refresh(); } });

    const pick = (index) => {
      if (select.selectedIndex !== index) { select.selectedIndex = index; select.dispatchEvent(new Event('input', { bubbles: true })); select.dispatchEvent(new Event('change', { bubbles: true })); }
      refresh(); close();
    };

    const open = () => {
      if (select.disabled) return;
      if (openSelect) { const same = openSelect.button === button; close(false); if (same) return; }
      const popup = document.createElement(searchable ? 'div' : 'ul');
      popup.className = 'mb-select-popup' + (searchable ? ' mb-select-searchable' : '');
      const list = searchable ? document.createElement('ul') : popup;
      if (searchable) list.className = 'mb-select-list';
      list.setAttribute('role', 'listbox');
      let searchInput = null;
      if (searchable) {
        const searchBox = document.createElement('div');
        searchBox.className = 'mb-select-search';
        searchBox.innerHTML = '<img src="icons/search.svg" alt="" aria-hidden="true">';
        searchInput = document.createElement('input');
        searchInput.type = 'search';
        searchInput.placeholder = 'Buscar artistas';
        searchInput.setAttribute('aria-label', 'Buscar artistas');
        searchBox.append(searchInput);
        popup.append(searchBox, list);
      }
      const emptyState = document.createElement('li');
      emptyState.className = 'mb-select-empty';
      emptyState.textContent = 'No se encontraron artistas';
      emptyState.hidden = true;

      let active = select.selectedIndex;
      const optionItems = [];
      [...select.options].forEach((option, index) => {
        const item = document.createElement('li');
        item.setAttribute('role', 'option');
        item.dataset.index = String(index);
        item.className = 'mb-select-item' + (isArtist ? ' mb-artist-item' : '') + (index === select.selectedIndex ? ' current' : '');
        item.setAttribute('aria-selected', String(index === select.selectedIndex));
        if (isArtist) {
          item.append(buildAvatar(option.value, option.dataset.photo || ''));
          const labelSpan = document.createElement('span');
          labelSpan.className = 'mb-select-item-label';
          labelSpan.textContent = option.textContent;
          item.append(labelSpan);
          if (index === select.selectedIndex) {
            const check = document.createElement('img');
            check.src = 'icons/check.svg';
            check.alt = '';
            check.className = 'mb-select-check';
            item.append(check);
          }
        } else {
          item.textContent = option.textContent;
        }
        item.disabled = option.disabled;
        item.addEventListener('pointerenter', () => setActiveByOption(index));
        item.addEventListener('click', () => { if (!option.disabled) pick(index); });
        optionItems.push({ item, option, index });
        list.append(item);
      });
      if (searchable) list.append(emptyState);

      const visibleItems = () => optionItems.filter((entry) => !entry.item.hidden);
      const setActiveByOption = (optIndex) => {
        active = optIndex;
        optionItems.forEach((entry) => entry.item.classList.toggle('active', entry.index === active));
        const currentEntry = optionItems.find((entry) => entry.index === active && !entry.item.hidden);
        currentEntry?.item.scrollIntoView({ block: 'nearest' });
      };
      const moveActive = (delta) => {
        const vis = visibleItems();
        if (!vis.length) return;
        const pos = vis.findIndex((entry) => entry.index === active);
        const nextPos = pos < 0 ? 0 : Math.max(0, Math.min(vis.length - 1, pos + delta));
        setActiveByOption(vis[nextPos].index);
      };
      if (searchInput) {
        searchInput.addEventListener('input', () => {
          const q = norm(searchInput.value.trim());
          let shown = 0;
          optionItems.forEach(({ item, option, index }) => {
            const match = !q || (index > 0 && norm(option.textContent).includes(q));
            item.hidden = !match;
            if (match) shown++;
          });
          emptyState.hidden = shown > 0;
          const vis = visibleItems();
          if (vis.length && !vis.some((entry) => entry.index === active)) setActiveByOption(vis[0].index);
        });
      }

      document.body.append(popup);
      const place = () => {
        const rect = button.getBoundingClientRect();
        const targetWidth = searchable ? Math.min(320, innerWidth - 16) : Math.max(rect.width, 150);
        popup.style.minWidth = targetWidth + 'px';
        if (searchable) popup.style.width = targetWidth + 'px';
        const height = popup.offsetHeight, width = popup.offsetWidth;
        const below = innerHeight - rect.bottom - 12, above = rect.top - 12;
        const up = below < Math.min(height, 240) && above > below;
        popup.style.maxHeight = Math.max(140, Math.min(380, up ? above : below)) + 'px';
        popup.style.top = (up ? Math.max(8, rect.top - Math.min(height, above, 380) - 6) : rect.bottom + 6) + 'px';
        popup.style.left = Math.max(8, Math.min(innerWidth - width - 8, rect.right - width > 8 && /sort/.test(wrap.className) ? rect.right - width : rect.left)) + 'px';
        popup.classList.toggle('up', up);
      };
      place();
      requestAnimationFrame(() => {
        popup.classList.add('shown');
        if (searchInput) searchInput.focus({ preventScroll: true });
      });
      button.setAttribute('aria-expanded', 'true');
      wrap.classList.add('open');
      setActiveByOption(active);
      const onOutside = (event) => { if (!popup.contains(event.target) && !button.contains(event.target)) close(false); };
      const onKey = (event) => {
        const typing = searchInput && document.activeElement === searchInput;
        if (event.key === 'Escape') { event.preventDefault(); event.stopPropagation(); close(); }
        else if (event.key === 'ArrowDown') { event.preventDefault(); moveActive(1); }
        else if (event.key === 'ArrowUp') { event.preventDefault(); moveActive(-1); }
        else if (event.key === 'Home' && !typing) { event.preventDefault(); const vis = visibleItems(); if (vis.length) setActiveByOption(vis[0].index); }
        else if (event.key === 'End' && !typing) { event.preventDefault(); const vis = visibleItems(); if (vis.length) setActiveByOption(vis.at(-1).index); }
        else if (event.key === 'Enter' || (event.key === ' ' && !typing)) { event.preventDefault(); if (visibleItems().some((e) => e.index === active)) pick(active); }
        else if (event.key === 'Tab') close(false);
        else if (!typing && event.key.length === 1) { const i = [...select.options].findIndex((o, n) => n > active && o.textContent.toLowerCase().startsWith(event.key.toLowerCase())); if (i >= 0) setActiveByOption(i); }
      };
      const onScroll = (event) => { if (event?.target && popup.contains(event.target)) return; place(); };
      document.addEventListener('pointerdown', onOutside, true);
      document.addEventListener('keydown', onKey, true);
      window.addEventListener('resize', onScroll);
      document.addEventListener('scroll', onScroll, true);
      openSelect = { button, popup, onOutside, onKey, onScroll };
    };
    button.addEventListener('click', open);
    button.addEventListener('keydown', (event) => {
      if (openSelect && openSelect.button === button) return; // con la lista abierta, las flechas mueven la selección
      if (['ArrowDown', 'ArrowUp'].includes(event.key)) { event.preventDefault(); open(); }
    });
  }

  function scan(root) {
    if (root.nodeType !== 1 && root.nodeType !== 9) return;
    (root.matches?.('select') ? [root] : []).concat([...root.querySelectorAll?.('select') || []]).forEach(enhance);
  }
  document.addEventListener('DOMContentLoaded', () => {
    scan(document);
    new MutationObserver((records) => { for (const record of records) record.addedNodes.forEach((node) => { if (node.nodeType === 1) scan(node); }); })
      .observe(document.body, { childList: true, subtree: true });
  });
})();
