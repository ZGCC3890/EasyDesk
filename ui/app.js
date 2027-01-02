'use strict';
const $ = (id) => document.getElementById(id),
  all = (q) => Array.from(document.querySelectorAll(q));
const icons = {
  settings: 'M9 3h6l.5 2.5 2 1.2 2.5-.8 2.5 4.4-2 1.7v2l2 1.7-2.5 4.4-2.5-.8-2 1.2L15 23H9l-.5-2.5-2-1.2-2.5.8-2.5-4.4 2-1.7v-2l-2-1.7L4 5.9l2.5.8 2-1.2z M15.6 13a3.6 3.6 0 1 1-7.2 0 3.6 3.6 0 0 1 7.2 0',
  bookmark: 'M6 4a1.5 1.5 0 0 1 1.5-1.5h9A1.5 1.5 0 0 1 18 4v17l-6-4-6 4z',
  tune: 'M3 7h4m4 0h10M3 17h10m4 0h4M11 7a2 2 0 1 1-4 0 2 2 0 0 1 4 0m6 10a2 2 0 1 1-4 0 2 2 0 0 1 4 0',
  eye: 'M2 12Q12-3 22 12 12 27 2 12ZM15 12a3 3 0 1 1-6 0 3 3 0 0 1 6 0',
  eyeOff: 'M3 3l18 18M9 5a11 11 0 0 1 13 7l-2 3M6 6l-4 6q6 10 15 6m-7-8a3 3 0 0 0 4 4',
  copy: 'M10 8h9q2 0 2 2v9q0 2-2 2h-9q-2 0-2-2v-9q0-2 2-2ZM15 5q0-2-2-2H5q-2 0-2 2v8q0 2 2 2',
  activity: 'M2 12h5l3-9 4 18 3-9h5',
  motion: 'M3 7h4m-6 5h6m-4 5h4M10 4l12 8-12 8z',
  image: 'M5 3h14q2 0 2 2v14q0 2-2 2H5q-2 0-2-2V5q0-2 2-2Zm-2 14 5-5 4 4 5-6 4 5M10 8a1.5 1.5 0 1 1-3 0 1.5 1.5 0 1 1 3 0',
  transfer: 'M4 8h16l-4-4M20 16H4l4 4',
  upload: 'M4 12h16m-6-6 6 6-6 6',
  download: 'M20 12H4m6-6-6 6 6 6',
  arrows: 'M3 18l7-7 4 4 7-9M15 6h6v6',
  local: 'M4 5h16v11H4ZM2 19h20',
  exit: 'M10 4H5a2 2 0 0 0-2 2v12a2 2 0 0 0 2 2h5m5-13 5 5-5 5m5-5H9',
  pencil: 'M15 5l4 4M4 16L17 3a2 2 0 0 1 3 3L7 19l-4 1z',
  computer: 'M3 18h18l-2-3H5zM5 15V5h14v10',
  key: 'M13 10a5 5 0 1 0-3 4l3 3h3v3h4v-3l-7-7zM7 8h.5',
  connect: 'M10 9l3-3a4 4 0 1 1 6 6l-3 3m-2 0-3 3a4 4 0 1 1-6-6l3-3m1 6 6-6',
  shield: 'M12 2 4 5v6q0 7 8 11 8-4 8-11V5z M8.5 12l2.5 2.5 5-5',
  power: 'M12 2v10M6 5.5a9 9 0 1 0 12 0',
  plus: 'M12 5v14M5 12h14',
  close: 'm6 6 12 12M18 6 6 18',
  screen: 'M4 4h16q2 0 2 2v10H2V6q0-2 2-2ZM12 16v4m-5 0h10',
  folder: 'M2 6q0-2 2-2h5l3 3h8q2 0 2 2v10H2ZM2 10h20',
  chord: 'M9 9H6a3 3 0 1 1 3-3v12a3 3 0 1 1-3-3h12a3 3 0 1 1-3 3V6a3 3 0 1 1 3 3Z',
  keyboard: 'M2 5h20v14H2ZM6 9h.1M10 9h.1M14 9h.1M18 9h.1M6 12h.1M10 12h.1M14 12h.1M18 12h.1M8 15h8',
  menu: 'M4 6h16M4 12h16M4 18h16',
  sound: 'M3 9h4l5-5v16l-5-5H3ZM16 8q4 4 0 8M19 5q7 7 0 14',
  rotate: 'M21 11a9 9 0 1 0-2 7M21 4v7h-7',
  fit: 'M8 3v4H3m13-4v4h5M3 17h5v4m8 0v-4h5',
  mouse: 'M5 9a7 7 0 1 1 14 0v6a7 7 0 1 1-14 0ZM12 6v4',
  moon: 'M21 14A9 9 0 0 1 10 3a9 9 0 1 0 11 11Z',
  swap: 'M3 7h18l-4-4M21 17H3l4 4',
  up: 'M12 20V4l-7 7m7-7 7 7',
  file: 'M5 2h9l5 5v15H5ZM14 2v6h5',
};
function icon(el, name) {
  const ns = 'http://www.w3.org/2000/svg',
    svg = document.createElementNS(ns, 'svg'),
    path = document.createElementNS(ns, 'path');
  svg.setAttribute('viewBox', '0 0 24 24');
  svg.setAttribute('fill', 'none');
  svg.setAttribute('stroke', 'currentColor');
  svg.setAttribute('stroke-width', '1.7');
  svg.setAttribute('aria-hidden', 'true');
  svg.setAttribute('stroke-linecap', 'round');
  svg.setAttribute('stroke-linejoin', 'round');
  path.setAttribute('d', icons[name]);
  svg.append(path);
  el.prepend(svg);
}
all('[data-i]').forEach((el) => icon(el, el.dataset.i));
const txt = (id, s) => ($(id).textContent = s),
  show = (id, v = true) => ($(id).hidden = !v),
  visible = (id) => !$(id).hidden;
