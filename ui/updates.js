'use strict';

(() => {
  const panel = $('updatePanel');
  const labels = {
    checking: '正在检查更新', current: '已是最新版本', available: '发现新版本',
    downloading: '正在下载更新', ready: '更新已就绪', installing: '正在安装更新', failed: '更新未完成',
  };
  const bytes = (n) => n < 1048576 ? Math.ceil(n / 1024) + ' KB' : (n / 1048576).toFixed(1) + ' MB';
  let info = {}, poll, busy = false, lastNotes = '';
  function notes(text) {
    if (text === lastNotes) return;
    lastNotes = text;
    const box = $('updateNotes');
    box.replaceChildren();
    for (const line of text.split(/\r?\n/).map(s => s.trim()).filter(Boolean)) {
      const heading = /^#{1,6}\s/.test(line);
      const bullet = /^[-*]\s/.test(line);
      const value = line.replace(/^(#{1,6}|[-*])\s+/, '').replace(/\*\*|`/g, '');
      box.append(node(heading ? 'h3' : 'p', value, bullet ? 'bullet' : ''));
    }
    box.scrollTop = 0;
  }
  function draw() {
    const { phase, version, current, size, received = 0, message } = info;
    const loading = phase === 'downloading', ready = phase === 'ready';
    const percent = size ? Math.floor(received * 100 / size) : 0;
    const active = ['checking', 'downloading', 'installing'].includes(phase);
    txt('checkUpdates', loading ? '下载中 ' + percent + '%' : ready ? '安装更新' :
      phase === 'available' ? '有新版本' : '检查更新');
    mark('checkUpdates', ready || loading || phase === 'available');
    txt('updateTitle', labels[phase] || '检查更新');
    txt('updateCurrent', '当前 ' + (current || $('appVersion').textContent.replace('EasyDesk ', '')));
    show('updateNext', !!version);
    txt('updateNext', version ? '→ ' + version : '');
    txt('updateSize', size ? bytes(size) : '');
    show('updateNotes', !!info.notes);
    notes(info.notes || '');
    show('updateMeter', loading || ready);
    $('updateProgress').value = ready ? 100 : percent;
    txt('updatePercent', (ready ? 100 : percent) + '%');
    txt('updateBytes', size ? bytes(received) + ' / ' + bytes(size) : '');
    const detail = message || ({
      checking: '正在连接 GitHub…', current: 'EasyDesk 已是最新正式版。',
      available: '来自 GitHub Releases，下载完成后可确认安装。',
      downloading: '关闭此窗口后仍会继续下载。',
      ready: android ? '安装包与签名已校验，请在系统安装界面确认。' : '安装包已校验。安装时 EasyDesk 将重新启动。',
      installing: android ? '请在系统安装界面确认。' : '正在重启 EasyDesk…',
    }[phase] || '');
    txt('updateMessage', detail);
    $('updateMessage').classList.toggle('error', phase === 'failed');
    show('updateMessage', !!detail);
    txt('updateLater', active || phase === 'current' || phase === 'failed' ? '关闭' : '稍后');
    show('updateAction', !active && phase !== 'current');
    txt('updateAction', phase === 'available' ? '下载更新' : ready ? '立即安装' : '重新检查');
  }
  async function update(action, manual = false) {
    if (manual && !panel.open) panel.showModal();
    if (busy) return;
    busy = true;
    clearTimeout(poll);
    try {
      info = token ? await local('update', { action }) : JSON.parse(android.update(action));
      if (!info || !labels[info.phase]) throw Error('无法获取更新信息');
      if (info.phase === 'available' && !manual && !panel.open && !link &&
          !document.querySelector('dialog[open]') && !sessionStorage.getItem('offered-' + info.version)) {
        sessionStorage.setItem('offered-' + info.version, '1');
        panel.showModal();
      }
      if (['checking', 'downloading'].includes(info.phase) || (android && info.phase === 'installing'))
        poll = setTimeout(() => update('status'), 350);
    } catch (e) {
      info = { phase: 'failed', message: e.message };
    } finally {
      busy = false;
      draw();
    }
  }
  on('updateLater', () => panel.close());
  on('updateClose', () => panel.close());
  on('checkUpdates', () => update(['available', 'downloading', 'ready'].includes(info.phase) ? 'status' : 'check', true));
  on('updateAction', () => update(info.phase === 'available' ? 'download' : info.phase === 'ready' ? 'install' : 'check', true));
  update('status');
})();
