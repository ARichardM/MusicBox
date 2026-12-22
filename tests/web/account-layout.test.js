/* Real browser and media, with an in-memory account. Never connects to Firebase. */
const assert=require('node:assert/strict');
const http=require('node:http');
const fs=require('node:fs/promises');
const path=require('node:path');
const {chromium}=require(process.env.MUSICBOX_PLAYWRIGHT_MODULE||'playwright');
const frontend=path.resolve('apps/web/frontend');
const artifacts=path.resolve(process.env.MUSICBOX_TEST_ARTIFACTS||'apps/web/.test-artifacts');
const videoFile=process.env.MUSICBOX_VIDEO_FIXTURE||path.join(artifacts,'verification-video.mp4');
const tracks=Array.from({length:70},(_,i)=>({id:'verify'+String(i).padStart(5,'0'),title:'Canción '+(i+1),artist:'Artista de prueba',duration:12,thumbnail:'logo_complete.png'}));
let cloud={playlists:{playlists:{Favoritos:[],Mix:tracks.slice(0,2).map(row=>'youtube:'+row.id)},
  onlineTracks:Object.fromEntries(tracks.map(row=>[row.id,row])),entryAddedAt:{Mix:{'youtube:verify00000':100,'youtube:verify00001':200}}},preferences:{crossfadeSeconds:4,autoplay:false,librarySort:'recent:1'}};
let releaseLock=null,lock=Promise.resolve();
const pages=[];
async function waitForControls(page, hidden) {
  await page.waitForFunction(expected => {
    const controls = document.querySelector('.collection-controls');
    return controls && controls.classList.contains('controls-hidden') === expected
      && Number(getComputedStyle(controls.firstElementChild).opacity) === (expected ? 0 : 1);
  }, hidden);
}

function collectionGeometry() {
  const main = document.getElementById('main-content');
  const controls = main.querySelector('.collection-controls');
  const list = main.querySelector('#library-content-list');
  const viewport = main.getBoundingClientRect();
  return {
    scroll: main.scrollTop,
    controlsTop: controls.getBoundingClientRect().top - viewport.top,
    height: controls.offsetHeight,
    listOffset: list.getBoundingClientRect().top - viewport.top + main.scrollTop
  };
}

async function verifyQrRecovery(browser, url) {
  const context = await browser.newContext({ viewport: { width: 1180, height: 760 },
    locale: 'es-CL', serviceWorkers: 'block' });
  try {
    const page = await context.newPage();
    const cancelled = [];
    let starts = 0;
    const qrSvg = '<svg xmlns="http://www.w3.org/2000/svg" width="36" height="36"><rect width="36" height="36" fill="white"/><path d="M2 2h12v12H2zM22 2h12v12H22zM2 22h12v12H2zM22 22h5v5h-5z"/></svg>';
    await page.route('https://**/*', route => route.abort());
    await page.route('**/api/auth/link/**', async route => {
      const action = new URL(route.request().url()).pathname.split('/').pop();
      if (action === 'start') {
        starts++;
        const ticket = { code: 'QRTEST' + starts, poll_token: 'isolated-test-token',
          expires_in: starts === 2 ? 2 : 90 };
        if (starts > 1) ticket.qr_svg = qrSvg;
        return route.fulfill({ json: ticket });
      }
      if (action === 'QRTEST1.svg') return; // Simula una imagen cuya respuesta queda pendiente.
      if (action === 'cancel') cancelled.push(route.request().postDataJSON().code);
      return route.fulfill({ json: { state: 'pending' } });
    });
    await page.goto(url);
    await page.waitForFunction(() => storage.db && loginControlsReady);
    await page.evaluate(() => {
      fbAuth = {};
      state.user = null;
      checkAuthSession();
    });
    await page.waitForFunction(() => {
      const frame = document.querySelector('#qr-login-frame');
      return frame.classList.contains('ready') &&
        document.querySelector('#qr-login-code').textContent === 'QRTEST3' &&
        document.querySelector('#qr-login-image').naturalWidth > 0;
    }, null, { timeout: 20000 });
    assert.deepEqual(cancelled, ['QRTEST1'], 'The stalled image is cancelled and a valid QR renews on expiry');
    await page.screenshot({ path: path.join(artifacts, 'login-qr-recovered-1180.png') });

    const popupAttempts = await page.evaluate(async () => {
      window.firebase = { auth: { GoogleAuthProvider: class { addScope() {} } } };
      let attempts = 0;
      fbAuth.signInWithPopup = async () => {
        attempts++;
        throw Object.assign(new Error('Popup cancelled by the test'), { code: 'auth/popup-closed-by-user' });
      };
      const google = document.querySelector('#google-login-btn');
      await Promise.all([google.onclick(), google.onclick()]);
      return attempts;
    });
    assert.equal(popupAttempts, 1, 'Concurrent clicks share a single attempt to open Google');
    assert(await page.locator('#google-login-btn').isEnabled());
    assert(await page.locator('#qr-login-frame.ready').isVisible());
  } finally {
    await context.close();
  }
}

