'use strict';
// Clipboard traffic is scoped to the active desktop subscription and negotiated per direction.
class ClipboardStream {
  constructor(native, sendMessage, status) {
    this.native = native;
    this.send = sendMessage;
    this.status = status;
    this.epoch = 0;
    this.active = false;
  }
  subscribe(enabled) {
    if (this.active === enabled) return;
    this.active = enabled;
    this.pending = null;
    const id = ++this.epoch;
    if (!this.native.clipboardSubscribe(enabled ? id : 0) && enabled) {
      this.active = false;
      this.status('paused');
      return;
    }
    this.send({ t: 'clipboard', epoch: id, on: enabled });
    this.status(enabled ? 'starting' : 'paused');
  }
  upload(epoch, serial, kind, length) {
    if (!this.active || epoch !== this.epoch || !this.canWrite) return;
    if (!Number.isInteger(length) || length < 1 ||
        length > (kind === 1 ? 192 * 1024 : kind === 2 ? 16 * 1024 * 1024 : 0)) return;
    this.pending = { epoch, serial, kind, length, offset: 0, unconfirmed: 0 };
    this.status('sending');
    this.pump();
  }
  pump() {
    const job = this.pending;
    if (!job || !this.active || job.epoch !== this.epoch) return;
    while (job.unconfirmed < 4 && job.offset < job.length) {
      const bytes = atob(this.native.clipboardRead(job.epoch, job.serial, job.offset));
      if (!bytes.length || bytes.length > 49152 || job.offset + bytes.length > job.length) {
        this.pending = null;
        this.status('format');
        return;
      }
      const frame = new Uint8Array(18 + bytes.length);
      const header = new DataView(frame.buffer);
      frame[0] = 85; // U: clipboard upload on the ordered session channel
      header.setUint32(1, job.epoch);
      header.setUint32(5, job.serial);
      frame[9] = job.kind;
      header.setUint32(10, job.length);
      header.setUint32(14, job.offset);
      for (let i = 0; i < bytes.length; i++) frame[18 + i] = bytes.charCodeAt(i);
      job.offset += bytes.length;
      job.unconfirmed++;
      this.send(frame);
    }
  }
  progress(msg) {
    const job = this.pending;
    if (!this.active || !job || msg.epoch !== job.epoch || msg.serial !== job.serial) return;
    if (msg.reason || msg.done) {
      this.pending = null;
      this.status(msg.reason || (job.kind === 1 ? 'sentText' : 'sentImage'));
      return;
    }
    if (job.unconfirmed > 0) job.unconfirmed--;
    this.pump();
  }
  receive(packet) {
    if (!this.active || packet.length < 14) return;
    const header = new DataView(packet.buffer, packet.byteOffset, packet.byteLength);
    const epoch = header.getUint32(1);
    if (epoch !== this.epoch) return;
    const kind = header.getUint8(5),
      length = header.getUint32(6),
      at = header.getUint32(10);
    const block = packet.subarray(14);
    try {
      if (!block.length || block.length > 49152 || at + block.length > length) throw Error();
      let binary = '';
      for (let i = 0; i < block.length; i += 8192)
        binary += String.fromCharCode(...block.subarray(i, i + 8192));
      if (!this.native.clipboardChunk(epoch, kind, length, at, btoa(binary))) throw Error();
      this.send({ t: 'clipAck', epoch });
      if (at + block.length === length) this.status(kind === 1 ? 'text' : 'image');
    } catch {
      this.subscribe(false);
      this.status('failed');
    }
  }
  report(msg) {
    if (!this.active || msg.epoch !== this.epoch) return;
    if (msg.reason === 'unavailable') this.subscribe(false);
    this.status(msg.reason || 'ready');
  }
}

