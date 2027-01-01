'use strict';
const keyboard = new KeyboardLayout(keyCatalog),
  mapper = $('mapper');
const names = Object.fromEntries(keyCatalog.map((k) => [k.id, k.label]));
const repeating = new RepeatClock(keyboard, send);
const router = new KeyRouter(keyboard, (m) => repeating.accept(m), pref('map', {}));
let shortcuts = pref('combos', []),
  latching = false;
function capturing() {
  return video && !question.open && !mapper.open && !(visible('keys') && document.activeElement === $('ime'));
}
function capture() {
  android?.capture(!question.open && (mapper.open || capturing()));
  pointerArea();
}
function release() {
  router.reset();
  latching = false;
  mark('holdKeys', false);
  liveDeck.paint(router.targets);
  testRouter.reset();
  if (mapper.open && purpose === 'test') editDeck.paint(testRouter.targets, seen);
  mouse.reset();
  lastTap = null;
  touches.clear();
  gesture = null;
  capture();
}
function priorityStatus() {
  show('priorityRow', !!android && purpose !== 'combo');
  if (!android || purpose === 'combo' || !mapper.open) return;
  if (android.extendedLayouts()) return android.layoutStatus();
  txt('priorityState', android.keyboardMode() === 'priority'
    ? '优先过滤已连接'
    : '优先过滤未连接');
}
let hardwarePaused = false, recovery;
on('recoverKeys', () => {
  if (recovery === 'serviceOff') android.keyboardSettings();
  else if (recovery === 'imeOff') android.imeSettings();
  else android.autoLayout(true);
});
window.nativeLayout = (auto, service, enabled, physical, state, guard = false) => {
  const blocked = guard && (!service || !enabled || state !== 'active');
  if (blocked && !hardwarePaused) {
    router.reset();
    testRouter.reset();
    liveDeck.paint(router.targets);
  }
  hardwarePaused = blocked;
  recovery = guard && !service ? 'serviceOff' : state;
  txt('recoverKeys', recovery === 'serviceOff' ? '无障碍设置' : '恢复键盘');
  show('recoverKeys', video && blocked && !['switching', 'restoring'].includes(state));
  if (!mapper.open || purpose === 'combo') return;
  show('prioritySettings', !service);
  show('imeSettings', !enabled);
  show('layoutSettings', enabled);
  show('autoLayout', auto || (service && enabled));
  $('autoLayout').setAttribute('aria-checked', String(auto));
  txt('autoLayout', auto ? '自动切换已开' : '开启自动切换');
  const next = !service ? '优先过滤未连接'
    : !enabled ? '专用输入法未启用'
    : !physical ? '未连接实体键盘'
    : !auto ? '系统布局' : '自动切换待命';
  txt('priorityState', {
    active: 'EasyDesk',
    switching: '正在切换实体键盘…',
    manual: '已保留手动选择的输入法',
    failed: '未能切换，请检查输入法及无障碍服务',
    restoring: '正在恢复原输入法…',
    restoreFailed: '请在系统输入法选择器中切回日常输入法',
  }[state] || next);
};
function receiveKey(event, desc) {
  if (question.open) return false;
  if (mapper.open) {
    if (event) inspectKey(event, desc);
    return true;
  }
  if (!capturing()) return false;
  if (event) router.event(event);
  return true;
}
window.nativeKey = (device, scan, key, phase, keyName, display, stage) => {
  if (hardwarePaused) return;
  const layer = {
    capture: '窗口捕获',
    priority: '优先过滤',
    preIme: '输入法前',
    window: '窗口',
    shortcut: '窗口快捷键',
  }[stage];
  receiveKey(
    keyboard.fromAndroid(device, scan, key, phase, display),
    [keyboard.overlay(scan, key) ? 'EasyDesk' : layer, keyName, '键值 ' + key, '扫描码 ' + scan]
      .filter(Boolean)
      .join(' · '),
  );
};
window.nativeFocus = (focused) => {
  if (!focused) release();
  else {
    priorityStatus();
    capture();
  }
  window.clipFocus?.(focused);
};
for (const type of ['keydown', 'keyup'])
  window.addEventListener(
    type,
    (e) => {
      if (question.open || e.isComposing || (!mapper.open && !capturing())) return;
      if (hardwarePaused || receiveKey(keyboard.fromWeb(e), e.code || e.key || '浏览器')) {
        e.preventDefault();
        e.stopImmediatePropagation();
      }
    },
    true,
  );
