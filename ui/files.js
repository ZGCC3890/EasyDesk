'use strict';
const size = (n) =>
  n < 0
    ? '未知大小'
    : n < 1024
      ? n + ' B'
      : n < 1048576
        ? (n / 1024).toFixed(1) + ' KB'
        : (n / 1048576).toFixed(1) + ' MB';
const pathOf = (folder, name) => (folder && !folder.endsWith('/') ? folder + '/' : folder) + name;
function parentOf(path) {
  const end = path.lastIndexOf('/');
  if (end < 0) return '';
  if (!end || path[end - 1] === ':') return path.slice(0, end + 1);
  return path.slice(0, end);
}
function locations(p, { home, roots }) {
  p.choose.hidden = !home || !Array.isArray(roots);
  p.choose.replaceChildren();
  if (p.choose.hidden) return;
  const label = new Option('位置', '');
  label.disabled = true;
  p.choose.add(label);
  p.choose.add(new Option('主目录', home));
  for (const root of roots) p.choose.add(new Option(root === '/' ? '根目录' : root, root));
  p.choose.selectedIndex = 0;
}
let remoteReply,
  remoteChain = Promise.resolve(),
  treeId = 0,
  rootHandle,
  localRoot = '',
  running;
const calls = new Map(),
  jobs = [];
window.treeResult = (id, result) => {
  const pending = calls.get(id);
  if (!pending) return;
  calls.delete(id);
  if (result.error) pending.reject(Error(result.error));
  else pending.resolve(result);
};
function tree(op, fields = {}) {
  return new Promise((resolve, reject) => {
    calls.set(++treeId, { resolve, reject });
    android.treeCall(treeId, JSON.stringify({ op, ...fields }));
  });
}
window.treeChosen = (ok) => {
  if (!ok) return;
  localRoot = '已授权目录';
  if (visible('explorer')) browse(left, '');
};
async function chooseRoot() {
  if (running) return;
  if (android) return android.selectTree();
  try {
    if (!window.showDirectoryPicker) throw Error('请用 Chrome 或 Edge 打开文件管理');
    rootHandle = await showDirectoryPicker({ mode: 'readwrite' });
    localRoot = rootHandle.name || '本地目录';
    await browse(left, '');
  } catch (e) {
    if (e.name !== 'AbortError') toast(e.message);
  }
}
async function directory(path) {
  let dir = rootHandle;
  for (const name of path.split('/').filter(Boolean)) dir = await dir.getDirectoryHandle(name);
  return dir;
}
function remote(message) {
  const owner = link;
  const task = remoteChain.then(
    () =>
      new Promise((resolve, reject) => {
        if (!owner || owner !== link) return reject(Error('会话已结束'));
        remoteReply = { resolve, reject };
        owner.send(message);
      }),
  );
  remoteChain = task.catch(() => {});
  return task;
}
function fileMessage(m) {
  if (!remoteReply) return;
  const pending = remoteReply;
  remoteReply = null;
  pending.resolve(m);
}
function fileChunk(data) {
  fileMessage(data);
}
function remoteError(reason) {
  if (!remoteReply) return false;
  const pending = remoteReply;
  remoteReply = null;
  pending.reject(Error(reason));
  return true;
}
async function listing(p, path) {
  if (!p.local) return remote({ t: 'list', path });
  if (android) return tree('list', { path });
  const rows = [];
  for await (const [name, entry] of (await directory(path)).entries()) {
    if (rows.length >= 10000) throw Error('目录条目超过一万');
    const dir = entry.kind === 'directory';
    rows.push([name, dir, dir ? 0 : (await entry.getFile()).size]);
  }
  return { items: rows };
}
async function mkdir(p, parent, name) {
  const path = pathOf(parent, name);
  if (!p.local) return remote({ t: 'mkdir', path });
  if (android) return tree('mkdir', { path });
  const dir = await directory(parent);
  for await (const key of dir.keys()) if (key === name) throw Error('本地已有同名目录');
  await dir.getDirectoryHandle(name, { create: true });
}
function pane(id, local) {
  const el = $(id),
    p = { local, path: '', sel: new Map(), serial: 0, rows: [] };
  const head = node('div', null, 'row fileHead'),
    choose = node('strong', local ? '本地' : '远程');
  icon(choose, local ? 'local' : 'screen');
  head.append(choose, node('span', null, 'spacer'));
  if (local) {
    p.choose = button('选择目录', chooseRoot, 'folder');
  } else {
    p.choose = node('select');
    p.choose.hidden = true;
    p.choose.setAttribute('aria-label', '切换远程位置');
    p.choose.onchange = () => {
      const target = p.choose.value;
      p.choose.selectedIndex = 0;
      browse(p, target);
    };
  }
  head.append(p.choose);
  p.up = button('', () => browse(p, parentOf(p.path)), 'up');
  p.up.title = '上一级';
  p.refresh = button('', () => browse(p), 'rotate');
  p.refresh.title = '刷新';
  p.create = button(
    '',
    async () => {
      const name = await ask(
        '新建文件夹',
        '在' + (p.local ? '本地' : '远程') + '当前目录下创建文件夹。',
        '创建',
        '',
      );
      if (!name) return;
      if (!valid(name)) return toast('文件夹名称无效');
      try {
        await mkdir(p, p.path, name);
        await browse(p);
      } catch (e) {
        toast(e.message);
      }
    },
    'plus',
  );
  p.create.title = '新建文件夹';
  for (const action of [p.up, p.refresh, p.create]) action.setAttribute('aria-label', action.title);
  head.append(p.up, p.refresh, p.create);
  p.crumb = node('span', null, 'crumb');
  p.list = node('div', null, 'rows');
  p.count = node('small');
  p.move = button(local ? '上传' : '下载', () => enqueue(p), local ? 'upload' : 'download');
  p.move.className = 'primary';
  p.all = node('input');
  p.all.type = 'checkbox';
  p.all.setAttribute('aria-label', '全选' + (local ? '本地' : '远程'));
  p.all.onchange = () => {
    p.sel.clear();
    if (p.all.checked) for (const row of p.rows) p.sel.set(row[0], row);
    for (const box of p.list.querySelectorAll('input')) box.checked = p.all.checked;
    update(p);
  };
  const foot = node('div', null, 'row fileFoot');
  foot.append(p.all, p.count, node('span', null, 'spacer'), p.move);
  el.append(head, p.crumb, p.list, foot);
  return p;
}
const left = pane('localPane', true),
  right = pane('remotePane', false);
