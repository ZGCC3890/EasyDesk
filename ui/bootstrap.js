'use strict';
(async () => {
  const response = await fetch('keys.json');
  if (!response.ok) throw Error('无法载入键位表');
  window.keyCatalog = await response.json();
  for (const file of ['input', 'deck', 'routes', 'direct', 'video', 'trust', 'app', 'preferences', 'updates', 'control', 'files', 'clipboard']) {
    await new Promise((resolve, reject) => {
      const script = document.createElement('script');
      script.src = file + '.js';
      script.onload = resolve;
      script.onerror = () => reject(Error('无法载入 ' + file));
      document.head.append(script);
    });
  }
})().catch((e) => document.body.replaceChildren(document.createTextNode(e.message)));