window.addEventListener('blur', release);
document.addEventListener('visibilitychange', () => {
  if (document.hidden) release();
});
document.addEventListener('focusin', () => {
  if (!mapper.open && !capturing()) release();
  else capture();
});
document.addEventListener('focusout', () => setTimeout(capture, 0));
window.nativeBlur = release;
window.nativeBack = () => {
  if (question.open) question.close('cancel');
  else if ($('updatePanel').open) $('updatePanel').close();
  else if ($('options').open) $('options').close();
  else if (mapper.open) mapper.close();
  else if (imeOpen) android?.ime(false);
  else if (visible('keys')) hideKeys();
  else if (visible('tools')) show('tools', false);
  else if (link && visible('explorer')) {
    leaveFiles();
  } else if (link) {
    if (link.ready) disconnect();
    else end();
  } else android?.minimize();
};
const selectedKeys = new Set(),
  seen = new Set();
let purpose = 'map',
  candidate = null,
  sourceName = '';
const testRouter = new KeyRouter(keyboard, () => {}, router.bindings);
const editDeck = new KeyDeck($('editDeck'), keyboard, (b, id) => {
  b.onclick = () => {
    if (purpose === 'test') return;
    if (purpose === 'map') selectedKeys.clear();
    if (selectedKeys.has(id)) selectedKeys.delete(id);
    else selectedKeys.add(id);
    renderChoices();
  };
});
const labels = pref('sourceNames', {});
function renderChoices() {
  const testing = purpose === 'test';
  editDeck.paint(testing ? testRouter.targets : selectedKeys, seen);
  const el = $('selection');
  el.replaceChildren();
  if (testing) el.textContent = '已识别 ' + seen.size + ' 个键';
  else {
    if (!selectedKeys.size) el.textContent = purpose === 'map' ? '尚未选择目标键' : '尚未选择按键';
    for (const id of selectedKeys) el.append(node('kbd', names[id]));
  }
  $('bind').disabled = !testing && (!selectedKeys.size || (purpose === 'map' && !candidate));
}
function resetChoices() {
  selectedKeys.clear();
  seen.clear();
  testRouter.reset();
  candidate = null;
  sourceName = '';
  txt('raw', '');
  renderChoices();
}
function inspectKey(event, desc) {
  const n = router.bindings[event.id] ?? event.code;
  if (purpose === 'test') {
    if (!testRouter.event(event)) return;
    if (event.phase === 'down') {
      seen.add(n);
      editDeck.reveal(n);
    }
    if (event.phase !== 'repeat') {
      txt('raw', desc + '  →  ' + names[n] + (event.phase === 'up' ? ' · 已松开' : ' · 按下'));
      renderChoices();
    }
  } else if (event.phase === 'down') {
    if (purpose === 'map') {
      candidate = event.id;
      sourceName = names[event.code] || desc.split(' · ').slice(1, 3).join(' ') || desc;
      selectedKeys.clear();
      txt('raw', desc + '  →  ' + (names[n] || '未映射'));
    }
    if (keyboard.keys.has(n)) selectedKeys.add(n);
    renderChoices();
  }
}
function bindings() {
  const box = $('bindings');
  box.replaceChildren();
  for (const [id, n] of Object.entries(router.bindings)) {
    const item = node('div', null, 'binding');
    const remove = button(
      '',
      () => {
        delete labels[id];
        delete router.bindings[id];
        store('sourceNames', labels);
        store('map', router.bindings);
        bindings();
        resetChoices();
      },
      'close',
    );
    remove.ariaLabel = '删除映射';
    item.append(node('span', (labels[id] || id.split(':').at(-1)) + ' → ' + names[n]), remove);
    box.append(item);
  }
}
function mapping(which = 'map') {
  android?.ime(false);
  release();
  purpose = which;
  show('tools', false);
  const combo = purpose === 'combo',
    testing = purpose === 'test';
  show('deckMode', !combo);
  show('learn', purpose === 'map');
  show('bindings', purpose === 'map');
  mark('mapTab', purpose === 'map');
  mark('testTab', testing);
  txt('deckTitle', combo ? '新建组合键' : testing ? '键盘测试' : '键位映射');
  txt('bind', combo ? '保存组合键' : testing ? '完成' : '保存映射');
  $('editDeck').classList.toggle('testing', testing);
  bindings();
  resetChoices();
  if (!mapper.open) mapper.showModal();
  priorityStatus();
  editDeck.select(0);
  capture();
}
on('prioritySettings', () => android?.keyboardSettings());
on('imeSettings', () => android?.imeSettings());
on('layoutSettings', () => android?.physicalSettings());
on('autoLayout', async () => {
  if ($('autoLayout').getAttribute('aria-checked') === 'true') return android.autoLayout(false);
  if (await ask(
    '开启自动切换？',
    '远控和键位面板将临时使用 EasyDesk 实体键盘，离开后恢复原输入法。',
    '开启',
  )) android.autoLayout(true);
});
for (const id of ['openMap', 'mapping', 'mapTab']) on(id, () => mapping());
for (const id of ['testTab', 'testKeys']) on(id, () => mapping('test'));
on('mapClose', () => mapper.close());
mapper.onclose = () => {
  resetChoices();
  capture();
};
on('learn', resetChoices);
on('clearSelection', () => {
  if (purpose === 'test') resetChoices();
  else {
    selectedKeys.clear();
    renderChoices();
  }
});
on('bind', () => {
  const group = [...selectedKeys];
  if (purpose === 'test') return mapper.close();
  if (!group.length) return;
  if (purpose === 'map') {
    if (!candidate) return;
    router.bindings[candidate] = group[0];
    labels[candidate] = sourceName;
    store('map', router.bindings);
    store('sourceNames', labels);
    bindings();
    resetChoices();
    txt('raw', '已保存');
  } else {
    if (!shortcuts.some((a) => String(a) === String(group))) {
      shortcuts.push(group);
      store('combos', shortcuts);
      combos();
    }
    mapper.close();
  }
});
function hideKeys() {
  show('keys', false);
  $('ime').blur();
  release();
}
function openKeys() {
  android?.ime(false);
  show('tools', false);
  show('keys');
  capture();
}
let imeOpen = false;
if (android) {
  show('ime', false);
  show('sendText', false);
}
window.nativeImeError = (message) => { if (video) toast(message); };
window.nativeIme = (on) => {
  imeOpen = on && video;
  mark('keyboard', imeOpen);
  if (imeOpen) {
    fit = true;
    zoom = 1;
    dx = dy = 0;
    updateOptions();
  } else if (video) {
    release();
    android?.fullscreen(true);
  }
  layout();
};
function imeTap(code) {
  router.combo([keyboard.web.get(code)]);
}
window.nativeText = (text) => {
  if (!capturing()) return;
  for (const token of text.split(/(\r\n|[\r\n\t])/)) {
    if (!token) continue;
    if (token === '\t') imeTap('Tab');
    else if (/^[\r\n]/.test(token)) imeTap('Enter');
    else {
      const chars = Array.from(token);
      for (let i = 0; i < chars.length; i += 1024)
        send({ t: 'text', text: chars.slice(i, i + 1024).join('') });
    }
  }
};
window.nativeDelete = (before, after) => {
  if (!capturing()) return;
  for (let i = 0; i < Math.min(128, before); i++) imeTap('Backspace');
  for (let i = 0; i < Math.min(128, after); i++) imeTap('Delete');
};
window.nativeSoftKey = (key, action, repeat) => {
  if (!capturing()) return;
  const phase = action === 1 ? 'up' : repeat ? 'repeat' : 'down';
  const code = keyboard.android.get(key);
  if (code) router.event(keyboard.hardware('ime', key, code, phase));
};
on('keyboard', () => {
  if (!android) return visible('keys') ? hideKeys() : openKeys();
  show('tools', false);
  if (visible('keys')) hideKeys();
  if (!imeOpen) release();
  android.ime(!imeOpen);
});
on('shortcuts', openKeys);
on('hideKeys', hideKeys);
function textInput() {
  const field = $('ime');
  if (field.value) send({ t: 'text', text: field.value });
  field.value = '';
  field.blur();
  capture();
}
on('sendText', textInput);
$('ime').onkeydown = (e) => {
  if (e.key === 'Enter' && !e.isComposing) textInput();
};
on('holdKeys', () => {
  if (latching) release();
  else {
    latching = true;
    mark('holdKeys', true);
  }
});
on('releaseKeys', release);
function playable(b, group, source, latch = false) {
  const set = (down) => {
    const order = down ? group : [...group].reverse();
    for (const code of order)
      receiveKey(keyboard.hardware(source, code, code, down ? 'down' : 'up'), names[code]);
    liveDeck.paint(router.targets);
  };
  b.onpointerdown = (e) => {
    e.preventDefault();
    $('ime').blur();
    b.setPointerCapture(e.pointerId);
    set(!(latch && latching && router.sources.has(source + ':' + group[0])));
  };
  b.onpointerup = () => {
    if (!latch || !latching) set(false);
  };
  b.onpointercancel = () => set(false);
  b.oncontextmenu = (e) => e.preventDefault();
  b.onclick = (e) => {
    if (!e.detail) {
      set(true);
      set(false);
    }
  };
}
const liveDeck = new KeyDeck($('liveDeck'), keyboard, (b, code) => playable(b, [code], 'screen', true));
function combos() {
  const box = $('combos');
  box.replaceChildren();
  shortcuts.forEach((group, i) => {
    const item = node('div', null, 'binding');
    const play = node('button', group.map((n) => names[n]).join(' + '));
    playable(play, group, 'combo' + i);
    const remove = button(
      '',
      () => {
        release();
        shortcuts.splice(i, 1);
        store('combos', shortcuts);
        combos();
      },
      'close',
    );
    remove.ariaLabel = '删除组合键';
    item.append(play, remove);
    box.append(item);
  });
  show('combos', shortcuts.length > 0);
}
combos();
on('custom', () => mapping('combo'));
const clamp = (v, min = 0) => Math.min(1, Math.max(min, v));
function move(x, y) {
  pos = [clamp(x), clamp(y)];
  lastMove = performance.now();
  pointer();
  send({ t: 'move', x: pos[0], y: pos[1] });
}
function moveBy(dx, dy) {
  if (!Number.isFinite(dx) || !Number.isFinite(dy) || !(dx || dy)) return;
  if (mode === 'relative') {
    send({ t: 'relative', dx: clamp(dx, -1), dy: clamp(dy, -1) });
  } else move(pos[0] + dx, pos[1] + dy);
}
const btn = (n, down) => send({ t: 'button', n, down }),
  tap = (n) => {
    btn(n, true);
    btn(n, false);
  };
