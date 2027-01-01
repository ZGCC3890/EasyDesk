'use strict';

function currentRelay() {
  if (token) return state.relay || { prefix: '', port: 443 };
  const origin = android?.relayOrigin();
  if (!origin) return { prefix: '', port: 443 };
  const url = new URL(origin);
  return { prefix: 'wss://' + url.hostname, port: Number(url.port || 443) };
}

function parseRelay(prefix, port) {
  const host = prefix.trim().toLowerCase().replace(/^wss:\/\//, '').replace(/\/$/, '');
  if (!host || host.length > 253 || !host.split('.').every(
    part => /^[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?$/.test(part)
  )) throw Error('请填写域名或 IPv4 地址，端口单独填写，无需输入路径');
  if (!/^\d{1,5}$/.test(port) || Number(port) < 1 || Number(port) > 65535)
    throw Error('端口必须是 1 到 65535 的整数');
  const normalized = 'wss://' + host;
  try {
    if (new URL(normalized).hostname !== host) throw Error();
  } catch { throw Error('请检查中继服务器地址'); }
  return { prefix: normalized, port: Number(port) };
}

function dialRelay({ prefix, port }, opened, failed) {
  const ws = new WebSocket(prefix + ':' + port + '/easydesk/ws');
  ws.binaryType = 'arraybuffer';
  let pending = true;
  function finish(ok, cancelled = false) {
    if (!pending) return;
    pending = false;
    clearTimeout(timeout);
    ws.onopen = ws.onclose = null;
    if (ok) opened(ws);
    else {
      ws.close();
      if (!cancelled) failed();
    }
  }
  const timeout = setTimeout(() => finish(false), 10000);
  ws.onopen = () => finish(true);
  ws.onclose = () => finish(false);
  return () => finish(false, true);
}
