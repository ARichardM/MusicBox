/* Pruebas de inicio sin parpadeo de login, caché de Inicio entre pestañas, página propia de Mixes y precalentamiento de audio. */
const assert = require('node:assert/strict');
const http = require('node:http');
const fs = require('node:fs/promises');
const path = require('node:path');
const { chromium } = require(process.env.MUSICBOX_PLAYWRIGHT_MODULE || 'playwright');

const frontend = path.resolve('apps/web/frontend');
const wave = Buffer.alloc(44 + 8000 * 2 * 10);
wave.write('RIFF'); wave.writeUInt32LE(wave.length - 8, 4); wave.write('WAVEfmt ', 8);
wave.writeUInt32LE(16, 16); wave.writeUInt16LE(1, 20); wave.writeUInt16LE(1, 22);
wave.writeUInt32LE(8000, 24); wave.writeUInt32LE(16000, 28); wave.writeUInt16LE(2, 32);
wave.writeUInt16LE(16, 34); wave.write('data', 36); wave.writeUInt32LE(wave.length - 44, 40);

const makeTrack = (i, prefix = 'mixTrk') => ({
  id: `${prefix}${String(i).padStart(5, '0')}`.slice(0, 11),
  title: `Canción Mix ${i}`,
  artist: i % 2 === 0 ? 'RADWIMPS' : 'Aimer',
  duration: 185 + i * 5,
  thumbnail: 'logo_complete.png',
  kind: 'song',
  url: `https://www.youtube.com/watch?v=${`${prefix}${String(i).padStart(5, '0')}`.slice(0, 11)}`
});

const recSongs = [1, 2, 3, 4, 5, 6].map(i => makeTrack(i, 'recTrk'));
const relatedSongs = [1, 2, 3, 4, 5, 6].map(i => makeTrack(i, 'relTrk'));
const artists = [{ name: 'RADWIMPS', browse_id: 'UCradwimps01', photo: 'logo_cube.png' }];

const server = http.createServer(async (req, res) => {
  try {
    let pathname = new URL(req.url, 'http://localhost').pathname;
    if (pathname === '/runtime-config.js') {
      res.setHeader('Content-Type', 'text/javascript');
      return res.end('window.MUSICBOX_CONFIG={}');
    }
    if (pathname === '/') pathname = '/index.html';
    const file = path.resolve(frontend, '.' + decodeURIComponent(pathname));
    if (!file.startsWith(frontend + path.sep)) { res.writeHead(403); return res.end(); }
    const mime = { '.html': 'text/html', '.js': 'text/javascript', '.css': 'text/css', '.svg': 'image/svg+xml', '.png': 'image/png', '.ico': 'image/x-icon' };
    res.setHeader('Content-Type', mime[path.extname(file)] || 'application/octet-stream');
    res.end(await fs.readFile(file));
  } catch {
    res.writeHead(404); res.end();
  }
});