function node(tag, text, cls) {
  const el = document.createElement(tag);
  if (text != null) el.textContent = text;
  if (cls) el.className = cls;
  return el;
}
function button(s, cb, i) {
  const el = node('button', s);
  el.onclick = cb;
  if (i) icon(el, i);
  return el;
}
const on = (id, cb) => ($(id).onclick = cb),
  mark = (id, yes) => $(id).classList.toggle('on', yes);
const android = window.EasyNative,
  enc = new TextEncoder(),
  dec = new TextDecoder();
const pref = (key, initial) => JSON.parse(localStorage.getItem(key) || 'null') ?? initial,
  store = (key, value) => localStorage.setItem(key, JSON.stringify(value));
const question = $('question');
function ask(title, description, action, initial = null) {
  if (question.open) return Promise.resolve(null);
  txt('questionTitle', title);
  txt('questionText', description);
  txt('decide', action);
  const field = $('questionField');
  field.hidden = initial === null;
  field.value = initial ?? '';
  question.returnValue = '';
  return new Promise((resolve) => {
    question.onclose = () => {
      const answer = question.returnValue === 'yes' ? (field.hidden ? true : field.value.trim()) : null;
      capture();
      resolve(answer);
    };
    question.showModal();
    capture();
    (field.hidden ? $('dismiss') : field).focus();
  });
}
on('dismiss', () => question.close('cancel'));
let timer;
function toast(s) {
  // A modal dialog renders above the page, including the normal toast layer.
  const dialog = document.querySelector('dialog[open]:focus-within') || document.querySelector('dialog[open]');
  (dialog || document.body).append($('toast'));
  txt('toast', s);
  show('toast');
  clearTimeout(timer);
  timer = setTimeout(() => show('toast', false), 3400);
}
const token = location.hash.slice(1) || sessionStorage.getItem('dashboard');
if (token) sessionStorage.setItem('dashboard', token);
if (token) history.replaceState(null, '', '/');
async function local(op, params = {}) {
  const r = await fetch('/local', {
    method: 'POST',
    headers: { 'X-Session': token },
    body: JSON.stringify({ op, ...params }),
  });
  if (!r.ok) throw Error('请重新打开 EasyDesk');
  const state = await r.json();
  if (state.error) throw Error(state.error);
  return state;
}
let state = {};
async function refresh(op = 'status', params) {
  try {
    state = await local(op, params);
    show('host');
    txt('hostRole', state.elevated ? '本机设备 · 管理员' : '本机设备');
    txt('hostname', state.name);
    txt('edition', state.platform + '  ·  ' + state.version);
    txt('appVersion', 'EasyDesk ' + state.version);
    $('state').classList.toggle('online', state.status === '在线待机' || state.connected);
    show('stop', !!state.connected);
    txt('state', state.status);
    show('request', !!state.pending && !state.elevated);
    show('adminNotice', !!state.elevated);
    if (state.elevated) {
      txt('adminNotice', state.adminDevice
        ? '已信任设备 ' + state.adminDevice + '，可直接控制管理员桌面。关闭无人值守即可撤销。'
        : state.enrolling ? '请用要信任的设备连接，核对校验码后在本机选择「信任此设备并连接」。'
          : '首次连接时可在本机信任设备。仅受信设备能无人值守连接管理员桌面。');
    }
    all('[data-pref]').forEach((x) => {
      x.closest('label').hidden = !!state.elevated && !['enabled', 'unattended'].includes(x.dataset.pref);
      if (!x.disabled) x.checked = state[x.dataset.pref];
    });
  } catch (e) {
    txt('state', e.message);
    if (op !== 'status') toast(e.message);
  }
}
if (token) {
  document.documentElement.classList.add('desktopApp');
  show('edition');
  show('railFooter');
  refresh();
  setInterval(() => refresh(), 1900);
  all('[data-pref]').forEach(
    (x) =>
      (x.onchange = async () => {
        const enabled = x.checked;
        if (
          enabled && !state.elevated &&
          ['power', 'unattended', 'privacy'].includes(x.dataset.pref) &&
          !(await ask(
            '确认更改权限',
            '开启后，持有配对码的设备可以' +
              ({power:'关机或重启本机。', unattended:'无需本机确认直接连接并访问当前用户的文件。',
                privacy:'在远程会话中让本机屏幕变黑。'})[x.dataset.pref] +
              '确认开启？',
            '开启',
          ))
        ) {
          x.checked = false;
          return;
        }
        if ((state.connected || state.pending) && !(await ask('更改权限？','保存会断开当前来访连接。','保存并断开'))) {
          x.checked = state[x.dataset.pref];
          return;
        }
        x.disabled = true;
        try { await refresh('set', { key: x.dataset.pref, value: enabled }); }
        finally { x.disabled = false; x.checked = state[x.dataset.pref]; }
      }),
  );
  let hideTimer;
  function codeVisibility(visible) {
    const button = $('reveal');
    button.title = visible ? '隐藏配对码' : '显示配对码';
    button.setAttribute('aria-label', button.title);
    button.querySelector('path').setAttribute('d', visible ? icons.eyeOff : icons.eye);
    show('copy', visible);
  }
  const hide = () => {
    txt('code', '•••• •••• ••••');
    codeVisibility(false);
  };
  on('reveal', async () => {
    if (visible('copy')) return hide();
    txt('code', (await local('code')).code);
    codeVisibility(true);
    clearTimeout(hideTimer);
    hideTimer = setTimeout(hide, 30000);
  });
  on('copy', async () => {
    try {
      await navigator.clipboard.writeText($('code').textContent);
      toast('已复制配对码');
    } catch { toast('无法写入剪贴板'); }
  });
  on('accept', () => refresh('allow'));
  on('deny', () => refresh('disconnect'));
  on('stop', () => refresh('disconnect'));
  on('quit', async () => {
    await local('quit');
    window.close();
    document.body.replaceChildren(node('p', 'EasyDesk 已退出'));
  });
}
let devices = pref('devices', []),
  selected = 0;
