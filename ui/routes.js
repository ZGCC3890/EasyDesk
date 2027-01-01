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

function dialRelay({ prefix, port }, opened, failed, retrying) {
  const url = prefix + (port === 443 ? '' : ':' + port) + '/easydesk/ws';
  let ws, timer, done = false, attempt = 0;
  function detach() {
    clearTimeout(timer);
    if (ws) ws.onopen = ws.onerror = ws.onclose = null;
  }
  function retry(reason) {
    if (done) return;
    detach();
    ws?.close();
    ws = null;
    if (attempt < 2) {
      retrying?.();
      timer = setTimeout(dial, 350);
    } else {
      done = true;
      failed(reason);
    }
  }
  function dial() {
    if (done) return;
    attempt++;
    try {
      ws = new WebSocket(url);
    } catch {
      return retry('中继地址不可用，请检查服务器设置');
    }
    ws.binaryType = 'arraybuffer';
    timer = setTimeout(() => retry('连接中继超时，请检查网络和服务器端口'), attempt === 1 ? 4500 : 8500);
    ws.onerror = ws.onclose = () => retry('无法建立安全的中继连接，请检查服务器地址、端口和证书');
    ws.onopen = () => {
      if (done) return;
      done = true;
      detach();
      opened(ws);
    };
  }
  dial();
  return () => {
    if (done) return;
    done = true;
    detach();
    ws?.close();
  };
}
