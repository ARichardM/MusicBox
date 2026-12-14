/*
 * Aprueba un inicio de sesión por QR: el navegador canjea el permiso de Google por una sesión nueva
 * y la entrega al equipo que mostró el código. No guarda nada y no toca la sesión del propio navegador.
 */
(function () {
  'use strict';

  const CODE_RE = /^[A-Z0-9]{6}$/;
  const APPROVE_ENDPOINT = '/api/auth/link/approve';

  function readCode(search) {
    try {
      const raw = (new URLSearchParams(search || '').get('c') || '').trim().toUpperCase();
      return CODE_RE.test(raw) ? raw : '';
    } catch (_) {
      return '';
    }
  }

  function pickLanguage(tag) {
    const value = String(tag || '').toLowerCase();
    if (!value) return 'es';
    return value.indexOf('es') === 0 ? 'es' : 'en';
  }

  const TEXTS = {
    es: {
      title: 'Iniciar sesión en MusicBox',
      lead: 'Autoriza el equipo que muestra el código para que entre con tu cuenta.',
      code: 'Código',
      approve: 'Autorizar este equipo',
      working: 'Conectando con Google…',
      done: 'Listo. Ese equipo ya inició sesión en tu cuenta.',
      foot: 'Después puedes cerrar esta pestaña.',
      missing: 'Este enlace no trae un código válido. Vuelve a generar el QR en ese equipo.',
      noConfig: 'El inicio de sesión no está configurado en este servidor.',
      noPopup: 'Tu navegador bloqueó la ventana de Google. Permite las ventanas emergentes y reintenta.',
      cancelled: 'Cancelaste el inicio de sesión.',
      expired: 'El código caducó o ya se usó. Genera uno nuevo en ese equipo.',
      failed: 'No se pudo completar. Inténtalo de nuevo.'
    },
    en: {
      title: 'Sign in to MusicBox',
      lead: 'Approve the device showing the code so it signs in with your account.',
      code: 'Code',
      approve: 'Approve this device',
      working: 'Connecting to Google…',
      done: 'Done. That device is now signed in to your account.',
      foot: 'You can close this tab now.',
      missing: 'This link has no valid code. Generate the QR again on that device.',
      noConfig: 'Sign-in is not configured on this server.',
      noPopup: 'Your browser blocked the Google window. Allow pop-ups and try again.',
      cancelled: 'You cancelled the sign-in.',
      expired: 'The code expired or was already used. Generate a new one on that device.',
      failed: 'It could not be completed. Please try again.'
    }
  };

  function texts(language) {
    return TEXTS[language] || TEXTS.es;
  }

  /** Lo que viaja al equipo que espera: el permiso de Google recién concedido y quién lo aprobó. */
  function sessionFromCredential(credential, fbUser) {
    const token = credential && credential.idToken;
    if (!token) return null;
    return {
      google_id_token: token,
      user: {
        uid: (fbUser && fbUser.uid) || '',
        email: (fbUser && fbUser.email) || '',
        name: (fbUser && fbUser.displayName) || ''
      }
    };
  }

  async function postJson(url, body) {
    const response = await fetch(url, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(body)
    });
    let payload = {};
    try { payload = await response.json(); } catch (_) {}
    return { ok: response.ok, status: response.status, payload };
  }

  const api = { CODE_RE, readCode, pickLanguage, texts, sessionFromCredential };
  if (typeof module !== 'undefined' && module.exports) module.exports = api;
  if (typeof document === 'undefined') return;

  const $ = (id) => document.getElementById(id);
  const button = $('approve');
  const status = $('status');
  const codeRow = $('code-row');
  const language = pickLanguage(navigator.language);
  const t = texts(language);
  const code = readCode(location.search);
  let busy = false;
  let finished = false;

  document.documentElement.lang = language;
  $('title').textContent = t.title;
  $('lead').textContent = t.lead;
  $('code-label').textContent = t.code;
  $('foot').textContent = t.foot;
  button.textContent = t.approve;

  function say(message, tone) {
    status.textContent = message || '';
    if (tone) status.dataset.tone = tone; else delete status.dataset.tone;
  }

  function setBusy(value, message) {
    busy = value;
    button.disabled = value || finished;
    button.textContent = value ? t.working : t.approve;
    if (message) say(message);
  }

  if (!code) {
    say(t.missing, 'error');
    button.disabled = true;
    return;
  }
  codeRow.hidden = false;
  $('code').textContent = code;

  const config = window.MUSICBOX_FIREBASE_CONFIG;
  if (!config || !config.apiKey) {
    say(t.noConfig, 'error');
    return;
  }

  let auth = null;
  try {
    firebase.initializeApp(config);
    auth = firebase.auth();
  } catch (_) {
    say(t.noConfig, 'error');
    return;
  }
  button.disabled = false;

  async function finishApproval(targetCode, result) {
    const credential = firebase.auth.GoogleAuthProvider.credentialFromResult(result);
    const session = sessionFromCredential(credential, result && result.user);
    if (!session) throw Object.assign(new Error(t.failed), { code: 'musicbox/no-credential' });
    const reply = await postJson(APPROVE_ENDPOINT, { code: targetCode, session: session });
    if (reply.status === 404 || reply.status === 409) {
      finished = true;
      button.disabled = true;
      say(t.expired, 'error');
      return;
    }
    if (!reply.ok) throw Object.assign(new Error(t.failed), { code: 'musicbox/approve' });
    finished = true;
    button.disabled = true;
    button.textContent = t.done;
    say(t.done, 'ok');
    $('foot').textContent = t.foot;
  }

  // Si regresamos de un redirect de Google en móvil, completamos la aprobación automáticamente.
  auth.getRedirectResult().then(async (result) => {
    const pendingCode = sessionStorage.getItem('musicbox_link_code') || code;
    if (!result || !result.user) return;
    sessionStorage.removeItem('musicbox_link_code');
    setBusy(true, t.working);
    try {
      await finishApproval(pendingCode, result);
    } catch (_) {
      say(t.failed, 'error');
      setBusy(false);
    }
  }).catch(() => {
    sessionStorage.removeItem('musicbox_link_code');
  });

  async function approve() {
    if (busy || finished) return;
    setBusy(true, t.working);
    const provider = new firebase.auth.GoogleAuthProvider();
    try {
      const result = await auth.signInWithPopup(provider);
      await finishApproval(code, result);
    } catch (error) {
      const reason = error && error.code;
      if (reason === 'auth/popup-blocked' || reason === 'auth/operation-not-supported-in-this-environment' || reason === 'musicbox/no-credential') {
        try {
          sessionStorage.setItem('musicbox_link_code', code);
          await auth.signInWithRedirect(provider);
          return;
        } catch (_) {
          sessionStorage.removeItem('musicbox_link_code');
        }
      }
      if (reason === 'auth/popup-closed-by-user' || reason === 'auth/cancelled-popup-request') {
        say(t.cancelled, 'error');
      } else if (reason === 'auth/popup-blocked') {
        say(t.noPopup, 'error');
      } else {
        say(t.failed, 'error');
      }
      setBusy(false);
    }
  }

  button.addEventListener('click', approve);
})();