function save() {
  if (!token) store('devices', devices.filter((d) => d.remember));
  draw();
}
function draw() {
  const list = $('devices');
  list.replaceChildren();
  txt('deviceCount', devices.length);
  if (!devices.length) list.append(node('p', '暂无设备'));
  devices.forEach((d, i) => {
    const line = node('div', null, 'row' + (i === selected ? ' active' : ''));
    const open = button(
      '',
      () => {
        selected = i;
        draw();
        const hero = document.querySelector('.hero');
        hero.classList.remove('swap');
        requestAnimationFrame(() => requestAnimationFrame(() => hero.classList.add('swap')));
      },
      'screen',
    );
    const badge = node('span', null, 'deviceIcon');
    badge.append(open.firstElementChild);
    open.append(badge, node('span', d.name, 'deviceName'));
    open.title = d.name;
    open.setAttribute('aria-pressed', String(i === selected));
    const del = button(
      '',
      async () => {
        if (await ask('移除设备', '从本机移除「' + d.name + '」的连接信息。', '移除')) {
          if (token && d.remember) {
            try {
              await local('forget', { code: d.code });
            } catch (err) {
              return toast(err.message);
            }
          }
          devices.splice(i, 1);
          selected = 0;
          save();
        }
      },
      'close',
    );
    del.className = 'remove';
    del.title = '移除设备';
    del.setAttribute('aria-label', '移除设备 ' + d.name);
    line.append(open, del);
    list.append(line);
  });
  const device = devices[selected];
  pairing(!device);
  show('heading', !!device);
  show('remoteTitle', !!device);
  show('rename', !!device);
  txt('savedState', device?.remember ? '已保存设备' : '临时设备');
  $('heading').title = device?.name || '';
  show('actions', !!device);
  show('quick', !!device && !token);
  txt('heading', device?.name || '');
}
async function loadDevices() {
  if (token) {
    try {
      const saved = (await local('devices')).devices;
      for (const item of devices) {
        if (item.remember && !saved.some((d) => d.code === item.code)) {
          await local('remember', { name: item.name, code: item.code });
          saved.push(item);
        }
      }
      devices = saved;
      localStorage.removeItem('devices');
    } catch (err) {
      toast(err.message);
    }
  }
  draw();
}
loadDevices();
function pairing(active) {
  document.querySelector('.hero').hidden = active;
  show('pair', active);
  show('add', !active);
  show('cancelAdd', active && !!devices[selected]);
  $('pair').reset();
}
on('add', () => {
  pairing(true);
  $('alias').focus();
  $('pair').scrollIntoView({ block: 'nearest' });
});
on('cancelAdd', () => pairing(false));
function decodeCode(code) {
  if (!/^[\w-]{22}$/.test(code)) throw Error('配对码应为 22 位');
  const bin = atob(code.replace(/-/g, '+').replace(/_/g, '/') + '==');
  if (!'AQgw'.includes(code.at(-1))) throw Error('配对码无效');
  return Uint8Array.from(bin, (c) => c.charCodeAt(0));
}
$('pair').onsubmit = async (e) => {
  e.preventDefault();
  const code = $('secret').value.trim(),
    name = $('alias').value.trim();
  try {
    decodeCode(code);
  } catch (e) {
    return toast(e.message);
  }
  if (!name) return;
  const remember = $('remember').checked;
  if (token) {
    try {
      if (remember) await local('remember', { name, code });
      else if (devices.some((d) => d.code === code && d.remember)) await local('forget', { code });
    } catch (err) {
      return toast(err.message);
    }
  }
  devices = devices.filter((x) => x.code !== code);
  devices.unshift({ name, code, remember });
  selected = 0;
  save();
};
const join = (a, b) => {
  const r = new Uint8Array(a.length + b.length);
  r.set(a);
  r.set(b, a.length);
  return r;
};
const hash = async (a) => new Uint8Array(await crypto.subtle.digest('SHA-256', a));
function nonce(n) {
  const iv = new Uint8Array(12);
  new DataView(iv.buffer).setUint32(8, n);
  return { name: 'AES-GCM', iv };
}
class Link {
  constructor(device, files) {
    this.code = decodeCode(device.code);
    this.files = files;
    this.i = this.j = 0;
    this.out = this.incoming = Promise.resolve();
    this.cancelDial = dialRelay(currentRelay(), ws => this.open(ws), reason => this.fail(reason),
      () => txt('phase', '正在重试中继连接'));
    this.timeout = setTimeout(() => this.fail('连接超时'), 45000);
  }
  open(ws) {
    txt('phase', '正在验证设备');
    this.ws = ws;
    const joinRelay = async () => {
      const route = await hash(await hash(join(enc.encode('EasyDesk-publish'), this.code)));
      if (ws.readyState !== 1) return;
      this.hostId = Array.from(route, (x) => x.toString(16).padStart(2, '0')).join('');
      ws.send('join ' + this.hostId);
      this.random = crypto.getRandomValues(new Uint8Array(32));
      ws.send(this.random);
    };
    joinRelay().catch(() => this.fail('连接失败'));
    ws.onmessage = (e) => {
      if (typeof e.data === 'string' && /^probe [0-9]{1,6}$/.test(e.data)) {
        if (this.probed && this === link) {
          const controller = Math.round(performance.now() - this.probed),
            host = Number(e.data.slice(6));
          txt(
            'linkInfo',
            (this.path?.active ? '备用路径 · ' : '') +
              '本机 ⇄ 中继 ' +
              controller +
              ' ms · 中继 ⇄ 电脑 ' +
              (host ? host + ' ms' : this.pathMeasured ? '<1 ms' : '测量中'),
          );
          this.pathMeasured = true;
          this.probed = 0;
        }
        return;
      }
      this.incoming = this.incoming.then(() => this.receive(e.data)).catch(() => this.fail('会话校验失败'));
    };
    ws.onclose = (e) => {
      this.incoming.finally(() =>
        this.fail(
          { 4004: '设备离线或配对码错误', 4009: '设备正在使用', 4003: '中继拒绝连接' }[e.code] ||
            '连接已断开',
        ),
      );
    };
  }
  fail(message) {
    if (link === this) {
      end();
      toast(message);
    }
  }
  async receive(buffer) {
    if (this !== link) return;
    if (!this.rx) {
      if (buffer.byteLength !== 32) throw Error();
      this.binding = join(new Uint8Array(buffer), this.random);
      const seed = await crypto.subtle.importKey('raw', this.code, 'HKDF', false, ['deriveBits']);
      const keys = await crypto.subtle.deriveBits(
        {
          name: 'HKDF',
          salt: this.binding,
          hash: 'SHA-256',
          info: enc.encode('EasyDesk/1'),
        },
        seed,
        512,
      );
      this.tx = await crypto.subtle.importKey('raw', keys.slice(32), 'AES-GCM', false, ['encrypt']);
      this.rx = await crypto.subtle.importKey('raw', keys.slice(0, 32), 'AES-GCM', false, ['decrypt']);
      this.send({ t: 'hello' });
      return;
    }
    const raw = new Uint8Array(await crypto.subtle.decrypt(nonce(++this.j), this.rx, buffer));
    if (this !== link) return;
    if (raw[0] === 83) return this.receiveAudio(raw);
    if (raw[0] === 77) return this.display?.buffer?.accept(raw);
    if (raw[0] === 82) return this.path?.control(JSON.parse(dec.decode(raw.subarray(1))));
    if (raw[0] === 88) return this.path.order.accept(raw);
    return this.deliver(raw);
  }
  receiveAudio(raw) {
    if (this !== link || raw[0] !== 83 || raw.length <= 5 || raw.length > 3845 || !(raw.length & 1)) return;
    const seq = new DataView(raw.buffer, raw.byteOffset).getUint32(1);
    if (seq <= (this.audioSeq || 0)) return;
    this.audioSeq = seq;
    play(raw.subarray(5));
  }
  async deliver(raw) {
    if (this !== link) return;
    if (raw[0] === 84) {
      const at = new DataView(raw.buffer, raw.byteOffset).getFloat64(1);
      this.display.consume(raw.subarray(9), at);
      return;
    }
    if (raw[0] === 72 || raw[0] === 75) {
      this.display.consume(raw);
      return;
    }
    if (raw[0] === 86 || raw[0] === 68) {
      this.display.bytes += raw.length;
      const v = new DataView(raw.buffer, raw.byteOffset),
        delta = raw[0] === 68;
      await paint(raw.subarray(delta ? 5 : 1), this, delta ? [v.getUint16(1), v.getUint16(3)] : null);
      return;
    }
    if (raw[0] === 65) {
      play(raw.subarray(1));
      return;
    }
    if (raw[0] === 67) {
      this.clips?.receive(raw);
      return;
    }
    if (raw[0] === 70) {
      await fileChunk(raw.subarray(1));
      return;
    }
    const m = JSON.parse(dec.decode(raw.subarray(1)));
    switch (m.t) {
      case 'pending':
        txt('phase', '等待被控端同意');
        if (m.verifyDevice && !this.proofSent && !this.ready) {
          if (this.files) return this.fail('管理员模式仅开放远程桌面');
          this.proofSent = true;
          try {
            const proof = await deviceProof(this.hostId, this.binding);
            if (link !== this) return;
            txt('deviceCheckCode', proof.label);
            show('deviceCheck');
            this.send(proof.message);
          } catch {
            if (link !== this) return;
            show('deviceCheckError');
            this.send({ t: 'deviceProof' });
          }
        }
        break;
      case 'ready':
        clearTimeout(this.timeout);
        if (this.files && m.files === false) return this.fail('本次连接仅允许远程桌面');
        this.ready = m;
        show('browse', m.files !== false);
        this.display = new DisplayStream(this);
        window.clipStart?.(this);
        txt('linkInfo', '');
        show('inputInfo', false);
        show('relativeMouse', m.relativeMouse === 1);
        txt('routeInfo', '加密中继');
        txt('fileRoute', '加密中继');
        const preferred = pref('route', 'auto');
        const canSwitch = !!(m.routeRetry && m.direct && window.RTCPeerConnection);
        show('routeChoice', canSwitch);
        if (canSwitch || (m.direct && window.RTCPeerConnection && preferred !== 'wss')) {
          this.delivery = Promise.resolve();
          this.path = new SessionRoutes(
            (data) => this.write(data),
            (raw) => {
              this.delivery = this.delivery.then(() => this.deliver(raw)).catch(() => this.fail('接收失败'));
            },
            (label) => {
              if (this !== link) return;
              this.clock = null;
              this.lastRouteChange = performance.now();
              this.display.routeChanged();
              txt('routeInfo', label + (this.path?.result && this.path.active ? ' · 测速 ' + this.path.result : ''));
              txt('fileRoute', label);
            },
            m, m.frames === 1 ? data => this.display.buffer?.accept(data) : null,
            m.audioLane === 1 ? data => this.receiveAudio(data) : null,
          );
          this.path.choose(preferred);
        }
        this.ping = setInterval(() => {
          if (m.feedback && this.ws.readyState === 1 && !this.probed) {
            this.probed = performance.now();
            this.ws.send('probe');
          }
          this.send({ t: 'ping', at: performance.now() });
        }, 1200);
        show('connecting', false);
        show('home', false);
        show('session');
        txt('target', m.name);
        txt('stats', '');
        $('black').setAttribute('aria-disabled', String(!m.privacy));
        txt('blackLabel', m.privacy ? '隐私黑屏' : '黑屏未授权');
        $('black').title = m.privacy ? '隐私黑屏' : '被控电脑未允许隐私黑屏';
        show('energy', m.power);
        this.files ? openFiles() : openDesktop();
        break;
      case 'clipProgress':
        this.clips?.progress(m);
        break;
      case 'clipboardReady':
      case 'clipboardError':
        this.clips?.report(m);
        break;
      case 'position':
        if (performance.now() - lastMove > Math.max(170, this.clock?.rtt || 0) && !touches.size && !mouse.buttons) {
          pos = m.p;
          pointer();
        }
        break;
      case 'videoStats':
        if (m.stream === this.display.stream)
          txt(
            'hostInfo',
            m.source +
              ' 采集 ' +
              m.captureMs +
              ' ms · ' +
              m.encoder +
              ' 编码 ' +
              m.encodeMs +
              ' ms · 整帧往返 ' +
              m.ackMs +
              ' ms' +
              (typeof m.queueMs === 'number' ? ' · 超出基线 ' + m.queueMs + ' ms' : ''),
          );
        break;
      case 'videoError':
        this.display.failed(m.stream);
        break;
      case 'pong': {
        if (m.at < this.lastRouteChange) break;
        if (video && Array.isArray(m.input) && m.input.length === 3) {
          const [keys, mouse, rejected] = m.input;
          txt('inputInfo', 'Windows 已接收 · 键盘 ' + keys + ' · 鼠标 ' + mouse + ' · 拒绝 ' + rejected);
          show('inputInfo');
        }
        const now = performance.now(),
          rtt = now - m.at;
        if (m.host && (!this.clock || rtt < this.clock.rtt || now - this.clock.at > 20000))
          this.clock = { at: now, offset: (now + m.at) / 2 - m.host, rtt };
        if (video) this.display.report(performance.now() - lastStat);
        txt(
          'stats',
          (this.display.relayVideo ? '画面中继 · ' :
            this.path?.active ? (this.path.relay ? 'UDP 中继 · ' : '直连 · ') : '中继 · ') +
            Math.round((frames * 1000) / (performance.now() - lastStat)) +
            ' fps · ' +
            Math.round(Math.max(0, rtt)) +
            ' ms',
        );
        lastStat = performance.now();
        frames = 0;
        break;
      }
      case 'privacy':
        mark('black', m.on);
        break;
      case 'audioError':
        sound(false);
        toast(m.message);
        break;
      case 'error':
        if (remoteError(m.message)) break;
        if (!this.ready) {
          this.fail(m.message);
          break;
        }
        toast(m.message);
        break;
      default:
        await fileMessage(m);
    }
  }
  send(m) {
    if (!this.tx) return;
    const data = m instanceof Uint8Array ? m : join([74], enc.encode(JSON.stringify(m)));
    if (this.path) this.path.send(data);
    else this.write(data);
  }
  write(data) {
    this.out = this.out
      .then(async () => {
        if (this.i >= 0xfffffffe) throw Error();
        const buf = await crypto.subtle.encrypt(nonce(++this.i), this.tx, data);
        if (this.ws.readyState === 1) this.ws.send(buf);
      })
      .catch(() => this.fail('发送失败'));
  }
}
let link = null,
  frames = 0,
  lastStat = 0,
  video = false,
  angle = 0,
  fit = true,
  mode = pref('mode', 'touch'),
  quality = 'detail';