class WindowClipboard {
  constructor(report) {
    this.report = report;
    this.writes = Promise.resolve();
  }
  clipboardSubscribe(epoch) {
    this.epoch = epoch;
    this.data = null;
    return true;
  }
  clipboardChunk(epoch, kind, length, at, text) {
    if (!epoch || this.epoch !== epoch || ![1, 2].includes(kind)) return false;
    if (length > (kind === 1 ? 192 * 1024 : 16 * 1024 * 1024) || length < 1) return false;
    if (!at) {
      this.data = new Uint8Array(length);
      this.kind = kind;
      this.next = 0;
    }
    if (this.next !== at || this.data?.length !== length || this.kind !== kind) return false;
    const bytes = atob(text);
    if (at + bytes.length > length) return false;
    for (let i = 0; i < bytes.length; i++) this.data[at + i] = bytes.charCodeAt(i);
    this.next += bytes.length;
    if (this.next !== length) return true;
    const data = this.data;
    this.data = null;
    this.writes = this.writes.then(async () => {
      if (this.epoch !== epoch || !document.hasFocus() || document.hidden) return;
      if (kind === 1) await navigator.clipboard.writeText(new TextDecoder().decode(data));
      else {
        const png = new Blob([data], { type: 'image/png' });
        await navigator.clipboard.write([new ClipboardItem({ 'image/png': png })]);
      }
    }).catch(() => {
      if (this.epoch === epoch) this.report();
    });
    return true;
  }
}
if (typeof module !== 'undefined') module.exports = { ClipboardStream, WindowClipboard };
else {
  let stream,
    focused = true;

  function status(key) {
    const messages = {
      off: '未连接',
      starting: '正在连接剪贴板…',
      paused: '同步暂停',
      sending: '正在发送',
      sentText: '文字已发送',
      sentImage: '图片已发送',
      writeError: '电脑剪贴板写入失败',
      empty: '剪贴板为空',
      unsupported: '仅支持文字和图片',
      sensitive: '来源应用已标记敏感，未发送',
      ready: '已连接',
      text: '已同步文字',
      image: '已同步图片',
      size: '内容过大，已跳过',
      format: '内容无法读取，已跳过',
      failed: '写入失败，已停止同步',
      unavailable: '电脑剪贴板不可用',
    };
    if (key === 'failed' || key === 'unavailable') {
      toast(messages[key]);
    }
    txt('clipStatus', messages[key] || messages.off);
  }
  function update() {
    if (!stream) return;
    if (stream.canWrite && !!stream.desktop !== video) {
      stream.desktop = video;
      android.clipboardSession(video);
    }
    stream.subscribe(video && focused && !document.hidden);
  }
  window.clipStart = (owner) => {
    const supported = owner.ready.clipboard === 1 && (!!android || !!(token && navigator.clipboard?.write && window.ClipboardItem));
    const canWrite = !!(supported && android && owner.ready.clipboardWrite && android.clipboardRead);
    show('sendClip', canWrite);
    show('clipOption', supported);
    if (!supported) return;
    const sink = android || new WindowClipboard(() => {
      if (owner !== link) return;
      stream?.subscribe(false);
      status('failed');
    });
    stream = new ClipboardStream(sink, (m) => owner.send(m), status);
    stream.canWrite = canWrite;
    owner.clips = stream;
    status('off');
  };
  on('sendClip', () => {
    if (stream?.active && stream.canWrite) android.clipboardSend();
  });
  window.nativeClip = (...fields) => stream?.upload(...fields);
  window.nativeClipStatus = (epoch, message) => {
    if (stream?.active && stream.epoch === epoch) status(message);
  };
  window.clipEnd = () => {
    if (stream?.canWrite) android.clipboardSession(false);
    stream?.subscribe(false);
    stream = null;
  };
  window.clipFocus = (value) => {
    focused = value;
    update();
  };
  if (!android) {
    focused = document.hasFocus();
    window.addEventListener('focus', () => window.clipFocus(true));
    window.addEventListener('blur', () => window.clipFocus(false));
  }
  document.addEventListener('visibilitychange', update);
  window.clipUpdate = update;
}
