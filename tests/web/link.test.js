/* Aprobación del inicio de sesión por QR: lectura del código, idioma y permiso que viaja al equipo. */
const assert = require('node:assert/strict');
const path = require('node:path');

const link = require(path.resolve('apps/web/frontend/link/link.js'));

assert.equal(link.readCode('?c=abc123'), 'ABC123', 'el código se normaliza a mayúsculas');
assert.equal(link.readCode('?c=abcd12'), 'ABCD12');
assert.equal(link.readCode('?c=abc'), '', 'un código corto no vale');
assert.equal(link.readCode('?c=abcdef7'), '', 'un código largo no vale');
assert.equal(link.readCode('?c='), '');
assert.equal(link.readCode(''), '');
assert.equal(link.readCode('?c=%20abc123%20'), 'ABC123', 'los espacios sobrantes se descartan');
assert.equal(link.readCode('?otro=abc123'), '', 'sin parámetro c no hay código');

assert.equal(link.pickLanguage('es-CL'), 'es');
assert.equal(link.pickLanguage('es'), 'es');
assert.equal(link.pickLanguage('en-US'), 'en');
assert.equal(link.pickLanguage('fr-FR'), 'en');
assert.equal(link.pickLanguage(undefined), 'es', 'sin idioma conocido, español');

for (const language of ['es', 'en']) {
  const texts = link.texts(language);
  for (const key of ['title', 'lead', 'code', 'approve', 'working', 'done', 'missing', 'noConfig', 'cancelled', 'expired', 'failed']) {
    assert.equal(typeof texts[key], 'string', `${language}.${key}`);
    assert.ok(texts[key].length > 0, `${language}.${key} vacío`);
  }
}
assert.equal(link.texts('xx').title, link.texts('es').title, 'idioma desconocido cae a español');
assert.notEqual(link.texts('es').approve, link.texts('en').approve);

// Lo único que viaja al equipo que espera es el permiso de Google recién concedido.
const session = link.sessionFromCredential(
  { idToken: 'permiso-de-google' },
  { uid: 'uid-1', email: 'a@b.test', displayName: 'Persona' });
assert.deepEqual(session, {
  google_id_token: 'permiso-de-google',
  user: { uid: 'uid-1', email: 'a@b.test', name: 'Persona' }
});
assert.equal(link.sessionFromCredential(null, { uid: 'u' }), null, 'sin permiso no hay sesión');
assert.equal(link.sessionFromCredential({}, { uid: 'u' }), null);
assert.equal(link.sessionFromCredential({ idToken: '' }, { uid: 'u' }), null);
assert.deepEqual(link.sessionFromCredential({ idToken: 'solo-permiso' }, null).user,
  { uid: '', email: '', name: '' }, 'sin datos del usuario el permiso sigue siendo válido');

console.log('link.test.js OK');