function valid(name) {
  return name && name !== '.' && name !== '..' && !/[\/\\\0]/.test(name);
}
function update(p) {
  const count = p.sel.size;
  p.count.textContent = count ? '已选 ' + count : p.rows.length + ' 项';
  p.move.disabled = !count || !left.ready || !right.ready;
  p.all.disabled = !p.rows.length;
  p.all.checked = count > 0 && count === p.rows.length;
  p.all.indeterminate = count > 0 && count < p.rows.length;
  p.up.disabled = parentOf(p.path) === p.path || p.loading;
  p.refresh.disabled = !!p.loading || (p.local && !localRoot);
  p.create.disabled = !p.ready;
  p.choose.disabled = p.local ? !!running : !!p.loading;
}
async function browse(p, path = p.path) {
  const id = ++p.serial;
  p.sel.clear();
  p.rows = [];
  p.loading = true;
  p.ready = false;
  p.path = path;
  p.list.replaceChildren(node('p', '正在读取…'));
  p.crumb.textContent = p.local ? (path ? pathOf(localRoot, path) : localRoot || '未选择文件夹') : path || '远程';
  update(p);
  update(p.local ? right : left);
  try {
    if (p.local && !localRoot) {
      p.list.replaceChildren(button('选择本地文件夹', chooseRoot, 'folder'));
      return;
    }
    const result = await listing(p, path);
    if (id !== p.serial) return;
    if (!p.local) {
      locations(p, result);
      p.path = path || result.home || '';
      p.crumb.textContent = p.path || '远程';
    }
    p.ready = true;
    p.rows = result.items
      .filter((x) => valid(x[0]))
      .sort((a, b) => Number(b[1]) - Number(a[1]) || a[0].localeCompare(b[0]));
    p.list.replaceChildren();
    for (const item of p.rows) {
      const [name, dir, n] = item,
        row = node('div', null, 'row fileRow');
      const check = node('input');
      check.type = 'checkbox';
      check.setAttribute('aria-label', '选择 ' + name);
      check.onchange = () => {
        if (check.checked) p.sel.set(name, item);
        else p.sel.delete(name);
        update(p);
      };
      const open = button(
        '',
        () => (dir ? browse(p, pathOf(p.path, name)) : check.click()),
        dir ? 'folder' : 'file',
      );
      open.append(node('span', name), node('small', dir ? '›' : size(n)));
      open.title = name;
      open.className = dir ? 'directory' : 'document';
      row.append(check, open);
      p.list.append(row);
    }
    if (!p.rows.length) p.list.append(node('p', '空文件夹'));
  } catch (e) {
    if (id === p.serial) p.list.replaceChildren(node('p', e.message));
  } finally {
    if (id === p.serial) {
      p.loading = false;
      update(p);
      update(p.local ? right : left);
    }
  }
}
function loadFiles() {
  browse(left);
  browse(right);
  renderJobs();
}
function enqueue(source) {
  const dest = source.local ? right : left;
  if (!source.ready || !dest.ready) return;
  for (const item of source.sel.values()) {
    jobs.push({
      source,
      dest,
      item,
      from: source.path,
      to: dest.path,
      owner: link,
      state: '等待',
      done: 0,
      total: 0,
    });
  }
  source.sel.clear();
  for (const check of source.list.querySelectorAll('input')) check.checked = false;
  update(source);
  renderJobs();
  pumpJobs();
}
function renderJobs() {
  const host = $('jobs');
  host.replaceChildren();
  const waiting = jobs.filter((j) => !j.finished).length;
  txt('total', waiting ? '剩余 ' + waiting + ' 项' : '');
  $('clearJobs').disabled = jobs.every((j) => !j.finished);
  show('jobs', jobs.length > 0);
  for (const job of jobs) {
    const row = node('div', null, 'row job');
    const title = node('span', (job.source.local ? '上传 · ' : '下载 · ') + job.item[0]);
    title.title = pathOf(job.from, job.item[0]) + ' → ' + pathOf(job.to, job.item[0]);
    job.status = node('small', job.state);
    job.bar = node('progress');
    row.append(title, job.bar, job.status);
    if (!job.finished)
      row.append(
        button('取消', () => {
          job.cancel = true;
          if (job !== running) {
            job.state = '已取消';
            job.finished = true;
          }
          renderJobs();
        }),
      );
    if (job.error)
      row.append(
        button('重试', () => {
          job.finished = job.cancel = job.error = false;
          job.state = '等待';
          renderJobs();
          pumpJobs();
        }),
      );
    host.append(row);
    progress(job);
  }
  update(left);
  update(right);
}
on('clearJobs', () => {
  for (let i = jobs.length - 1; i >= 0; i--) if (jobs[i].finished) jobs.splice(i, 1);
  renderJobs();
});
function progress(job) {
  job.bar.max = Math.max(1, job.total);
  job.bar.value = job.state === '已完成' ? job.bar.max : job.done;
  job.status.textContent =
    job === running && !job.finished
      ? job.cancel
        ? '取消中'
        : size(job.done) + ' / ' + size(job.total)
      : job.state;
  job.status.title = job.status.textContent;
}
function check(job) {
  if (job.cancel || link !== job.owner) throw Error('已取消');
}
async function transferFile(job, src, dst, name, n) {
  const upload = job.source.local,
    path = pathOf(upload ? src : dst, name),
    other = pathOf(upload ? dst : src, name);
  let writer,
    reader,
    created = false,
    dir;
  try {
    if (upload) {
      if (n < 0) throw Error('无法确定本地文件大小');
      if (android) await tree('source', { path });
      else {
        reader = await (await (await directory(src)).getFileHandle(name)).getFile();
        if (reader.size !== n) throw Error('源文件已变化');
      }
      check(job);
      await remote({ t: 'put', path: other, size: n });
    } else {
      const info = await remote({ t: 'get', path: other });
      if (info.size !== n) throw Error('源文件已变化');
      check(job);
      if (android) await tree('target', { path });
      else {
        dir = await directory(dst);
        for await (const key of dir.keys()) if (key === name) throw Error('本地已有同名文件');
        const handle = await dir.getFileHandle(name, { create: true });
        created = true;
        writer = await handle.createWritable();
      }
    }
    let done = 0;
    while (true) {
      check(job);
      let data;
      if (upload) {
        if (done === n) break;
        const count = Math.min(192 * 1024, n - done);
        data = android
          ? Uint8Array.from(atob((await tree('read', { size: count })).data), (c) => c.charCodeAt(0))
          : new Uint8Array(await reader.slice(done, done + count).arrayBuffer());
        if (!data.length) throw Error('文件读取失败');
        check(job);
        const result = await remote(join([70], data));
        if (result.left !== n - done - data.length) throw Error('接收长度不一致');
      } else {
        data = await remote({ t: 'next' });
        if (!data.length) break;
        if (done + data.length > n) throw Error('文件长度不一致');
        check(job);
        if (android) {
          let bin = '';
          for (let i = 0; i < data.length; i += 8192)
            bin += String.fromCharCode(...data.subarray(i, i + 8192));
          await tree('write', { data: btoa(bin) });
        } else await writer.write(data);
      }
      done += data.length;
      job.done += data.length;
      progress(job);
    }
    if (done !== n) throw Error('文件长度不一致');
    if (android) await tree('finish');
    else if (writer) await writer.close();
  } catch (e) {
    if (android) await tree('cancel').catch(() => {});
    if (writer) await writer.abort().catch(() => {});
    if (created && dir) {
      const current = await dir.getFileHandle(name).catch(() => null);
      if (current && (await current.getFile()).size === 0) await dir.removeEntry(name).catch(() => {});
    }
    if (link === job.owner) await remote({ t: 'cancel' }).catch(() => {});
    throw e;
  }
}
async function pumpJobs() {
  if (running) return;
  const j = jobs.find((x) => !x.finished);
  if (!j) return;
  running = j;
  j.done = j.total = 0;
  renderJobs();
  try {
    const plan = [[j.from, j.to, j.item]];
    for (let i = 0; i < plan.length; i++) {
      check(j);
      const [src, dst, [name, dir, n]] = plan[i];
      if (!dir) {
        j.total += Math.max(0, n);
        continue;
      }
      const path = pathOf(src, name);
      for (const child of (await listing(j.source, path)).items) {
        if (!valid(child[0]) || plan.length >= 10000 || path.length > 2048) throw Error('目录过大或名称无效');
        plan.push([path, pathOf(dst, name), child]);
      }
    }
    for (const [src, dst, [name, dir, n]] of plan) {
      check(j);
      if (dir) await mkdir(j.dest, dst, name);
      else await transferFile(j, src, dst, name, n);
    }
    j.state = '已完成';
  } catch (e) {
    j.error = !j.cancel;
    j.state = j.cancel ? '已取消' : e.message;
  } finally {
    j.finished = true;
    if (j.owner === link && visible('explorer') && j.dest.path === j.to) await browse(j.dest);
    running = null;
    renderJobs();
    pumpJobs();
  }
}
function resetFiles() {
  remoteError('会话已结束');
  if (running) running.cancel = true;
  left.serial++;
  right.serial++;
  right.path = '';
  right.ready = false;
  locations(right, {});
  jobs.length = 0;
}
async function leaveFiles() {
  if (jobs.some((j) => !j.finished)) {
    toast('请先完成或取消队列中的传输');
    return;
  }
  openDesktop();
}
