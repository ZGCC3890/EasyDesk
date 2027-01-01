'use strict';

(() => {
  const panel = $('options');
  if (android) {
    const version = android.appVersion();
    if (version) txt('appVersion', 'EasyDesk ' + version);
  }
  const choices = [
    ['route', '连接方式', 'connect', [['auto', '自动择优'], ['direct', '直连优先'], ['wss', '仅中继']]],
    ['quality', '默认画质', 'image', [['detail', '画面优先'], ['motion', '帧率优先'], ['mono', '极速灰度']]],
    ['mode', '操作模式', 'mouse', [['touch', '触控模式'], ['pointer', '指针模式']]],
  ];
  const toggles = [
    ['defaultFit', 'fit', true],
    ['showStats', 'showStats', true],
    ['reduceMotion', 'reduceMotion', false],
  ];

  // One preference store, with accessible radio groups shared by Settings and Home.
  function addChoices(container, [key, title, glyph, options]) {
    const row = node('div', null, 'choiceRow');
    const name = node('span', title);
    icon(name, glyph);
    const group = node('div', null, 'segment');
    group.setAttribute('role', 'radiogroup');
    group.setAttribute('aria-label', title);
    for (const [value, text] of options) {
      const label = node('label');
      const input = node('input');
      input.type = 'radio';
      input.name = container.id + '-' + key;
      input.dataset.option = key;
      input.value = value;
      input.onchange = () => {
        if (input.checked) {
          store(key, value);
          load();
        }
      };
      label.append(input, node('span', text));
      group.append(label);
    }
    row.append(name, group);
    return row;
  }
  for (const box of token ? [$('prefFields')] : [$('prefFields'), $('quickFields')]) {
    box.prepend(...choices.map((item) => addChoices(box, item)));
  }
  function motion() {
    document.documentElement.classList.toggle('reduced', pref('reduceMotion', false));
  }
  function load() {
    for (const [key, , , options] of choices) {
      const stored = pref(key, options[0][0]);
      const value = options.some(([id]) => id === stored) ? stored : options[0][0];
      for (const input of all('input[data-option="' + key + '"]')) input.checked = input.value === value;
    }
    for (const [id, key, initial] of toggles) $(id).checked = pref(key, initial);
    motion();
  }
  for (const [id, key] of toggles) {
    $(id).onchange = (e) => {
      store(key, e.target.checked);
      if (key === 'reduceMotion') motion();
    };
  }
  load();
  document.addEventListener('preferencesChanged', load);
  on('resetOptions', () => {
    for (const [key] of choices) localStorage.removeItem(key);
    for (const [, key] of toggles) {
      if (key !== 'reduceMotion') localStorage.removeItem(key);
    }
    load();
  });

  function relayMessage(text, error = false) {
    txt('relayResult', text);
    $('relayResult').classList.toggle('error', error);
    show('relayResult', !!text);
  }
  show('copyRoute', !!token);
  let cancelTest;
  function stopTest() {
    cancelTest?.();
    cancelTest = null;
    $('testRelay').disabled = false;
  }
  panel.addEventListener('close', stopTest);
  $('relayForm').addEventListener('input', () => { stopTest(); relayMessage(''); });
  on('testRelay', () => {
    try {
      const relay = parseRelay($('relayPrefix').value, $('relayPort').value.trim());
      const current = currentRelay();
      if (relay.prefix !== current.prefix || relay.port !== current.port) {
        return relayMessage('请先保存服务器设置再测试。', true);
      }
      $('testRelay').disabled = true;
      relayMessage('正在测试中继连接…');
      cancelTest = dialRelay(relay, ws => {
        ws.close();
        stopTest();
        relayMessage('中继连接成功');
      }, reason => { stopTest(); relayMessage(reason, true); }, () => relayMessage('正在重试中继连接…'));
    } catch (e) { stopTest(); relayMessage(e.message, true); }
  });
  on('copyRoute', async () => {
    try {
      const { route } = await local('route');
      await navigator.clipboard.writeText(route);
      relayMessage('已复制本机登记标识，可填入服务器的 registry.json。');
    } catch (e) { relayMessage(e.message, true); }
  });
  $('relayForm').onsubmit = async (event) => {
    event.preventDefault();
    stopTest();
    $('saveRelay').disabled = true;
    try {
      const relay = parseRelay($('relayPrefix').value, $('relayPort').value.trim());
      const saved = currentRelay();
      if (saved.prefix === relay.prefix && saved.port === relay.port) {
        relayMessage('当前已使用此服务器。');
        return;
      }
      if (token) await local('setRelay', relay);
      else if (!android.setRelay(relay.prefix, relay.port)) throw Error('无法保存中继服务器设置');
      // A fresh document picks up the new connect-src restriction.
      sessionStorage.setItem('relaySaved', '1');
      if (!token && typeof android.reloadRelay === 'function') android.reloadRelay();
      else location.reload();
    } catch (e) { relayMessage(e.message, true); }
    finally { $('saveRelay').disabled = false; }
  };
  if (sessionStorage.getItem('relaySaved')) {
    sessionStorage.removeItem('relaySaved');
    toast('已保存中继服务器');
  }
  const login = $('launchOnLogin');
  async function startup(enabled) {
    login.disabled = true;
    show('settingsError', false);
    try {
      const result = await local('startup', {enabled});
      show('launchRow', typeof result.startup === 'boolean');
      login.checked = result.startup === true;
    } catch (e) {
      if (enabled !== undefined) login.checked = !enabled;
      txt('settingsError', e.message);
      show('settingsError');
    } finally { login.disabled = false; }
  }
  login.onchange = () => startup(login.checked);
  on('preferences', () => {
    load();
    const relay = currentRelay();
    $('relayPrefix').value = relay.prefix;
    $('relayPort').value = relay.port;
    relayMessage('');
    if (token) startup();
    panel.showModal();
  });
  on('closePrefs', () => panel.close());
  on('rename', async () => {
    const item = devices[selected];
    if (!item) return;
    const name = (await ask('重命名设备', '', '保存', item.name))?.trim();
    if (!name || name === item.name) return;
    if (name.length > 40) return toast('设备名称最多 40 个字符');
    try {
      if (token && item.remember) await local('remember', {code: item.code, name});
      item.name = name;
      save();
    } catch (e) { toast(e.message); }
  });
})();
