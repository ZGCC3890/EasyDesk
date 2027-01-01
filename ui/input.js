'use strict';
// The catalog is shared with the Windows and X11 injection backends.
class KeyboardLayout {
  constructor(records) {
    this.keys = new Map(records.map((k) => [k.id, k]));
    this.web = new Map(records.map((k) => [k.web, k.id]));
    this.positions = new Map();
    this.physicalAliases = new Map();
    for (const k of records) {
      if (k.overlay) this.positions.set(k.id, { overlay: k.overlay, code: k.id });
      for (const pos of k.extraPositions || []) this.positions.set(pos.scan, { overlay: pos.overlay, code: k.id });
      for (const id of k.physicalAliases || []) this.physicalAliases.set(id, k.id);
    }
    this.android = new Map(records.filter((k) => k.android !== null).map((k) => [k.android, k.id]));
  }
  hardware(source, identity, code, phase) {
    return { id: source + ':' + identity, code, phase };
  }
  byLabel(label) {
    if (!label || !/^[a-z0-9]$/i.test(label)) return undefined;
    return this.web.get((/[0-9]/.test(label) ? 'Digit' : 'Key') + label.toUpperCase());
  }
  overlay(scan, key) {
    const name = this.positions.get(Number(scan))?.overlay;
    return !!name && this.android.get(Number(key)) === this.web.get(name);
  }
  fromAndroid(device, scan, key, phase, display) {
    scan = Number(scan);
    key = Number(key);
    // Android maps vendor scan codes through the active device key layout.
    // A scan identifies a binding, not necessarily the intended output key.
    // A layout substitution has to match both the physical slot and its declared F key.
    const mapped = this.overlay(scan, key)
      ? this.positions.get(scan).code
      : (this.android.get(key) ?? (scan ? this.physicalAliases.get(key) : undefined) ?? this.byLabel(display));
    const code = mapped ?? (key === 0 && this.keys.has(scan) ? scan : undefined);
    if (!scan && !key) return null;
    return this.hardware('android:' + device, scan ? 's' + scan : 'k' + key, code, phase);
  }
  fromWeb(e) {
    const phase = e.type === 'keyup' ? 'up' : e.repeat ? 'repeat' : 'down';
    const supplied = e.code && e.code !== 'Unidentified' ? e.code : null;
    const code = this.web.get(supplied) ?? this.web.get(e.key) ?? this.byLabel(e.key);
    const identity =
      supplied ||
      this.keys.get(code)?.web ||
      (e.keyCode && e.keyCode !== 229 ? 'vk' + e.keyCode + '-' + e.location : null);
    return identity ? this.hardware('web', identity, code, phase) : null;
  }
}

class KeyRouter {
  constructor(layout, emit, bindings = {}) {
    this.layout = layout;
    this.emit = emit;
    this.bindings = bindings;
    this.sources = new Map();
    this.targets = new Map();
  }
  event({ id, code, phase }) {
    const active = this.sources.get(id);
    if (phase === 'down') {
      if (active !== undefined) return true;
      const n = this.bindings[id] ?? code;
      if (!this.layout.keys.has(n)) return false;
      this.sources.set(id, n);
      const count = this.targets.get(n) || 0;
      this.targets.set(n, count + 1);
      if (!count) this.emit({ t: 'key', n, phase });
      return true;
    }
    if (active === undefined) return false;
    if (phase === 'repeat') {
      this.emit({ t: 'key', n: active, phase });
      return true;
    }
    if (phase !== 'up') return false;
    this.sources.delete(id);
    const count = this.targets.get(active) - 1;
    if (count) this.targets.set(active, count);
    else {
      this.targets.delete(active);
      this.emit({ t: 'key', n: active, phase });
    }
    return true;
  }
  reset() {
    for (const id of [...this.sources.keys()].reverse()) this.event({ id, phase: 'up' });
    this.emit({ t: 'release' });
  }
  combo(list) {
    const events = list.map((code, i) => this.layout.hardware('combo', i, code, 'down'));
    for (const e of events) this.event(e);
    for (const e of events.reverse()) this.event({ ...e, phase: 'up' });
  }
}

function geometry(w, h, vw, vh, r, fit, z, dx, dy) {
  const rw = r % 2 ? h : w,
    rh = r % 2 ? w : h;
  const scale = (fit ? Math.min(vw / rw, vh / rh) : 1) * z,
    rad = (r * Math.PI) / 2;
  const c = Math.round(Math.cos(rad)),
    s = Math.round(Math.sin(rad));
  const limit = (v, n) => Math.max(-n, Math.min(n, v));
  dx = limit(dx, Math.max(0, (rw * scale - vw) / 2));
  dy = limit(dy, Math.max(0, (rh * scale - vh) / 2));
  return {
    scale,
    dx,
    dy,
    point(x, y, relative = false) {
      if (!relative) {
        x -= vw / 2 + dx;
        y -= vh / 2 + dy;
      }
      return [
        (relative ? 0 : 0.5) + (c * x + s * y) / (scale * w),
        (relative ? 0 : 0.5) + (c * y - s * x) / (scale * h),
      ];
    },
  };
}
class MouseState {
  constructor(button, scroll) {
    this.button = button;
    this.wheel = scroll;
    this.reset();
  }
  reset() {
    this.buttons = 0;
    this.point = [];
  }
  same(point) {
    return point[0] === this.point[0] && point[1] === this.point[1];
  }
  update(point, buttons, v, h) {
    this.point = point;
    const change = this.buttons ^ buttons;
    this.buttons = buttons;
    // Android and PointerEvent use the same button mask but different bit and button indices.
    [1, 4, 2].forEach((mask, i) => {
      if (change & mask) this.button(i, !!(buttons & mask));
    });
    this.scroll(v, h);
  }
  scrollByPixels(dy, dx = 0) {
    const step = 32;
    this.scroll(dy / step, -dx / step);
  }
  scroll(v, h) {
    if (Number.isFinite(v) && v) this.wheel(v, false);
    if (Number.isFinite(h) && h) this.wheel(h, true);
  }
}
if (typeof module !== 'undefined') module.exports = { KeyRouter, KeyboardLayout, geometry, MouseState };
