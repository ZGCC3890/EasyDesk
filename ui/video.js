'use strict';
// Numbered pictures never join the keyboard/file replay sequence.
class FrameBuffer {
  constructor(stream, output, missing, repair) {
    this.repair = repair;
    this.stream = stream;
    this.output = output;
    this.missing = missing;
    this.next = 1;
    this.bytes = 0;
    this.pending = new Map();
    this.spare = [];
  }
  storage(size) {
    const capacity = Math.ceil(size / 4096) * 4096;
    const i = this.spare.findIndex(b => b.byteLength === capacity);
    const buf = i < 0 ? new ArrayBuffer(capacity) : this.spare.splice(i, 1)[0];
    return new Uint8Array(buf, 0, size);
  }
  close() {
    clearTimeout(this.timer);
    clearTimeout(this.request);
    this.pending.clear();
    this.spare.length = 0;
    this.closed = true;
  }
  gap() {
    if (this.closed) return;
    this.close();
    this.missing();
  }
  accept(data) {
    if (this.closed || data.length <= 17 || data[0] !== 77) return;
    const v = new DataView(data.buffer, data.byteOffset, data.length);
    const stream = v.getUint32(1), seq = v.getUint32(5), offset = v.getUint32(9), size = v.getUint32(13);
    if (stream !== this.stream || seq < this.next) return;
    const step = 16384 - 17;
    if (seq - this.next >= 32 || size < 20 || size > 4194304 || offset % step ||
        data.length - 17 !== Math.min(step, size - offset)) return this.gap();
    let row = this.pending.get(seq);
    if (!row) {
      if (this.bytes + size > 8388608) return this.gap();
      // Single-fragment pictures can use the decrypted packet directly.
      const split = size > step;
      row = { raw: split ? this.storage(size) : data.subarray(17), split, offsets: new Set(), left: size };
      this.pending.set(seq, row);
      this.bytes += size;
    }
    if (row.raw.length !== size) return this.gap();
    if (row.offsets.has(offset)) return;
    row.offsets.add(offset);
    if (row.split) row.raw.set(data.subarray(17), offset);
    row.left -= data.length - 17;
    while (!this.closed && this.pending.get(this.next)?.left === 0) {
      const {raw, split} = this.pending.get(this.next);
      const view = new DataView(raw.buffer, raw.byteOffset, raw.length);
      if (raw[0] !== 84 || ![72, 75].includes(raw[9]) || view.getUint32(10) !== stream) return this.gap();
      this.pending.delete(this.next++);
      this.bytes -= raw.length;
      clearTimeout(this.timer);
      clearTimeout(this.request);
      this.timer = null;
      this.output(raw.subarray(9), view.getFloat64(1));
      // Both EncodedVideoChunk and WebMessage snapshot the data during submission.
      if (!this.closed && split && raw.buffer.byteLength && raw.buffer.byteLength <= 262144) {
        if (this.spare.length === 6) this.spare.shift();
        this.spare.push(raw.buffer);
      }
    }
    // Only a later picture proves a gap. A large keyframe may take multiple RTTs on WSS.
    if (!this.timer && this.pending.size > Number(this.pending.has(this.next))) {
      this.timer = setTimeout(() => this.gap(), 105);
      if (this.repair) {
        // Leave a short reordering interval. Empty indexes mean an entire absent picture.
        this.request = setTimeout(() => {
          if (this.closed) return;
          const head = this.pending.get(this.next), indexes = [];
          if (head) {
            for (let i = 0; i * step < head.raw.length; i++)
              if (!head.offsets.has(i * step)) indexes.push(i);
          }
          const wait = this.repair(this.next, indexes);
          if (wait > 105) {
            clearTimeout(this.timer);
            this.timer = setTimeout(() => this.gap(), wait - 12);
          }
        }, 12);
      }
    }
  }
}

