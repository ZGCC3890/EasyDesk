'use strict';
/* Shared physical geometry, expressed in key units. Zero is a spacer. */
const boards = [
  [
    '主键区',
    [
      [[1, 1.25], [0, 0.75], 59, 60, 61, 62, [0, 0.5], 63, 64, 65, 66, [0, 0.5], 67, 68, 87, 88],
      [41, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, [14, 2]],
      [[15, 1.5], 16, 17, 18, 19, 20, 21, 22, 23, 24, 25, 26, 27, [43, 1.5]],
      [[58, 1.8], 30, 31, 32, 33, 34, 35, 36, 37, 38, 39, 40, [28, 2.2]],
      [[42, 2.25], 44, 45, 46, 47, 48, 49, 50, 51, 52, 53, [54, 2.75]],
      [
        [29, 1.4],
        [125, 1.25],
        [56, 1.25],
        [57, 6.25],
        [100, 1.25],
        [126, 1.15],
        [127, 1.1],
        [97, 1.35],
      ],
    ],
  ],
  ['导航区', [[99, 70, 119], [110, 102, 104], [111, 107, 109], [], [0, 103, 0], [105, 108, 106]]],
  [
    '数字区',
    [
      [69, 98, 55, 74],
      [71, 72, 73, [78, 1, 2]],
      [75, 76, 77, 0],
      [79, 80, 81, [96, 1, 2]],
      [[82, 2], 83, 0],
    ],
  ],
  [
    '扩展区',
    [
      [183, 184, 185, 186, 187, 188],
      [189, 190, 191, 192, 193, 194],
      [113, 114, 115, 86],
      [165, 164, 166, 163],
    ],
  ],
];
const legends = {
  1: 'Esc',
  12: '−',
  13: '=',
  14: '⌫',
  26: '[',
  27: ']',
  28: 'Enter',
  39: ';',
  40: "'",
  41: '`',
  43: '\\',
  51: ',',
  52: '.',
  53: '/',
  54: 'Shift',
  55: '×',
  57: 'Space',
  58: 'Caps',
  69: 'Num',
  70: 'ScrLk',
  74: '−',
  78: '+',
  83: '.',
  86: '<>',
  96: '↵',
  97: 'Ctrl',
  98: '÷',
  99: 'PrtSc',
  100: 'Alt',
  103: '↑',
  104: 'PgUp',
  105: '←',
  106: '→',
  108: '↓',
  109: 'PgDn',
  110: 'Ins',
  111: 'Del',
  113: '静音',
  114: '音量−',
  115: '音量+',
  119: 'Pause',
  126: 'Win',
  127: '☰',
  163: '下一首',
  164: '播放',
  165: '上一首',
  166: '停止',
};
function keyName(record) {
  return legends[record.id] || record.label.replace(/^Numpad/, '');
}
class KeyDeck {
  constructor(root, catalog, handlers) {
    this.keys = new Map();
    this.root = root;
    this.banks = [];
    const tabs = node('div', null, 'bankTabs'),
      strip = node('div', null, 'keyStrip');
    root.append(tabs, strip);
    const select = (n) => {
      this.banks.forEach(({ btn, panel }, i) => {
        btn.classList.toggle('selected', i === n);
        panel.hidden = n >= 2 ? i !== n : i >= 2;
      });
      const panel = this.banks[n].panel;
      strip.scrollLeft = n === 1 ? panel.offsetLeft : 0;
      root.classList.toggle('extra', n >= 2);
    };
    boards.forEach(([name, rows], index) => {
      const btn = button(name, () => select(index)),
        panel = node('div', null, 'bank bank' + index);
      this.banks.push({ btn, panel });
      tabs.append(btn);
      strip.append(panel);
      for (const row of rows) {
        const line = node('div', null, 'keyLine');
        panel.append(line);
        for (const slot of row) {
          const [id, units = 1, span = 1] = Array.isArray(slot) ? slot : [slot];
          const key = catalog.keys.get(id);
          const wrap = node('div', null, 'keySlot');
          wrap.style.flex = units + ' 0 0';
          line.append(wrap);
          if (!key) continue;
          const b = node('button', keyName(key), 'keycap');
          if (units > 1 && key.web !== 'Space') b.classList.add('modifier');
          b.type = 'button';
          b.title = key.label;
          b.setAttribute('aria-label', key.label);
          b.dataset.key = String(id);
          if (span > 1) b.classList.add('double');
          handlers(b, id);
          wrap.append(b);
          this.keys.set(id, b);
        }
      }
    });
    this.select = select;
    select(0);
  }
  reveal(id) {
    const key = this.keys.get(id);
    if (!key) return;
    const index = this.banks.findIndex(({ panel }) => panel.contains(key));
    if (index >= 0 && !this.banks[index].btn.classList.contains('selected')) this.select(index);
    key.scrollIntoView({ block: 'nearest', inline: 'nearest' });
  }
  paint(active, seen = new Set()) {
    for (const [id, b] of this.keys) {
      b.classList.toggle('pressed', active.has(id));
      b.classList.toggle('seen', seen.has(id));
      const pressed = String(active.has(id));
      if (b.getAttribute('aria-pressed') !== pressed) b.setAttribute('aria-pressed', pressed);
    }
    for (const { btn, panel } of this.banks) btn.classList.toggle('lit', !!panel.querySelector('.pressed'));
  }
}

// A single clock covers hardware, on-screen and saved chords, even without platform repeat events.
class RepeatClock {
  constructor(layout, output, timer = globalThis) {
    this.layout = layout;
    this.output = output;
    this.timer = timer;
  }
  cancel() {
    this.timer.clearTimeout(this.handle);
    this.active = null;
  }
  accept(message) {
    const { t, n, phase } = message;
    if (t === 'release') this.cancel();
    if (t === 'key') {
      if (phase === 'repeat') return;
      if (phase === 'down' && this.layout.keys.get(n)?.repeatable) {
        this.cancel();
        this.active = n;
        const tick = () => {
          if (this.active !== n) return;
          this.output({ t: 'key', n, phase: 'repeat' });
          this.handle = this.timer.setTimeout(tick, 36);
        };
        this.handle = this.timer.setTimeout(tick, 390);
      }
      if (phase === 'up' && this.active === n) this.cancel();
    }
    this.output(message);
  }
}
if (typeof module !== 'undefined') module.exports = { boards, keyName, RepeatClock };