let zoom = 1,
  dx = 0,
  dy = 0,
  geo,
  pos = [0.5, 0.5],
  lastMove = 0;
const send = (m) => link?.send(m);
function connect(files) {
  if (link) return;
  if (!currentRelay().prefix) {
    $('preferences').click();
    $('relayPrefix').focus();
    return;
  }
  try {
    show('deviceCheck', false);
    show('deviceCheckError', false);
    txt('phase', '正在连接中继');
    show('connecting');
    quality = pref('quality', 'detail');
    link = new Link(devices[selected], files);
    if (!files && !android) immersive();
  } catch (e) {
    show('connecting', false);
    toast(e.message);
  }
}
on('desktop', () => connect(false));
on('files', () => connect(true));
function end() {
  if (!link) return;
  if (question.open) question.close('cancel');
  clearInterval(link.ping);
  clearTimeout(link.timeout);
  window.clipEnd?.();
  link.display?.close();
  android?.ime(false);
  link.path?.close();
  link.cancelDial();
  link.ws?.close();
  link = null;
  video = false;
  resetFiles();
  sound(false);
  release();
  if ($('mapper').open) $('mapper').close();
  show('session', false);
  show('connecting', false);
  show('home');
  $('screen').width = 0;
  show('tools', false);
  show('pad', false);
  mark('mouse', false);
  show('keys', false);
  if (android) {
    android.fullscreen(false);
  }
  if (document.fullscreenElement) document.exitFullscreen();
  navigator.keyboard?.unlock?.();
}
async function disconnect() {
  const current = link;
  if (!current || question.open) return;
  release();
  if (
    (await ask(
      '断开远程连接？',
      '将结束与「' + current.ready.name + '」的会话，未完成的传输会取消。',
      '断开连接',
    )) &&
    link === current
  )
    end();
}
on('cancelConnect', end);
for (const i of ['leave', 'fileLeave']) on(i, disconnect);
function openDesktop() {
  video = true;
  document.activeElement?.blur();
  immersive();
  show('explorer', false);
  show('stage');
  mark('black', false);
  lastStat = performance.now();
  frames = angle = dx = dy = 0;
  zoom = 1;
  fit = pref('fit', true);
  mode = pref('mode', 'touch');
  show('stats', pref('showStats', true));
  updateOptions();
  link.display.start(quality);
  layout();
  window.clipUpdate?.();
  capture();
}
function openFiles() {
  release();
  video = false;
  link.display.close();
  android?.ime(false);
  android?.fullscreen(false);
  window.clipUpdate?.();
  sound(false);
  send({ t: 'video', on: false, mode: quality });
  show('stage', false);
  show('tools', false);
  show('keys', false);
  show('pad', false);
  show('explorer');
  loadFiles();
  capture();
}
on('browse', openFiles);
on('return', () => leaveFiles());
document.addEventListener('visibilitychange', () => {
  if (!document.hidden && video) link?.display?.resume();
});
for (const option of all('[data-route]')) option.onclick = () => {
  if (!link?.path || !video) return;
  link.path.choose(option.dataset.route);
  updateOptions();
};
function updateOptions() {
  for (const option of all('[data-route]')) {
    const active = option.dataset.route === (link?.path?.mode || pref('route', 'auto'));
    option.classList.toggle('on', active);
    option.setAttribute('aria-pressed', String(active));
  }
  all('[data-q]').forEach((el) => el.classList.toggle('on', el.dataset.q === quality));
  all('[data-mode]').forEach((el) => {
    el.classList.toggle('on', el.dataset.mode === mode);
    el.setAttribute('aria-pressed', String(el.dataset.mode === mode));
  });
  $('cursor').style.visibility = mode === 'relative' ? 'hidden' : '';
  mark('fit', fit);
}
all('[data-q]').forEach(
  (el) =>
    (el.onclick = () => {
      quality = el.dataset.q;
      updateOptions();
      link.display.start(quality);
    }),
);
all('[data-mode]').forEach(
  (el) =>
    (el.onclick = () => {
      if (!video || el.hidden || mode === el.dataset.mode) return;
      release();
      mode = el.dataset.mode;
      if (mode !== 'relative') {
        store('mode', mode);
        document.dispatchEvent(new Event('preferencesChanged'));
      }
      updateOptions();
    }),
);
on('toggle', () => {
  if (visible('keys')) hideKeys();
  show('tools', !visible('tools'));
});
on('collapse', () => show('tools', false));
on('mouse', () => {
  show('pad', !visible('pad'));
  mark('mouse', visible('pad'));
});
on('black', () => {
  if (!link?.ready?.privacy) return toast('请在被控电脑的 EasyDesk 首页开启「允许隐私黑屏」，再重新连接');
  send({ t: 'privacy', on: !$('black').classList.contains('on') });
});
all('[data-power]').forEach(
  (el) =>
    (el.onclick = async () => {
      const owner = link,
        action = el.dataset.power,
        name = link.ready.name;
      const actionName = action === 'off' ? '关机' : '重启';
      if (
        (await ask('确认' + actionName + '？', '「' + name + '」上未保存的工作可能丢失。', actionName)) &&
        owner === link
      )
        send({ t: 'power', action, confirm: name });
    }),
);
let audioCtx = null,
  nextTime = 0;