// The host sends one Annex B access unit per message, with no reordered frames.
function submitVideo(token, stamp, data) {
  // Reuse the now-consumed transport header. Legacy hosts may have sent
  // packets with a smaller header or a sliced backing store.
  let packet = data.buffer, offset = data.byteOffset;
  if (offset < 18 || offset > 64 || packet.byteLength > 4194368) {
    offset = 18;
    packet = new ArrayBuffer(offset + data.length);
    new Uint8Array(packet, offset).set(data);
  }
  const header = new DataView(packet);
  header.setUint32(0, token);
  header.setFloat64(4, stamp);
  header.setUint32(12, data.length);
  header.setUint16(16, offset);
  window.EasyVideo.postMessage(packet);
}

let videoGeneration = 0;
class DisplayStream {
  constructor(owner) {
    this.owner = owner;
    this.canWeb = !!window.VideoDecoder && !!window.EncodedVideoChunk;
    this.avc = owner.ready.avc === 1 && (this.canWeb || !!window.EasyVideo);
    this.hevc = this.avc && owner.ready.hevc === 1;
    this.serial = 0;
    this.close();
  }
  close() {
    this.resetRecovery();
    this.clearDecoder();
  }
  clearDecoder() {
    clearTimeout(this.retry);
    this.resumePending = false;
    this.buffer?.close();
    this.buffer = null;
    clearTimeout(this.stall);
    if (this.sync != null) cancelAnimationFrame(this.sync);
    this.sync = null;
    this.nextImage?.close();
    this.nextImage = null;
    if (this.surface) {
      android.videoClose(this.surface);
      document.documentElement.classList.remove('directVideo');
      this.surface = 0;
    }
    this.stream = 0;
    this.depth = 0;
    if (this.decoder?.state !== 'closed') this.decoder?.close();
    this.decoder = null;
    clearTimeout(this.deadline);
    this.bytes = this.elapsed = this.count = this.age = this.ageCount = this.skipped = this.lastDraw = 0;
    this.sent = new Map();
  }
  start(mode) {
    this.clearDecoder();
    this.stream = this.avc ? ++this.serial : 0;
    txt('videoInfo', '正在协商画面…');
    txt('hostInfo', '');
    this.mode = mode;
    const split = !!this.stream && this.owner.ready.frames === 1 && this.owner.ready.timing === 1;
    if (split) {
      this.buffer = new FrameBuffer(this.stream, (raw, at) => this.consume(raw, at), () => this.resync(),
        (number, missing) => this.repair(number, missing));
      if (this.relayVideo)
        this.retry = setTimeout(() => this.retryVideo(), Math.max(0, this.until - performance.now()));
      this.watch();
    }
    if (!split) this.resetRecovery();
    this.owner.send({ t: 'video', mode, on: true, relayVideo: this.relayVideo, hevc: this.hevc, stream: this.stream,
      timing: this.owner.ready.timing, frames: Number(split) });
    if (this.avc) {
      const id = this.stream;
      this.deadline = setTimeout(() => this.failed(id), 5000);
    }
  }
  watch() {
    clearTimeout(this.stall);
    this.stall = setTimeout(() => {
      if (!this.buffer) return;
      if (document.hidden) { this.resumePending = true; return; }
      // A dropped last fragment can exhaust all credit before a later frame exposes the gap.
      if ((this.owner.path?.active && !this.relayVideo) || this.lastDraw) this.resync();
      else this.watch();
    }, this.owner.path?.active && !this.relayVideo ? 800 : 1800);
  }
  // The reliable control channel is independent from the video lane. A gap in
  // one reference chain should never retire a healthy keyboard/file transport.
  repair(number, missing) {
    if (!this.owner.path?.active || this.relayVideo || !this.owner.ready.videoRepair ||
        missing.length > 8 || document.hidden) return;
    this.owner.send({ t:'repair', stream:this.stream, number, missing });
    return Math.min(225, Math.max(105, 40 + 1.5 * (this.owner.clock?.rtt || 48)));
  }
  resetRecovery() {
    clearTimeout(this.retry);
    this.relayVideo = false;
    this.losses = [];
    this.hold = 0;
    this.returned = 0;
  }
  routeChanged() {
    if (this.owner !== link || !video || !this.buffer) return;
    const restore = this.relayVideo;
    this.resetRecovery();
    if (restore) this.start(this.mode);
  }
  resume() {
    if (this.owner !== link || !video || !this.buffer) return;
    if (this.buffer.closed || this.resumePending || (this.relayVideo && performance.now() >= this.until)) {
      this.resumePending = false;
      if (this.relayVideo && performance.now() >= this.until) this.retryVideo();
      else this.start(this.mode);
    } else this.watch();
  }
  retryVideo() {
    if (!this.relayVideo || this.owner !== link || !video || !this.buffer || document.hidden) return;
    this.relayVideo = false;
    this.returned = performance.now();
    this.start(this.mode);
  }
  resync() {
    if (this.owner !== link || !video || !this.buffer) return;
    if (document.hidden) {
      this.resumePending = true;
      return;
    }
    const now = performance.now();
    if (this.owner.path?.active && !this.relayVideo) {
      this.losses = this.losses.filter(at => now - at < 6000);
      this.losses.push(now);
      if (this.losses.length >= 3 && this.owner.ready.videoRepair) {
        this.losses = [];
        if (now - this.returned > 30000) this.hold = 0;
        this.hold = Math.min(40000, this.hold * 2 || 5000);
        this.until = now + this.hold;
        this.relayVideo = true;
      }
    }
    this.start(this.mode);
  }
  fallback(id) {
    if (!this.surface || this.stream !== id || this.owner !== link || !video) return;
    // Restart the same codec at a clean IDR via WebCodecs on unsupported hardware.
    if (document.hidden) {
      this.resumePending = true;
      return;
    }
    if (!this.canWeb) return this.failed(id);
    this.noSurface = true;
    this.start(this.mode);
  }
  failed(id) {
    if (!id || id !== this.stream || link !== this.owner || !video) return;
    if (this.hevc) {
      this.hevc = false;
      this.start(this.mode);
      return;
    }
    this.avc = false;
    this.start(this.mode);
    toast('当前设备无法使用 H.264，已切换为 JPEG');
  }
  consume(raw, captured) {
    const view = new DataView(raw.buffer, raw.byteOffset, raw.length);
    const id = view.getUint32(1);
    if (!video || !id || this.stream !== id) return;
    if (this.buffer) this.watch();
    this.bytes += raw.length;
    try {
      const key = !!raw[9],
        data = raw.subarray(10);
      if (!this.decoder && !this.surface) {
        this.format = raw[0] === 75 ? 'H.265' : 'H.264';
        if (this.format === 'H.264') this.hevc = false;
        if (!key || (this.hevc ? (data[4] >> 1 & 63) !== 32 : (data[4] & 31) !== 7)) throw Error('parameter set');
        const width = view.getUint16(5), height = view.getUint16(7);
        if (!this.noSurface && typeof android !== 'undefined' && window.EasyVideo &&
            android?.videoOpen?.(++videoGeneration, this.hevc, width, height, angle)) {
          this.surface = videoGeneration;
          canvas.width = width;
          canvas.height = height;
          document.documentElement.classList.add('directVideo');
          layout();
          clearTimeout(this.deadline);
          this.deadline = setTimeout(() => this.fallback(id), 700);
        } else this.webDecoder(id, width, height, data);
      }
      const now = performance.now();
      const timestamp = Math.max((this.timestamp || 0) + 1, Math.round(now * 1000));
      this.timestamp = timestamp;
      this.sent.set(timestamp, { now, captured });
      if (this.surface) {
        if (this.sent.size > 24) return this.fallback(id);
        submitVideo(this.surface, timestamp, data);
      } else this.decoder.decode(new EncodedVideoChunk({ type: key ? 'key' : 'delta', timestamp, data }));
    } catch {
      if (this.surface) this.fallback(id);
      else this.failed(id);
    }
  }
  webDecoder(id, width, height, data) {
    const codec = this.hevc
      ? 'hev1.1.6.L153.90'
      : 'avc1.' + Array.from(data.subarray(5, 8), (n) => n.toString(16).padStart(2, '0')).join('');
    this.decoder = new VideoDecoder({
      output: (image) => this.display(id, image),
      error: () => this.failed(id),
    });
    this.decoder.configure({
      codec,
      codedWidth: width,
      codedHeight: height,
      optimizeForLatency: true,
      hardwareAcceleration: this.hevc ? 'prefer-hardware' : 'no-preference',
    });
  }
  nativeFrame(token, stamp, rendered) {
    if (!this.surface || token !== this.surface || this.owner !== link || !video) return;
    const id = this.stream;
    if (stamp < 0 || !this.sent.has(stamp)) return this.fallback(id);
    clearTimeout(this.deadline);
    const received = this.sent.get(stamp);
    this.sent.delete(stamp);
    if (rendered) this.present(id, received);
    else {
      this.skipped++;
      this.feedback(id);
    }
  }
  display(id, image) {
    if (id !== this.stream || this.owner !== link || !video) return image.close();
    // The first output after idle is immediate. During bursts, keep only
    // the latest decoded image for the next display opportunity.
    if (this.sync == null || typeof requestAnimationFrame !== 'function') {
      this.paintOutput(id, image);
      if (typeof requestAnimationFrame === 'function' && this.stream === id) this.watchRefresh(id);
      return;
    }
    if (this.nextImage) {
      this.sent.delete(this.nextImage.timestamp);
      this.nextImage.close();
      this.skipped++;
      this.feedback(id);
    }
    this.nextImage = image;
  }
  watchRefresh(id) {
    this.sync = requestAnimationFrame(() => {
      this.sync = null;
      const image = this.nextImage;
      this.nextImage = null;
      if (!image) return;
      this.paintOutput(id, image);
      if (this.stream === id) this.watchRefresh(id);
    });
  }
  paintOutput(id, image) {
    try {
      if (id !== this.stream || this.owner !== link || !video) return;
      clearTimeout(this.deadline);
      if (canvas.width !== image.displayWidth || canvas.height !== image.displayHeight) {
        canvas.width = image.displayWidth;
        canvas.height = image.displayHeight;
        layout();
      }
      const received = this.sent.get(image.timestamp);
      this.sent.delete(image.timestamp);
      ctx.drawImage(image, 0, 0);
      this.present(id, received);
    } catch {
      this.failed(id);
    } finally {
      image.close();
    }
  }
  present(id, received) {
    this.lastDraw = performance.now();
    if (received?.captured && this.owner.clock) {
      this.age += Math.max(0, this.lastDraw - received.captured - this.owner.clock.offset);
      this.ageCount++;
    }
    this.elapsed += this.lastDraw - received.now;
    this.count++;
    frames++;
    this.feedback(id);
  }
  feedback(id) {
    this.depth = Math.max(this.depth, this.sent.size);
    // Account for both presented and superseded outputs exactly once.
    this.owner.send({ t: 'frame', stream: id, queued: this.sent.size, count: 1 });
  }
  report(ms) {
    const rate = ((this.bytes * 8) / (ms * 1000)).toFixed(1);
    const decode = this.count
      ? (this.surface ? ' · 原生解码提交 ' : ' · 解码绘制 ') + Math.round(this.elapsed / this.count) + ' ms · 排队峰值 ' + this.depth + ' 帧'
      : '';
    txt(
      'videoInfo',
      (this.relayVideo ? '画面暂用中继 · ' : '') +
        (this.stream ? this.format || '…' : 'JPEG') +
        ' · ' +
        canvas.width +
        '×' +
        canvas.height +
        ' · ' +
        rate +
        ' Mbps' +
        decode +
        (this.ageCount ? (this.surface ? ' · 采集到提交约 ' : ' · 采集到绘制约 ') + Math.round(this.age / this.ageCount) + ' ms' : '') +
        (this.skipped ? ' · 跳过旧画面 ' + this.skipped + ' 帧' : ''),
    );
    this.bytes = this.elapsed = this.count = this.depth = this.age = this.ageCount = this.skipped = 0;
  }
}
if (typeof module !== 'undefined') module.exports = { FrameBuffer };
