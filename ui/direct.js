'use strict';
// Only encrypted signaling travels over the paired WSS channel. Direct traffic uses WebRTC DTLS.
class PacketOrder {
  constructor(consume) {
    this.consume = consume;
    this.next = 1;
    this.pending = new Map();
    this.size = 0;
  }
  accept(packet) {
    if (packet.length < 6 || packet[0] !== 88) throw Error('无效直连数据');
    const seq = new DataView(packet.buffer, packet.byteOffset).getUint32(1);
    if (seq < this.next || this.pending.has(seq)) return;
    if (seq - this.next >= 512 || this.size + packet.length > 8388608) throw Error('直连窗口已满');
    this.pending.set(seq, packet);
    this.size += packet.length;
    while (this.pending.has(this.next)) {
      const data = this.pending.get(this.next);
      this.pending.delete(this.next++);
      this.size -= data.length;
      this.consume(data.subarray(5));
    }
  }
}
class DirectPath {
  constructor(wire, deliver, status) {
    this.wire = wire;
    this.status = status;
    this.order = deliver instanceof PacketOrder ? deliver : new PacketOrder(deliver);
    this.sent = new Map();
    this.serial = this.size = 0;
    this.samples = [[], []];
    this.times = new Map();
  }
  show(label) {
    this.label = label;
    this.status(label);
  }
  signal(op, fields = {}) {
    this.wire(join([82], enc.encode(JSON.stringify({ op, attempt: this.attempt, ...fields }))));
  }
  async start(stun, turn, onFrame, onAudio) {
    this.deadline = setTimeout(() => this.fallback('直连超时'), 17500);
    try {
      const iceServers = [{ urls: stun }];
      if (turn) iceServers.push(turn);
      const pc = (this.pc = new RTCPeerConnection({ iceServers }));
      if (onFrame) {
        const vc = pc.createDataChannel('EasyDesk Video', {
          negotiated: true, id: 2, ordered: false, maxRetransmits: 1,
        });
        vc.binaryType = 'arraybuffer';
        vc.onmessage = e => { if (!this.retired && e.data instanceof ArrayBuffer) onFrame(new Uint8Array(e.data)); };
        vc.onclose = vc.onerror = () => this.fallback('视频通道断开');
      }
      if (onAudio) {
        const ac = pc.createDataChannel('EasyDesk Audio', {
          negotiated: true, id: 4, ordered: true, maxRetransmits: 0,
        });
        ac.binaryType = 'arraybuffer';
        ac.onmessage = e => {
          if (!this.retired && e.data instanceof ArrayBuffer) onAudio(new Uint8Array(e.data));
        };
      }
      const dc = (this.dc = pc.createDataChannel('EasyDesk', { negotiated: true, id: 0, ordered: true }));
      dc.binaryType = 'arraybuffer';
      dc.onopen = () => this.measure();
      dc.onclose = dc.onerror = () => this.fallback('通道断开');
      pc.onconnectionstatechange = () => {
        if (pc.connectionState === 'failed') this.fallback('无法直连');
      };
      dc.onmessage = (event) => {
        if (this.retired) return;
        try {
          if (typeof event.data === 'string') this.control(JSON.parse(event.data), true);
          else this.part(new Uint8Array(event.data));
        } catch {
          this.fallback('数据异常');
        }
      };
      await pc.setLocalDescription(await pc.createOffer());
      if (pc.iceGatheringState !== 'complete') {
        await new Promise((resolve) => {
          const timer = setTimeout(resolve, 1400);
          pc.onicegatheringstatechange = () => {
            if (pc.iceGatheringState === 'complete') {
              clearTimeout(timer);
              resolve();
            }
          };
        });
      }
      if (this.retired) return;
      this.offered = true;
      this.signal('offer', { directOnly: this.force, frames: Number(!!onFrame), audioLane: Number(!!onAudio), sdp: pc.localDescription.sdp });
      this.tagged = true;
    } catch {
      this.fallback('无法建立直连');
    }
  }
  async measure() {
    try {
      const stats = await this.pc.getStats();
      for (const row of stats.values()) {
        if (row.type !== 'transport' || !row.selectedCandidatePairId) continue;
        const pair = stats.get(row.selectedCandidatePairId);
        this.relay = [pair?.localCandidateId, pair?.remoteCandidateId]
          .some(id => stats.get(id)?.candidateType === 'relay');
      }
    } catch { /* ICE statistics may not be available in older WebViews. */ }
    if (this.retired) return;
    // An explicit direct connection has no TURN candidates and need not wait
    // for the relay's latency probes. The host still confirms each handover.
    if (this.force && !this.relay) {
      this.decided = true;
      this.signal('switch', { relay: false });
    }
    let n = 0;
    const sample = () => {
      if (this.retired || this.decided || this.dc.readyState !== 'open') return;
      const at = ++n;
      this.times.set(at, performance.now());
      this.signal('ping', { at });
      this.dc.send(JSON.stringify({ op: 'ping', at }));
      if (n < 9) this.sampling = setTimeout(sample, n < 5 ? 120 : 350);
    };
    sample();
    this.watch = setInterval(() => {
      if (this.sent.size && performance.now() - Math.max(this.progress || 0, this.sent.values().next().value.at) > 1200)
        return this.fallback('直连无响应');
      this.ack();
    }, 20);
  }
  ack() {
    if (this.order.next !== this.acked && this.dc.readyState === 'open') {
      this.acked = this.order.next;
      this.dc.send(JSON.stringify({ op: 'ack', seq: this.acked - 1 }));
    }
  }
  control(m, direct = false) {
    if (this.retired) return;
    if (m.op === 'answer' && !direct) {
      this.pc.setRemoteDescription({ type: 'answer', sdp: m.sdp }).catch(() => this.fallback('协商失败'));
    } else if (m.op === 'pong' && !this.decided && this.times.has(m.at)) {
      this.samples[Number(direct)].push(performance.now() - this.times.get(m.at));
      if (this.samples.every((row) => row.length >= 5)) {
        this.decided = true;
        const [relay, peer] = this.samples.map((row) => row.slice(0, 5).sort((a, b) => a - b)[2]);
        this.result = (this.relay ? 'UDP ' : '直连 ') + Math.round(peer) + ' ms · WSS ' + Math.round(relay) + ' ms';
        this.faster = peer < relay + (this.relay ? 12 : 0);
        if (this.force && this.relay) this.fallback('暂无直连');
        else if (this.force || this.faster) this.signal('switch', { relay: !!this.relay });
        else this.fallback('中继更快');
      }
    } else if (m.op === 'switched' && !direct && this.decided) {
      clearTimeout(this.deadline);
      this.active = true;
      this.show(this.relay ? 'UDP 中继' : 'P2P 直连');
    } else if (m.op === 'ack' && direct) {
      if (!Number.isInteger(m.seq) || m.seq > this.serial) return this.fallback('回执无效');
      for (const [id, item] of this.sent) {
        if (id > m.seq) break;
        this.progress = performance.now();
        this.size -= item.data.length;
        this.sent.delete(id);
      }
    } else if (m.op === 'fallback' && !direct) this.fallback(m.reason === 'busy' ? 'busy' : '已切回中继');
  }
  part(data) {
    if (!this.partial) {
      const length = new DataView(data.buffer, data.byteOffset).getUint32(0);
      if (length < 6 || length > 4194304) throw Error();
      this.partial = new Uint8Array(length);
      this.offset = 0;
      data = data.subarray(4);
    }
    if (!data.length) throw Error();
    this.partial.set(data, this.offset);
    this.offset += data.length;
    if (this.offset === this.partial.length) {
      this.order.accept(this.partial);
      this.ack();
      this.partial = null;
    }
  }
  send(raw) {
    if (!this.tagged) return this.wire(raw);
    const data = join([88, 0, 0, 0, 0], raw);
    new DataView(data.buffer).setUint32(1, ++this.serial);
    if (this.active && (this.size + data.length > 4194304 || this.sent.size >= 256))
      this.fallback('直连拥塞');
    if (!this.active) return this.wire(data);
    this.sent.set(this.serial, { data, at: performance.now() });
    this.size += data.length;
    try {
      const frame = join([0, 0, 0, 0], data);
      new DataView(frame.buffer).setUint32(0, data.length);
      for (let i = 0; i < frame.length; i += 16384) this.dc.send(frame.subarray(i, i + 16384));
    } catch {
      this.fallback('直连发送失败');
    }
  }
  fallback(reason) {
    if (this.retired) return;
    this.reason = reason;
    if (this.offered) this.signal('fallback');
    for (const item of this.sent.values()) this.wire(item.data);
    this.close();
    this.show('中继 · ' + (reason === 'busy' ? '等待直连' : reason));
  }
  close() {
    this.retired = true;
    this.active = false;
    clearInterval(this.watch);
    clearTimeout(this.deadline);
    clearTimeout(this.sampling);
    this.sent.clear();
    this.pc?.close();
    this.partial = null;
  }
}
// Ordered messages belong to the session, not to an individual ICE connection.
class SessionRoutes {
  constructor(wire, deliver, status, ready, onFrame, onAudio) {
    this.wire = wire;
    this.status = status;
    this.ready = ready;
    this.onFrame = onFrame;
    this.onAudio = onAudio;
    this.order = new PacketOrder(deliver);
    this.generation = this.failures = 0;
  }
  get active() { return !!this.peer?.active; }
  get relay() { return !!this.peer?.relay; }
  get label() { return this.peer?.label || 'WSS 中继'; }
  get result() { return this.peer?.result; }
  send(raw) {
    if (this.peer) this.peer.send(raw);
    else this.wire(raw);
  }
  control(m) {
    if (this.closed || !this.peer) return;
    if (this.ready.routeRetry && m.attempt !== this.generation) return;
    this.peer.control(m);
  }
  choose(mode) {
    if (this.closed || !['auto','direct','wss'].includes(mode)) return;
    const retry = this.mode === mode && this.peer?.retired;
    if (this.mode === mode && !retry) {
      if (this.active && mode === 'direct') this.status(this.label);
      return;
    }
    this.mode = mode;
    this.failures = 0;
    clearTimeout(this.timer);
    if (mode === 'wss') {
      this.onlineAt = 0;
      this.peer?.fallback('手动选择');
      this.status('WSS 中继');
      return;
    }
    if (this.active && !this.relay && (mode === 'direct' || this.peer.faster)) {
      this.peer.force = mode === 'direct';
      this.status(this.label);
      return;
    }
    if (this.peer && !this.peer.retired) this.peer.fallback('重新选择');
    clearTimeout(this.timer);
    this.connect();
  }
  connect() {
    if (this.closed || this.mode === 'wss') return;
    const prior = this.peer;
    const peer = this.peer = new DirectPath(this.wire, this.order, label => {
      if (peer !== this.peer || this.closed) return;
      if (peer.active && !this.onlineAt) this.onlineAt = performance.now();
      this.status(label);
      if (peer.retired && this.mode !== 'wss' && this.ready.routeRetry) {
        if (this.onlineAt && performance.now() - this.onlineAt > 30000) this.failures = 0;
        this.onlineAt = 0;
        const delay = peer.reason === 'busy' ? 1500 : peer.reason === '中继更快' ? 60000
          : Math.min(60000, 5000 * 2 ** Math.min(this.failures++, 4));
        this.timer = setTimeout(() => this.connect(), delay);
      }
    });
    peer.attempt = ++this.generation;
    peer.tagged = !!prior?.tagged;
    peer.serial = prior?.serial || 0;
    peer.force = this.mode === 'direct';
    peer.show('中继 · 探测直连');
    peer.start(this.ready.stun, peer.force ? null : this.ready.turn, this.onFrame, this.onAudio);
  }
  close() {
    this.closed = true;
    clearTimeout(this.timer);
    this.peer?.close();
  }
}
if (typeof module !== 'undefined') module.exports = { PacketOrder, DirectPath, SessionRoutes };