async function swipe(client, x, from, to) {
  await client.send('Input.dispatchTouchEvent', {type:'touchStart', touchPoints:[{x,y:from}]});
  for (let step = 1; step <= 10; step++) {
    const y = Math.round(from + (to - from) * step / 10);
    await client.send('Input.dispatchTouchEvent', {type:'touchMove', touchPoints:[{x,y}]});
  }
  // El dedo se detiene antes de soltar: sin velocidad final no queda una inercia que convierta el siguiente toque en «frenar».
  for (let hold = 0; hold < 6; hold++) {
    await new Promise(resolve => setTimeout(resolve, 50));
    await client.send('Input.dispatchTouchEvent', {type:'touchMove', touchPoints:[{x,y:to}]});
  }
  await client.send('Input.dispatchTouchEvent', {type:'touchEnd', touchPoints:[]});
}

const server=http.createServer(async(req,res)=>{
  try{
    const url=new URL(req.url,'http://localhost');
    if(url.pathname==='/runtime-config.js'){res.setHeader('Content-Type','text/javascript');return res.end('window.MUSICBOX_CONFIG={}');}
    if(url.pathname.startsWith('/api/stream/')){res.setHeader('Content-Type','video/mp4');return res.end(await fs.readFile(videoFile));}
    if(url.pathname.startsWith('/api/')){res.setHeader('Content-Type','application/json');return res.end(JSON.stringify(url.pathname.includes('/lyrics/')?{lines:[{text:'Letra de prueba',timeMs:0}],synced:true}:url.pathname.includes('/recommendations')?{songs:[],artists:[]}:{}));}
    const file=path.resolve(frontend,'.'+(url.pathname==='/'?'/index.html':decodeURIComponent(url.pathname)));
    if(!file.startsWith(frontend+path.sep)){res.writeHead(403);return res.end();}
    res.setHeader('Content-Type',({'.html':'text/html','.js':'text/javascript','.css':'text/css','.png':'image/png','.svg':'image/svg+xml'})[path.extname(file)]||'application/octet-stream');
    res.end(await fs.readFile(file));
  }catch{res.writeHead(404);res.end();}
});
(async()=>{
  await fs.mkdir(artifacts,{recursive:true});await fs.access(videoFile);
  await new Promise(resolve=>server.listen(0,'127.0.0.1',resolve));
  const browser=await chromium.launch({headless:process.env.MUSICBOX_VISIBLE!=='1'});
  const errors=[];
  try{
    await verifyQrRecovery(browser, `http://127.0.0.1:${server.address().port}/?verification=1`);
    for(let i=0;i<2;i++){
      const context=await browser.newContext({viewport:{width:1180,height:760},locale:'es-CL',serviceWorkers:'block'}),page=await context.newPage();pages.push(page);
      page.on('pageerror',error=>errors.push(error.message));
      await page.route('https://**/*',route=>route.abort());
      await page.exposeFunction('fakeRead',()=>JSON.stringify(cloud));
      await page.exposeFunction('fakeWrite',payload=>{cloud=JSON.parse(payload);for(const target of pages)setTimeout(()=>target.evaluate(payload=>window.accountSnapshot?.(payload),payload).catch(()=>{}),0);});
      await page.exposeFunction('fakeBegin',async()=>{const before=lock;lock=new Promise(resolve=>releaseLock=resolve);await before;});
      await page.exposeFunction('fakeEnd',()=>releaseLock?.());
      await page.goto(`http://127.0.0.1:${server.address().port}/?verification=1`);
      await page.waitForFunction(()=>storage.db&&typeof watchCloudAccount==='function');
      await page.evaluate(async()=>{
        state.user={uid:'isolated-account',authenticated:true,name:'Verificación'};state.isMuted=true;
        const snapshot=payload=>({exists:true,metadata:{hasPendingWrites:false},data:()=>({payload})});
        const ref={collection(){return this;},doc(){return this;},get:async()=>snapshot(await fakeRead()),
          set:async()=>{},onSnapshot(callback){window.accountSnapshot=payload=>callback(snapshot(payload));return ()=>{window.accountSnapshot=null;};}};
        fbDb={collection:()=>ref,runTransaction:async fn=>{await fakeBegin();try{return await fn({get:ref.get,set:(_ref,value)=>{window.transactionPayload=value.payload;}}).then(async result=>{if(window.transactionPayload){await fakeWrite(window.transactionPayload);window.transactionPayload=null;}return result;});}finally{await fakeEnd();}}};
        await syncWithFirestore('isolated-account',true);clearTimeout(cloudSaveTimer);
      });
    }
    const [first,second]=pages;
    await first.evaluate(() => {
      state.user.photo = '/logo_complete.png';
      checkAuthSession();
    });
    await first.waitForFunction(() => ['sidebar-account-avatar', 'modal-user-avatar'].every(id => {
      const image = document.getElementById(id).querySelector('img');
      return image?.naturalWidth > 0 && !image.hidden;
    }));
    assert.deepEqual(await first.evaluate(() => ['sidebar-account-avatar', 'modal-user-avatar'].map(id => {
      const style = getComputedStyle(document.getElementById(id));
      return [style.width, style.borderRadius, style.overflow];
    })), [['32px','50%','hidden'], ['60px','50%','hidden']]);
    await first.evaluate(() => {
      state.user.photo = '/missing-account-photo.png';
      checkAuthSession();
    });
    await first.waitForFunction(() => ['sidebar-account-avatar', 'modal-user-avatar'].every(id => {
      const avatar = document.getElementById(id);
      return !avatar.querySelector('img') && !avatar.querySelector('span').hidden;
    }));
    await first.evaluate(async track=>{const playlist=(await storage.getAllPlaylists()).find(row=>row.name==='Mix');playlist.tracks.push(track);await storage.savePlaylist(playlist);accountPreference('crossfadeSeconds',7);recordAccountQuery('Banda de prueba');recordAccountPlay(track);clearTimeout(cloudSaveTimer);await pushStateToFirestore();},tracks[2]);
    await second.waitForFunction(async()=>{const playlist=(await storage.getAllPlaylists()).find(row=>row.name==='Mix');return playlist?.tracks.some(row=>row.id==='verify00002')&&state.crossfadeSeconds===7&&accountActivity().queries?.['Banda de prueba'];});
    assert(cloud.playlists.entryAddedAt.Mix['youtube:verify00002']>=200,'New memberships have a shared date');
    assert(cloud.activity.played.verify00002,'Played history belongs to the account');
    for (const page of pages) {
      // Se inicia en la página y se lee con consultas cortas: las instantáneas simuladas de la nube evalúan en paralelo
      // y una evaluación larga podía perder su promesa aunque la vista terminara bien.
      await page.evaluate(() => {
        window.testOrder = null;
        libraryData().then(data => loadPlaylistView(data.playlists.find(row=>row.name==='Mix')))
          .then(() => { window.testOrder = currentLibraryTracks.map(row=>row.id); },
            error => { window.testOrder = {error: String(error)}; });
      });
      let order = null;
      for (const deadline = Date.now() + 10000; !order && Date.now() < deadline;) {
        order = await page.evaluate(() => window.testOrder);
        if (!order) await new Promise(resolve => setTimeout(resolve, 50));
      }
      assert.deepEqual(order, ['verify00002','verify00001','verify00000']);
    }
    await first.evaluate(() => {
      accountPreference('librarySort','recent:0');
      clearTimeout(cloudSaveTimer);
      return pushStateToFirestore();
    });
    await second.waitForFunction(() => currentLibraryTracks[0]?.id === 'verify00000');
    await first.evaluate(() => {
      accountPreference('librarySort','recent:1');
      clearTimeout(cloudSaveTimer);
      return pushStateToFirestore();
    });
    await second.waitForFunction(() => currentLibraryTracks[0]?.id === 'verify00002');
    // An open collection and active sort survive a metadata-only account update.
    await first.evaluate(async tracks=>{await storage.savePlaylist({id:'long',name:'Larga',tracks});await loadPlaylistView((await storage.getAllPlaylists()).find(row=>row.id==='long'));clearTimeout(cloudSaveTimer);},tracks);
    const original = await first.evaluate(collectionGeometry);
    await first.locator('#main-content').hover();
    await first.mouse.wheel(0,650);
    await waitForControls(first, true);
    const collapsed = await first.evaluate(collectionGeometry);
    assert.deepEqual([collapsed.height, collapsed.listOffset], [original.height, original.listOffset], 'Hiding controls leaves the list in place');
    await first.screenshot({path:path.join(artifacts,'collection-collapsed-1180.png')});
    const hiddenDuringReversals = await first.evaluate(async () => {
      const main = document.getElementById('main-content');
      const start = main.scrollTop;
      const controls = main.querySelector('.collection-controls');
      let hidden = true;
      for (let step = 0; step < 12; step++) {
        main.scrollTop = start - (step % 2 === 0 ? 56 : 0);
        await new Promise(requestAnimationFrame);
        hidden &&= controls.classList.contains('controls-hidden');
      }
      return hidden;
    });
    assert(hiddenDuringReversals,'Rapid reversals do not repeatedly reveal the controls');
    await first.mouse.wheel(0,-160);
    await waitForControls(first, false);
    const restored = await first.evaluate(collectionGeometry);
    assert(restored.scroll > 200 && Math.abs(restored.controlsTop) < 2,`Scrolling back reveals controls at the viewport edge (${JSON.stringify(restored)})`);
    assert.equal(restored.listOffset, original.listOffset,'Revealing controls preserves the list offset');
    await first.screenshot({path:path.join(artifacts,'collection-revealed-1180.png')});

    await first.mouse.wheel(0,260);
    await waitForControls(first, true);
    await first.evaluate(() => document.querySelector('.library-actions > button:last-child').focus({preventScroll:true}));
    await first.keyboard.press('Tab');
    const search = first.getByRole('textbox', {name:'Buscar en tu música'});
    assert(await search.evaluate(node => node === document.activeElement),'Tab reaches search while the controls are hidden');
    await search.fill('Canción');
    await first.mouse.wheel(0,260);
    await waitForControls(first, false);
    assert(await search.evaluate(node => node === document.activeElement),'Scrolling keeps an active search visible and focused');
    await search.fill('');
    const artist = first.getByRole('button',{name:'Filtrar por artista'});
    await artist.click();
    await first.getByRole('searchbox',{name:'Buscar artistas'}).fill('de prueba');
    await first.mouse.wheel(0,260);
    await waitForControls(first, false);
    await first.keyboard.press('Escape');
    assert(await artist.evaluate(node => node === document.activeElement),'Escape returns focus to the filter');

    const sidebarToggle = first.locator('#sidebar-toggle-btn');
    for (const collapsed of [true,false]) {
      await sidebarToggle.click();
      assert.equal(await first.locator('#app-sidebar').evaluate(node => node.classList.contains('collapsed')), collapsed);
      const center = await sidebarToggle.evaluate(button => {
        const rect=button.getBoundingClientRect(),icon=button.firstElementChild.getBoundingClientRect();
        return [Math.abs(rect.x+rect.width/2-icon.x-icon.width/2),Math.abs(rect.y+rect.height/2-icon.y-icon.height/2)];
      });
      assert(center.every(delta => delta < 2),'The sidebar toggle icon is centered in both states');
      await first.waitForFunction(isCollapsed => {
        const button = document.querySelector('#sidebar-new-playlist-btn').getBoundingClientRect();
        const icon = document.querySelector('#sidebar-new-playlist-btn img').getBoundingClientRect();
        const verticallyCentered = Math.abs(button.y + button.height / 2 - icon.y - icon.height / 2) < 1;
        if (!isCollapsed) return verticallyCentered && button.width > 44;
        return verticallyCentered && Math.abs(button.width - 44) < 1 &&
          Math.abs(button.x + button.width / 2 - icon.x - icon.width / 2) < 1;
      }, collapsed);
      if (collapsed) await first.screenshot({ path: path.join(artifacts, 'sidebar-plus-collapsed-1180.png') });
    }
    await first.setViewportSize({width:390,height:844});
    await first.getByRole('button',{name:'Ordenar',exact:true}).click();
    await first.getByRole('option',{name:'Título A–Z'}).waitFor({state:'visible'});
    await first.keyboard.press('Escape');
    assert(await sidebarToggle.isHidden(),'Narrow Web uses bottom navigation');
    await first.screenshot({path:path.join(artifacts,'collection-narrow-390.png')});
    await first.setViewportSize({width:1180,height:760});

    const touchContext = await browser.newContext({viewport:{width:390,height:844},locale:'es-CL',hasTouch:true,isMobile:true,reducedMotion:'reduce',serviceWorkers:'block'});
    const mobile = await touchContext.newPage();
    mobile.setDefaultTimeout(8000);
    mobile.on('pageerror',error=>errors.push(error.message));
    await mobile.route('https://**/*',route=>route.abort());
    await mobile.goto(`http://127.0.0.1:${server.address().port}/?verification=1`);
    await mobile.waitForFunction(() => storage.db && typeof installCollectionControls === 'function');
    await mobile.evaluate(async tracks => {
      await Promise.all(tracks.map(track => storage.saveOfflineTrack({...track,folder:'Carpeta de prueba'},null,null)));
      await loadLibraryView('songs');
    }, tracks);
    const client = await touchContext.newCDPSession(mobile);
    await swipe(client,220,650,220);
    await waitForControls(mobile, true);
    assert.equal(await mobile.locator('.collection-controls-inner').evaluate(node=>getComputedStyle(node).transitionProperty),'none');
    await swipe(client,220,260,520);
    await waitForControls(mobile, false);
    await mobile.waitForFunction(() => {
      const position = document.getElementById('main-content').scrollTop;
      const previous = window.testTouchScroll;
      window.testTouchScroll = {position,frames:previous?.position === position ? previous.frames+1 : 0};
      return window.testTouchScroll.frames >= 6;
    });
    await mobile.getByRole('button',{name:'Carpetas',exact:true}).tap();
    await mobile.getByText('Carpeta de prueba',{exact:true}).tap();
    await mobile.getByRole('heading',{name:'Carpeta de prueba'}).waitFor();
    await swipe(client,220,650,220);
    await waitForControls(mobile, true);
    await swipe(client,220,260,520);
    await waitForControls(mobile, false);
    await mobile.screenshot({path:path.join(artifacts,'collection-folder-touch-390.png')});
    await touchContext.close();

    await first.evaluate(()=>showToast('No se pudo reproducir. Revisa tu conexión.',{kind:'error',retry:()=>{window.retried=true;}}));
    assert.equal(await first.locator('.toast').getAttribute('role'),'alert');
    await first.getByRole('button',{name:'REINTENTAR',exact:true}).click();
    await first.waitForFunction(()=>window.retried);
    // Keep the same native video node through zoom, lyrics and resizing.
    await first.evaluate(async track=>{state.isMuted=true;state.queue=[track];state.queueIndex=0;await playTrack(track,true);await setInlineVideo(true);document.body.classList.add('player-expanded');window.testMedia=audio;},tracks[0]);
    await first.waitForFunction(()=>audio.readyState>=2&&audio.videoWidth>0&&document.body.classList.contains('player-expanded'));
    first.setDefaultTimeout(8000);
    for(const viewport of [{width:1180,height:760},{width:900,height:620},{width:390,height:844}]){
      console.log('Checking video + lyrics',viewport);
      await first.setViewportSize(viewport);
      await first.evaluate(()=>{renderLyrics({lines:[{text:'Letra de prueba',timeMs:0}],synced:true});if(!state.lyricsOpen)document.getElementById('lyrics-toggle-btn').click();});
      await first.waitForTimeout(350);
      await first.locator('.now-playing-cover-wrap').click();
      await first.waitForFunction(()=>document.body.classList.contains('cover-zoom'));
      const samples=await first.evaluate(()=>new Promise(resolve=>{
        const rows=[],until=performance.now()+450;
        const tick=()=>{const cover=document.querySelector('.now-playing-cover-wrap').getBoundingClientRect();rows.push({w:cover.width,h:cover.height,display:getComputedStyle(audio).display,same:audio===window.testMedia});if(performance.now()<until)requestAnimationFrame(tick);else resolve(rows);};tick();
      }));
      assert(samples.every(row=>row.w>0&&row.h>0&&row.display!=='none'&&row.same),'Video surface stays mounted and visible');
      if(viewport.width>=900){
        const cover=await first.locator('.now-playing-cover-wrap').boundingBox(),drawer=await first.locator('#lyrics-drawer').boundingBox();
        assert(cover.x+cover.width<=drawer.x-8,'Zoom recalculates the width beside the lyrics');
      }
      const overlay=await first.locator('.now-playing-cover-wrap').evaluate(node=>getComputedStyle(node,'::after').backgroundImage);
      assert(overlay.includes('linear-gradient'),'Video blends into the controls');
      await first.screenshot({path:path.join(artifacts,`account-video-${viewport.width}.png`)});
      await first.locator('.now-playing-cover-wrap').click();
      await first.waitForFunction(()=>!document.body.classList.contains('cover-zoom'));
    }
    await first.evaluate(async ([first,second,third]) => {
      const missing = {...second,thumbnail:'missing-playlist-art.png'};
      await storage.savePlaylist({id:'later-art',name:'Portada posterior',tracks:[{...first,thumbnail:''},missing,third]});
      await storage.savePlaylist({id:'default-art',name:'Portada genérica',tracks:[missing]});
      clearTimeout(cloudSaveTimer);
    }, tracks.slice(0,3));
    const source = first.locator('#player-source');
    await source.press('Enter');
    const playlistSource = first.getByRole('listbox',{name:'Playlists'});
    const laterArt = playlistSource.getByRole('option',{name:/Portada posterior/}).locator('img');
    const defaultArt = playlistSource.getByRole('option',{name:/Portada genérica/}).locator('img');
    await laterArt.scrollIntoViewIfNeeded();
    await first.waitForFunction(node=>node.naturalWidth>0 && node.getAttribute('src')==='logo_complete.png',await laterArt.elementHandle());
    await defaultArt.scrollIntoViewIfNeeded();
    await first.waitForFunction(node=>node.naturalWidth>0 && node.getAttribute('src')==='icons/playlist.svg',await defaultArt.elementHandle());
    await first.keyboard.press('End');
    assert(await playlistSource.getByRole('option').last().evaluate(node=>document.activeElement===node),'Keyboard navigation reaches the last playlist');
    await first.screenshot({path:path.join(artifacts,'collection-source-picker-390.png')});
    await first.keyboard.press('Escape');
    assert(await source.evaluate(node=>document.activeElement===node),'The source picker restores keyboard focus');
    await first.evaluate(()=>document.body.classList.remove('player-expanded'));
    await first.waitForFunction(()=>!document.documentElement.classList.contains('player-morph'));
    for(const viewport of [{width:1180,height:760},{width:390,height:844}]){
      await first.setViewportSize(viewport);
      await first.evaluate(()=>document.getElementById('settings-btn').click());
      await first.locator('#settings-modal').waitFor({state:'visible'});
      const geometry=await first.evaluate(()=>{
        const selectors=['.settings-user-card','#settings-appearance-block','#playback-settings-card','#settings-downloads-block'];
        return selectors.map(selector=>{const r=document.querySelector(selector).getBoundingClientRect();return {selector,y:r.y,bottom:r.bottom,h:r.height};});
      });
      assert(geometry.every(row=>row.h>40),'Settings sections measure their content');
      for(let i=1;i<geometry.length;i++)assert(geometry[i-1].bottom<=geometry[i].y,'Settings stay in a single non-overlapping column');
      await first.screenshot({path:path.join(artifacts,`settings-account-${viewport.width}.png`)});
      await first.locator('#playback-settings-card').scrollIntoViewIfNeeded();
      await first.screenshot({path:path.join(artifacts,`settings-playback-${viewport.width}.png`)});
      await first.locator('#close-settings-btn').click();
    }
    // Web downloads are disabled by default: buttons are blocked with clear messaging while local import stays active.
    await first.setViewportSize({width:1180,height:760});
    await first.evaluate(async()=>{await loadPlaylistView((await libraryData()).playlists.find(row=>row.name==='Mix'));});
    assert(await first.locator('.playlist-auto-download').isDisabled(),'Auto-download pill is disabled on web by default');
    await first.locator('#library-content-list .row-item .more-btn').first().click();
    await first.locator('#track-context-menu').waitFor({state:'visible'});
    assert.equal(await first.locator('#ctx-download').getAttribute('aria-disabled'),'true','Context menu download item is marked disabled');
    assert(await first.locator('#ctx-download-badge').isVisible(),'Context menu download item shows app-only badge');
    await first.locator('#ctx-download').click();
    assert(/Android o Windows/.test(await first.evaluate(()=>[...document.querySelectorAll('.toast')].map(t=>t.textContent).join(' '))),'Clicking blocked download explains to use Android or Windows');
    await first.evaluate(()=>loadDownloadsView());
    await first.locator('.dl-unavailable-notice').waitFor({state:'visible'});
    assert(await first.locator('#dl-start').isDisabled(),'Main Download button is disabled on web');
    assert(await first.locator('#dl-links').isDisabled(),'Links input is disabled on web');
    assert(!(await first.locator('#dl-import-songs').isDisabled()),'Local song import stays enabled on web');
    assert(!(await first.locator('#dl-import-folder').isDisabled()),'Local folder import stays enabled on web');
    await first.screenshot({path:path.join(artifacts,'downloads-blocked-1180.png')});
    await first.setViewportSize({width:390,height:844});
    await first.screenshot({path:path.join(artifacts,'downloads-blocked-390.png')});

    await first.setViewportSize({ width: 1180, height: 760 });
    const homonyms = [1, 2, 3].map(index => ({
      id: 'homonym000' + index, title: 'Mismo título', artist: 'Artista ' + index,
      duration: 12, thumbnail: 'logo_complete.png'
    }));
    await first.evaluate(async tracks => {
      await storage.saveOfflineTrack(tracks[0], new Blob(['synthetic'], { type: 'audio/wav' }), null);
      await storage.savePlaylist({ id: 'homonyms', name: 'Coincidencias de título', tracks });
      await loadPlaylistView((await storage.getAllPlaylists()).find(playlist => playlist.id === 'homonyms'));
    }, homonyms);
    const rows = first.locator('#library-content-list .row-item');
    const downloaded = rows.locator('.row-download-state.downloaded:visible');
    await downloaded.waitFor();
    assert.equal(await rows.count(), 3);
    assert.equal(await downloaded.evaluate(badge => badge.closest('.row-item').dataset.trackId), homonyms[0].id);
    const closeNotice = first.locator('.notice-close:visible').first();
    if (await closeNotice.isVisible()) await closeNotice.click();
    await first.screenshot({ path: path.join(artifacts, 'downloads-homonyms-1180.png') });
    await rows.filter({ has: first.locator('.row-download-state.downloaded:visible') }).locator('.more-btn').click();
    await first.locator('#ctx-delete-device').click();
    await first.locator('dialog.musicbox-dialog').getByRole('button', { name: 'Confirmar', exact: true }).click();
    await downloaded.waitFor({ state: 'hidden' });
    assert.equal(await rows.count(), 3, 'Removing an online track’s local copy preserves the playlist');
    assert.deepEqual(errors,[]);console.log('OK: settings geometry, blocked web downloads, two account sessions, shared dates/preferences/activity, collection scroll, retry notices, MP4 + lyrics + zoom at three sizes');
  }catch(error){
    if (!pages.length) throw error;
    await pages[0].screenshot({path:path.join(artifacts,'account-layout-failure.png')});
    console.log(await pages[0].evaluate(()=>Object.fromEntries(['.player-left','.now-playing-cover-wrap','#lyrics-drawer','.player-center'].map(selector=>{const r=document.querySelector(selector).getBoundingClientRect();return [selector,{x:r.x,y:r.y,w:r.width,h:r.height}];}))));
    throw error;
  }finally{await browser.close();server.close();}
})().catch(error=>{console.error(error);process.exitCode=1;server.close();});
