'use strict';

// One non-exportable signing key per paired host. Never copy the private key
// into device lists, settings exports or messages.
async function controllerKey(host) {
  const db = await new Promise((resolve, reject) => {
    const req = indexedDB.open('EasyDeskController', 1);
    req.onupgradeneeded = () => req.result.createObjectStore('keys');
    req.onsuccess = () => resolve(req.result);
    req.onerror = () => reject(req.error);
  });
  function transaction(value) {
    return new Promise((resolve, reject) => {
      const tx = db.transaction('keys', value ? 'readwrite' : 'readonly');
      const store = tx.objectStore('keys');
      const request = value ? store.add(value, host) : store.get(host);
      tx.oncomplete = () => resolve(request.result);
      tx.onabort = () => reject(tx.error);
    });
  }
  try {
    const previous = await transaction();
    if (previous) return previous;
    const pair = await crypto.subtle.generateKey(
      { name: 'ECDSA', namedCurve: 'P-256' }, false, ['sign', 'verify'],
    );
    try {
      await transaction(pair);
    } catch (e) {
      if (e.name !== 'ConstraintError') throw e;
      return transaction();
    }
    return pair;
  } finally {
    db.close();
  }
}

async function deviceProof(host, binding) {
  const keys = await controllerKey(host);
  const bytes = new Uint8Array(await crypto.subtle.exportKey('raw', keys.publicKey));
  const signature = await crypto.subtle.sign(
    { name: 'ECDSA', hash: 'SHA-256' }, keys.privateKey,
    join(enc.encode('EasyDesk/desktop-access/1'), binding),
  );
  const label = Array.from((await hash(bytes)).slice(0, 6), b => b.toString(16).padStart(2, '0'))
    .join('').toUpperCase().match(/.{4}/g).join(' ');
  const encode = data => btoa(String.fromCharCode(...new Uint8Array(data)));
  return { label, message: { t: 'deviceProof', key: encode(bytes), proof: encode(signature) } };
}