async function sound(enable) {
  if (enable) {
    audioCtx = new AudioContext();
    await audioCtx.resume();
    nextTime = 0;
  } else {
    audioCtx?.close();
    audioCtx = null;
  }
  mark('audio', enable);
  if (video) send({ t: 'audio', on: enable, lane: link?.ready?.audioLane });
}
on('audio', () => sound(!audioCtx));
function play(bytes) {
  const a = audioCtx;
  if (!a || !bytes.length || bytes.length % 2 || nextTime > a.currentTime + 0.12) return;
  const src = new DataView(bytes.buffer, bytes.byteOffset, bytes.length),
    buf = a.createBuffer(1, bytes.length / 2, 24000),
    out = buf.getChannelData(0);
  for (let i = 0; i < out.length; i++) out[i] = src.getInt16(i * 2, true) / 32768;
  const s = a.createBufferSource();
  s.buffer = buf;
  s.connect(a.destination);
  if (nextTime < a.currentTime) nextTime = a.currentTime + 0.035;
  s.start(nextTime);
  nextTime += buf.duration;
}
const canvas = $('screen'),
  ctx = canvas.getContext('2d', { alpha: false, desynchronized: true }),
  stage = $('stage');
let paintNum = 0,
  shown = 0;
async function paint(data, owner, offset) {
  const number = ++paintNum;
  try {
    const image = await createImageBitmap(new Blob([data], { type: 'image/jpeg' }));
    try {
      if (number <= shown || owner !== link || !video) return;
      shown = number;
      if (!offset && (canvas.width !== image.width || canvas.height !== image.height)) {
        canvas.width = image.width;
        canvas.height = image.height;
      }
      if (!offset) layout();
      ctx.drawImage(image, offset?.[0] || 0, offset?.[1] || 0);
      frames++;
    } finally {
      image.close();
    }
  } catch {
    toast('画面解码失败');
  } finally {
    if (owner === link) send({ t: 'frame' });
  }
}
function pointer() {
  const p = $('cursor');
  p.style.left = pos[0] * 100 + '%';
  p.style.top = pos[1] * 100 + '%';
  p.style.transform = 'scale(' + 1 / (geo?.scale || 1) + ')';
}
window.nativeVideoFrame = (token, stamp, rendered) => link?.display?.nativeFrame(token, stamp, rendered);
function layout() {
  const w = canvas.width,
    h = canvas.height,
    vw = stage.clientWidth,
    vh = stage.clientHeight;
  if (!video || !w || !vw) return;
  geo = geometry(w, h, vw, vh, angle, fit, zoom, dx, dy);
  dx = geo.dx;
  dy = geo.dy;
  Object.assign($('plane').style, {
    width: w + 'px',
    height: h + 'px',
    left: (vw - w) / 2 + 'px',
    top: (vh - h) / 2 + 'px',
    transform: 'translate(' + dx + 'px,' + dy + 'px) rotate(' + angle * 90 + 'deg) scale(' + geo.scale + ')',
  });
  if (link?.display?.surface) {
    const r = canvas.getBoundingClientRect();
    android.videoRect(link.display.surface, r.left / innerWidth, r.top / innerHeight, r.width / innerWidth, r.height / innerHeight);
  }
  pointer();
}
new ResizeObserver(layout).observe(stage);
window.addEventListener('resize', layout);
on('rotate', () => {
  angle = (angle + 1) % 4;
  if (link?.display?.surface) link.display.start(quality);
  layout();
});
on('fit', () => {
  fit = !fit || zoom !== 1;
  zoom = 1;
  dx = dy = 0;
  updateOptions();
  layout();
});
async function immersive() {
  if (android) return android.fullscreen(true);
  try {
    if (!document.fullscreenElement) await document.documentElement.requestFullscreen();
    if (video && document.fullscreenElement) await navigator.keyboard?.lock?.();
  } catch {
    // Desktop browsers require user activation for fullscreen and keyboard locking.
  }
}