const wheel = (delta, horizontal = false) => {
  if (!remotePointer()) return;
  lastMove = performance.now();
  send({ t: 'wheel', delta, horizontal });
};
let gesture = null,
  lastTap = null;
const touches = new Map();
const distance = (a, b) => Math.hypot(a.x - b.x, a.y - b.y);
function pair() {
  const [a, b] = [...touches.values()];
  return { x: (a.x + b.x) / 2, y: (a.y + b.y) / 2, d: distance(a, b) };
}
function range(p) {
  return p.every((v) => v >= 0 && v <= 1);
}
const mouse = new MouseState(btn, wheel);
function remotePointer() {
  return video && !question.open && !mapper.open && !document.hidden;
}
function pointerArea() {
  if (!android) return;
  if (!remotePointer()) return android.pointerArea('');
  const rects = all('#session .hud, #session .panel')
    .filter((el) => !el.hidden)
    .map((el) => {
      const r = el.getBoundingClientRect();
      return [r.left / innerWidth, r.top / innerHeight, r.right / innerWidth, r.bottom / innerHeight];
    });
  android.pointerArea(JSON.stringify(rects));
}
if (android) {
  const bounds = new ResizeObserver(pointerArea);
  for (const el of all('#stage, #session .hud, #session .panel')) bounds.observe(el);
  $('session').addEventListener('animationend', pointerArea);
}
function pointMouse(x, y, buttons, mx, my) {
  if (!geo || !remotePointer()) return;
  const q = geo.point(x, y);
  if (mode !== 'relative' && !range(q) && !mouse.buttons) return;
  if (visible('tools') && buttons) show('tools', false);
  if (mode === 'relative') {
    if (mx || my) moveBy(...geo.point(mx, my, true));
    else if (mouse.point.length && mouse.buttons === buttons) moveBy(q[0] - mouse.point[0], q[1] - mouse.point[1]);
  } else if (!mouse.same(q) || buttons !== mouse.buttons) move(...q);
  mouse.update(q, buttons, 0, 0);
}
window.nativePointer = (x, y, buttons, mx = 0, my = 0) =>
  pointMouse(x * innerWidth, y * innerHeight, buttons, mx * innerWidth, my * innerHeight);