(async () => {
  await new Promise(resolve => server.listen(0, '127.0.0.1', resolve));
  const baseUrl = `http://127.0.0.1:${server.address().port}`;
  const browser = await chromium.launch({ headless: true });
  try {
    // 1. Primera visita sin sesión: jamás muestra el Inicio antes del Login (cero parpadeo).
    {
      const ctx = await browser.newContext({ viewport: { width: 1280, height: 800 }, locale: 'es-CL', serviceWorkers: 'block' });
      const page = await ctx.newPage();
      await page.route('**/www.gstatic.com/**', route => route.abort());
      await page.route('**/www.youtube.com/**', route => route.abort());
      await page.route('**/api/**', route => route.fulfill({ json: { status: 'ok', stream_blocked: false, downloads_enabled: false } }));
      await page.addInitScript(() => {
        window.__sawHomeBeforeLogin = false;
        const check = () => {
          const login = document.getElementById('login-overlay');
          const layout = document.getElementById('app-layout');
          if (!login || !layout) return;
          const loginVisible = getComputedStyle(login).display !== 'none';
          const layoutVisible = getComputedStyle(layout).visibility !== 'hidden' && getComputedStyle(layout).display !== 'none';
          if (layoutVisible && !loginVisible) window.__sawHomeBeforeLogin = true;
        };
        document.addEventListener('readystatechange', check);
        window.addEventListener('DOMContentLoaded', check);
      });
      await page.goto(baseUrl + '/', { waitUntil: 'load' });
      await page.waitForSelector('#login-overlay', { state: 'visible', timeout: 5000 });
      const flashed = await page.evaluate(() => window.__sawHomeBeforeLogin);
      assert.equal(flashed, false, 'Primera visita nunca debe parpadear el Inicio antes del Login');
      await ctx.close();
      console.log('OK: primera visita sin sesión muestra Login sin parpadeo del Inicio');
    }

    // 2. Caché de Inicio entre pestañas, página propia de Mixes y precalentamiento de audio.
    {
      const ctx = await browser.newContext({ viewport: { width: 1280, height: 800 }, locale: 'es-CL', serviceWorkers: 'block' });
      const page = await ctx.newPage();
      const errors = [];
      page.on('pageerror', err => errors.push(err.message));

      let recHits = 0;
      let relatedHits = 0;
      const headStreamHits = [];
      await page.route('**/www.gstatic.com/**', route => route.abort());
      await page.route('**/www.youtube.com/**', route => route.abort());
      await page.route('**/api/**', async route => {
        const req = route.request();
        const url = new URL(req.url());
        if (url.pathname === '/api/health') return route.fulfill({ json: { status: 'ok', stream_blocked: false, downloads_enabled: false } });
        if (url.pathname === '/api/recommendations') { recHits++; return route.fulfill({ json: { artists, songs: recSongs } }); }
        if (url.pathname.startsWith('/api/related/')) { relatedHits++; return route.fulfill({ json: relatedSongs }); }
        if (url.pathname.startsWith('/api/stream/')) {
          if (req.method() === 'HEAD') {
            headStreamHits.push(url.pathname);
            return route.fulfill({ status: 206, headers: { 'Content-Type': 'audio/wav', 'Content-Range': 'bytes 0-1/100' }, body: '' });
          }
          return route.fulfill({ status: 200, contentType: 'audio/wav', body: wave });
        }
        if (url.pathname.startsWith('/api/lyrics/')) return route.fulfill({ json: { lines: [] } });
        return route.fulfill({ json: [] });
      });

      await page.goto(baseUrl + '/?verification=1');
      await page.waitForFunction(() => typeof storage !== 'undefined' && storage.db && typeof loadMixView === 'function');

      // Sembramos historial + favoritos para generar las 3 filas: Hecho para ti, Mixes rápidos, Vuelve a escuchar y Escuchadas recientemente.
      const recentSeeds = [
        { ...makeTrack(9, 'seedTr'), title: 'シンデレラ - Cinderella', artist: 'Cidergirl' },
        { ...makeTrack(10, 'seedTr'), title: '狂乱 Hey Kids!! - Kyouran Hey Kids!!', artist: 'THE ORAL CIGARETTES' },
        { ...makeTrack(11, 'seedTr'), title: 'センチメートル - Centimeter', artist: 'the peggies' },
        { ...makeTrack(12, 'seedTr'), title: 'NIGHT DANCER', artist: 'imase' },
        { ...makeTrack(13, 'seedTr'), title: '少女A', artist: 'siinamota' },
        { ...makeTrack(14, 'seedTr'), title: 'Dream lantern (Full Movie Version)', artist: 'RADWIMPS' }
      ];
      await page.evaluate(async (seeds) => {
        state.isMuted = true;
        state.autoplayEnabled = false;
        await storage.addFavorite(seeds[0]);
        for (const seed of seeds) await storage.recordHistory(seed);
        recordWebStats(seeds[0], 35000, true);
        invalidateHomeCache();
        await loadHomeData({ force: true });
      }, recentSeeds);

      await page.waitForSelector('.home-mix-card', { timeout: 8000 });
      await page.waitForSelector('#recent-row .recent-card', { timeout: 8000 });
      const mixCount = await page.locator('.home-mix-card').count();
      assert(mixCount >= 3, `Se esperaban al menos 3 tarjetas de mixes/listas, hubo ${mixCount}`);
      assert.equal(await page.evaluate(() => audio.preload), 'auto', 'audio.preload debe ser auto para arrancar rápido');

      // Verificar rediseño de Escuchadas recientemente: grilla sin scroll propio, carátulas cuadradas y textos sin recortes.
      const checkRecentGrid = async (label) => {
        const metrics = await page.evaluate(() => {
          const row = document.getElementById('recent-row');
          const style = getComputedStyle(row);
          const cards = [...row.querySelectorAll('.recent-card')];
          const rowRect = row.getBoundingClientRect();
          return {
            hasRecentGrid: row.classList.contains('recent-grid'),
            overflowX: style.overflowX,
            overflowY: style.overflowY,
            scrollWidth: row.scrollWidth,
            clientWidth: row.clientWidth,
            count: cards.length,
            cards: cards.map(card => {
              const c = card.getBoundingClientRect();
              const cover = card.querySelector('.recent-cover-wrap')?.getBoundingClientRect();
              const title = card.querySelector('.for-you-title')?.getBoundingClientRect();
              const artist = card.querySelector('.for-you-artist')?.getBoundingClientRect();
              return {
                insideRow: c.left >= rowRect.left - 1 && c.right <= rowRect.right + 1,
                coverSquare: cover ? Math.abs(cover.width - cover.height) <= 2 : false,
                coverInsideCard: cover ? cover.top >= c.top && cover.bottom <= c.bottom : false,
                noOverlap: title && artist ? title.bottom <= artist.top + 1 : false,
                singleLineTitle: title ? title.height <= 24 : false,
              };
            })
          };
        });
        assert.equal(metrics.hasRecentGrid, true, `${label}: #recent-row debe usar .recent-grid`);
        assert.equal(metrics.overflowX, 'visible', `${label}: #recent-row no debe tener scroll horizontal propio`);
        assert.equal(metrics.overflowY, 'visible', `${label}: #recent-row no debe tener scroll vertical propio`);
        assert(metrics.scrollWidth <= metrics.clientWidth + 1, `${label}: #recent-row no debe desbordar horizontalmente (${metrics.scrollWidth} vs ${metrics.clientWidth})`);
        assert.equal(metrics.count, recentSeeds.length, `${label}: debe mostrar las ${recentSeeds.length} canciones recientes`);
        for (const [idx, card] of metrics.cards.entries()) {
          assert.equal(card.insideRow, true, `${label}: tarjeta ${idx} dentro de la grilla`);
          assert.equal(card.coverSquare, true, `${label}: portada ${idx} cuadrada 1:1`);
          assert.equal(card.coverInsideCard, true, `${label}: portada ${idx} sin recortar dentro de la tarjeta`);
          assert.equal(card.noOverlap, true, `${label}: título y artista ${idx} sin solaparse`);
          assert.equal(card.singleLineTitle, true, `${label}: título ${idx} en 1 línea limpia`);
        }
      };

      await checkRecentGrid('desktop-1280');
      if (process.env.MUSICBOX_SCREENSHOT_DIR) {
        await fs.mkdir(process.env.MUSICBOX_SCREENSHOT_DIR, { recursive: true });
        await page.locator('#section-recent').scrollIntoViewIfNeeded();
        await page.locator('#section-recent').screenshot({ path: path.join(process.env.MUSICBOX_SCREENSHOT_DIR, 'web-recent-desktop.png') });
        await page.setViewportSize({ width: 390, height: 844 });
        await page.waitForTimeout(200);
        await checkRecentGrid('mobile-390');
        await page.locator('#section-recent').scrollIntoViewIfNeeded();
        await page.locator('#section-recent').screenshot({ path: path.join(process.env.MUSICBOX_SCREENSHOT_DIR, 'web-recent-mobile.png') });
        await page.setViewportSize({ width: 1280, height: 800 });
        await page.waitForTimeout(200);
      } else {
        await page.setViewportSize({ width: 390, height: 844 });
        await page.waitForTimeout(150);
        await checkRecentGrid('mobile-390');
        await page.setViewportSize({ width: 1280, height: 800 });
        await page.waitForTimeout(150);
      }

      // Acciones de tarjeta reciente: favorito funciona sin iniciar reproducción.
      await page.locator('#recent-row .recent-card .fav-btn').nth(1).click();
      await page.waitForTimeout(100);
      assert.equal(await page.evaluate(() => state.isPlaying), false, 'Marcar favorito en tarjeta reciente no reproduce la pista');
      console.log('OK: Escuchadas recientemente en grilla moderna sin scroll propio (desktop + móvil)');

      // Cambio de pestaña: Inicio -> Mi música -> Historial -> Inicio => 0 esqueletos y 0 recargas de red.
      const recBeforeTab = recHits;
      const relBeforeTab = relatedHits;
      await page.click('#nav-library');
      await page.waitForTimeout(150);
      await page.click('#nav-history');
      await page.waitForTimeout(150);
      await page.click('#nav-home');
      const skeletonsOnTabReturn = await page.evaluate(() => document.querySelectorAll('#main-content .skeleton').length);
      assert.equal(skeletonsOnTabReturn, 0, 'Volver a Inicio desde otra pestaña no debe mostrar esqueletos');
      assert.equal(recHits, recBeforeTab, 'Volver a Inicio no debe pedir /api/recommendations otra vez');
      assert.equal(relatedHits, relBeforeTab, 'Volver a Inicio no debe pedir /api/related otra vez');
      console.log('OK: cambiar de pestaña y volver a Inicio es instantáneo (0 esqueletos, 0 peticiones)');

      // Clic en la tarjeta del Mix abre su página dedicada (sin arrancar reproducción de fondo).
      const firstMixTitle = await page.locator('.home-mix-card strong').first().textContent();
      await page.locator('.home-mix-card').first().click();
      await page.waitForSelector('#mix-detail-page', { timeout: 5000 });
      assert.equal(await page.locator('#mix-page-title').textContent(), firstMixTitle, 'La página propia muestra el título del mix');
      const mixRowCount = await page.locator('#mix-tracks-list .row-item').count();
      assert(mixRowCount >= 3, `La página del mix debe listar sus canciones (${mixRowCount})`);
      assert.equal(await page.evaluate(() => state.isPlaying), false, 'Abrir la página del mix no debe reproducir automáticamente de fondo');

      // Reproducir desde una fila específica de la página del mix + verificar precalentamiento HEAD de la siguiente canción.
      await page.locator('#mix-tracks-list .row-item').nth(1).click();
      await page.waitForFunction(() => state.isPlaying && state.queue.length >= 3);
      assert.equal(await page.evaluate(() => playbackSource?.kind), 'mix', 'playbackSource debe registrar kind=mix');
      await page.waitForFunction(() => true);
      await page.waitForTimeout(200);
      assert(headStreamHits.length >= 1, 'Al reproducir una pista de cola se precalienta la siguiente con HEAD');

      // Guardar el mix como playlist en la biblioteca.
      await page.click('#mix-save-btn');
      await page.waitForFunction(() => document.getElementById('mix-save-btn')?.disabled === true);
      const savedPlaylists = await page.evaluate(() => storage.getAllPlaylists());
      assert(savedPlaylists.some(p => p.name.includes(firstMixTitle)), 'El mix debe guardarse como playlist real');

      // Botón Volver regresa a Inicio al instante (sin esqueletos ni red).
      await page.click('#mix-back-btn');
      await page.waitForSelector('.home-mix-card', { timeout: 5000 });
      assert.equal(recHits, recBeforeTab, 'Volver desde Mix a Inicio no recarga recomendaciones');

      // Botón circular de play en la tarjeta reproduce directamente sin abrir la página.
      await page.evaluate(() => { audio.pause(); state.isPlaying = false; });
      await page.locator('.home-mix-card .home-mix-play').first().click({ force: true });
      await page.waitForFunction(() => state.isPlaying);
      assert.equal(await page.locator('#mix-detail-page').count(), 0, 'El botón circular reproduce directo sin cambiar de vista');

      assert.deepEqual(errors, [], 'Sin errores de página');
      await ctx.close();
      console.log('OK: página propia de Mixes (ver, reproducir pista, guardar playlist, volver, play rápido) y precalentamiento');
    }
  } finally {
    await browser.close();
    server.close();
  }
})().catch(err => { console.error(err); process.exit(1); });