window.nativeWheel = (v, h) => {
  if (remotePointer()) mouse.scroll(v, h);
};
window.nativeContact = (a, id, x, y) => {
  if (!remotePointer()) return;
  const event = {
    pointerId: 'pad' + id,
    pointerType: 'pad',
    clientX: x / devicePixelRatio,
    clientY: y / devicePixelRatio,
    preventDefault() {},
  };
  if (a === 0 || a === 5) stage.onpointerdown(event);
  else if (a === 1 || a === 6) stage.onpointerup(event);
  else if (a === 2) stage.onpointermove(event);
  else release();
};
stage.oncontextmenu = (e) => e.preventDefault();
stage.onpointerdown = (e) => {
  e.preventDefault();
  $('ime').blur();
  if (!geo || !remotePointer()) return;
  if (visible('tools')) {
    show('tools', false);
    return;
  }
  if (e.pointerType !== 'pad') stage.setPointerCapture(e.pointerId);
  const p = { x: e.clientX, y: e.clientY },
    remote = geo.point(p.x, p.y);
  if (e.pointerType === 'mouse') {
    pointMouse(p.x, p.y, e.buttons);
    return;
  }
  touches.set(e.pointerId, p);
  const indirect = e.pointerType === 'pad' || mode !== 'touch';
  if (touches.size === 1) {
    const at = performance.now();
    const doubleTap = !indirect && lastTap && at - lastTap.at < 330 && distance(lastTap.p, p) < 23;
    gesture = { start: p, last: p, at, remote, indirect, doubleTap };
    lastTap = null;
  }
  if (touches.size === 2) {
    if (gesture?.drag) btn(0, false);
    gesture = {
      two: true,
      indirect,
      origin: pair(),
      last: pair(),
      scale: zoom,
      at: performance.now(),
    };
  }
};
stage.onpointermove = (e) => {
  if (!geo || !remotePointer()) return;
  const p = { x: e.clientX, y: e.clientY };
  if (e.pointerType === 'mouse') {
    pointMouse(p.x, p.y, e.buttons, e.movementX, e.movementY);
    return;
  }
  const g = gesture;
  if (!g || !touches.has(e.pointerId)) return;
  touches.set(e.pointerId, p);
  if (g.two) {
    if (touches.size !== 2) return;
    const q = pair();
    if (!g.action) {
      if (e.pointerType !== 'pad' && Math.abs(q.d - g.origin.d) > Math.max(13, 2.1 * distance(g.origin, q)))
        g.action = 'zoom';
      else if (distance(g.origin, q) > 10) g.action = 'scroll';
    }
    if (g.action === 'zoom') {
      zoom = Math.max(1, Math.min(5, (g.scale * q.d) / Math.max(1, g.origin.d)));
      layout();
    } else if (g.action === 'scroll') {
      mouse.scrollByPixels(q.y - g.last.y, q.x - g.last.x);
    }
    if (g.action) g.last = q;
    return;
  }
  if (!g.moved && distance(p, g.start) < 6) return;
  if (!g.moved && ((g.indirect && performance.now() - g.at > 430) || (g.doubleTap && range(g.remote)))) {
    if (!g.indirect) move(...g.remote);
    btn(0, true);
    g.drag = true;
  }
  if (!g.moved && !g.indirect && !g.drag && range(g.remote) && fit && zoom === 1) {
    g.scrolling = true;
  }
  g.moved = true;
  const x = p.x - g.last.x,
    y = p.y - g.last.y;
  if (g.indirect) {
    moveBy(...geo.point(x, y, true));
  } else if (g.drag) move(...geo.point(p.x, p.y));
  else if (g.scrolling) mouse.scrollByPixels(y);
  else {
    dx += x;
    dy += y;
    layout();
  }
  g.last = p;
};
stage.onpointerup = (e) => {
  if (!remotePointer()) return;
  if (e.pointerType === 'mouse') {
    pointMouse(e.clientX, e.clientY, e.buttons);
    return;
  }
  const g = gesture;
  touches.delete(e.pointerId);
  if (!g) return;
  if (g.two) {
    if (!touches.size) {
      if (!g.action && performance.now() - g.at < 400) {
        if (!g.indirect) move(...geo.point(g.origin.x, g.origin.y));
        tap(2);
      }
      gesture = null;
    }
    return;
  }
  if (g.drag) btn(0, false);
  else if (!g.moved && (g.indirect || range(g.remote))) {
    if (!g.indirect) move(...g.remote);
    const held = performance.now() - g.at > 430;
    if (!g.indirect && !held) lastTap = { at: performance.now(), p: g.start };
    tap(held ? 2 : 0);
  }
  gesture = null;
};
stage.onpointercancel = release;
stage.onwheel = (e) => {
  e.preventDefault();
  const unit = e.deltaMode === 0 ? 100 : e.deltaMode === 1 ? 3 : 1;
  mouse.scroll(-e.deltaY / unit, e.deltaX / unit);
};
all('[data-btn]').forEach((b) => {
  b.onpointerdown = (e) => {
    b.setPointerCapture(e.pointerId);
    btn(Number(b.dataset.btn), true);
  };
  b.onpointerup = b.onpointercancel = () => btn(Number(b.dataset.btn), false);
});
let scrollStart;
$('wheel').onpointerdown = (e) => {
  e.target.setPointerCapture(e.pointerId);
  scrollStart = e.clientY;
};
$('wheel').onpointermove = (e) => {
  if (e.buttons && e.target.hasPointerCapture(e.pointerId)) {
    mouse.scrollByPixels(e.clientY - scrollStart);
    scrollStart = e.clientY;
  }
};
$('wheel').onwheel = stage.onwheel;
