(function () {
  'use strict';

  var WEEKDAYS = ['星期日', '星期一', '星期二', '星期三', '星期四', '星期五', '星期六'];
  var USERNAME_RE = /^[A-Za-z0-9_\u4e00-\u9fa5]{3,20}$/;
  var PASSWORD_MIN = 6;

  var $ = function (id) { return document.getElementById(id); };

  var el = {
    authView: $('authView'),
    todoView: $('todoView'),
    usernameInput: $('usernameInput'),
    passwordInput: $('passwordInput'),
    usernameError: $('usernameError'),
    passwordError: $('passwordError'),
    loginBtn: $('loginBtn'),
    switchModeBtn: $('switchModeBtn'),
    switchHintText: $('switchHintText'),
    authError: $('authError'),
    todayLabel: $('todayLabel'),
    remainingCount: $('remainingCount'),
    doneSummary: $('doneSummary'),
    progressBar: $('progressBar'),
    addForm: $('addForm'),
    taskInput: $('taskInput'),
    addBtn: $('addBtn'),
    taskList: $('taskList'),
    emptyState: $('emptyState'),
    listError: $('listError'),
    userName: $('userName'),
    userMeta: $('userMeta'),
    userBtn: $('userBtn'),
    logoutBtn: $('logoutBtn'),
    toast: $('toast')
  };

  var session = null;      // { id, username } | null
  var todos = [];          // 界面唯一数据源
  var toastTimer = null;
  var adding = false;
  var mode = 'login';      // 'login' | 'register'

  /* ------------------------------------------------------------------
   * HTTP —— 这里是和原生版最大的差别：原来由 SDK 负责，现在自己写
   * ------------------------------------------------------------------ */
  function pickMessage(payload) {
    if (!payload) return '';
    var detail = payload.detail;
    if (typeof detail === 'string') return detail;
    // FastAPI 的 422 校验错误是数组，取第一条并去掉 pydantic 的前缀
    if (Array.isArray(detail) && detail.length) {
      var first = detail[0];
      if (first && typeof first.msg === 'string') {
        return first.msg.replace(/^Value error,\s*/, '');
      }
    }
    return payload.message || '';
  }

  async function request(path, options) {
    var opts = options || {};
    var init = { method: opts.method || 'GET', credentials: 'same-origin', headers: {} };
    if (opts.body !== undefined) {
      init.headers['Content-Type'] = 'application/json';
      init.body = JSON.stringify(opts.body);
    }

    var res;
    try {
      res = await fetch(path, init);
    } catch (err) {
      // fetch 只在网络层失败时抛异常，HTTP 4xx/5xx 不会
      return { data: null, error: { kind: 'network' } };
    }

    var data = null;
    if (res.status !== 204) {
      try { data = await res.json(); } catch (err) { data = null; }
    }

    if (!res.ok) {
      return { data: null, error: { status: res.status, message: pickMessage(data) } };
    }
    return { data: data, error: null };
  }

  function friendlyMessage(err, fallback) {
    if (!err) return fallback;
    if (err.kind === 'network') return '网络不太顺畅，请稍后重试';
    if (err.status === 401) return '登录状态已失效，请重新登录';
    if (err.status === 404) return '任务不存在，可能已在别处删除';
    if (err.status === 409) return err.message || '该账号已被注册';
    if (err.status === 422) return err.message || '输入内容不合法';
    return err.message || fallback;
  }

  /* ------------------------------------------------------------------
   * 基础工具
   * ------------------------------------------------------------------ */
  function showToast(message) {
    el.toast.textContent = message;
    el.toast.classList.add('is-on');
    if (toastTimer) clearTimeout(toastTimer);
    toastTimer = setTimeout(function () {
      el.toast.classList.remove('is-on');
    }, 2600);
  }

  function showAuthError(message) {
    el.authError.textContent = message;
    el.authError.hidden = !message;
  }

  function showListError(message) {
    el.listError.textContent = message || '';
    el.listError.hidden = !message;
  }

  function setFieldError(field, message) {
    var input = field === 'username' ? el.usernameInput : el.passwordInput;
    var node = field === 'username' ? el.usernameError : el.passwordError;
    node.textContent = message || '';
    node.hidden = !message;
    input.classList.toggle('has-error', !!message);
  }

  function renderToday() {
    var now = new Date();
    el.todayLabel.textContent =
      (now.getMonth() + 1) + '月' + now.getDate() + '日 ' + WEEKDAYS[now.getDay()];
  }

  function setBusy(button, busy, busyText, idleText) {
    button.disabled = busy;
    button.textContent = busy ? busyText : idleText;
  }

  function buttonLabel() {
    return mode === 'register' ? '注册并登录' : '登录';
  }

  /* ------------------------------------------------------------------
   * 视图切换
   * ------------------------------------------------------------------ */
  function renderUser(current) {
    var name = (current && current.username) || '我的账号';
    el.userName.textContent = name;
    el.userBtn.textContent = name.slice(0, 1).toUpperCase();
    el.userMeta.textContent = '账号 ' + name + ' · 云端同步';
  }

  function showAuthView() {
    el.todoView.hidden = true;
    el.authView.hidden = false;
    el.taskList.textContent = '';
    el.emptyState.hidden = true;
  }

  function showTodoView() {
    el.authView.hidden = true;
    el.todoView.hidden = false;
    showAuthError('');
    renderUser(session);
  }

  function clearSessionState() {
    session = null;
    todos = [];
    renderUser(null);
    render();
  }

  function resetAuthForm() {
    el.passwordInput.value = '';
    setFieldError('username', '');
    setFieldError('password', '');
    showAuthError('');
  }

  function setMode(next) {
    mode = next;
    var registering = mode === 'register';
    el.loginBtn.textContent = buttonLabel();
    el.switchHintText.textContent = registering ? '已有账号？' : '还没有账号？';
    el.switchModeBtn.textContent = registering ? '返回登录' : '立即注册';
    el.passwordInput.setAttribute('autocomplete', registering ? 'new-password' : 'current-password');
    el.passwordInput.placeholder = registering ? '至少 6 位，建议字母加数字' : '请输入密码';
    showAuthError('');
    setFieldError('username', '');
    setFieldError('password', '');
  }

  /* ------------------------------------------------------------------
   * 待办渲染
   * ------------------------------------------------------------------ */
  function taskNode(todo) {
    var li = document.createElement('li');
    li.className = 'task' + (todo.done ? ' is-done' : '');
    li.dataset.id = String(todo.id);

    var check = document.createElement('button');
    check.type = 'button';
    check.className = 'check';
    check.setAttribute('role', 'checkbox');
    check.setAttribute('aria-checked', todo.done ? 'true' : 'false');
    check.setAttribute('aria-label', todo.done ? '标记为未完成' : '标记为已完成');
    check.innerHTML =
      '<svg viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="2.4" ' +
      'stroke-linecap="round" stroke-linejoin="round"><path d="M3.2 8.6 6.2 11.6 12.8 4.6"/></svg>';
    check.addEventListener('click', function () { toggleTodo(todo.id); });

    var text = document.createElement('span');
    text.className = 'task-text';
    text.textContent = todo.content;

    var del = document.createElement('button');
    del.type = 'button';
    del.className = 'del';
    del.setAttribute('aria-label', '删除任务');
    del.innerHTML =
      '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" ' +
      'stroke-linecap="round" stroke-linejoin="round"><path d="M5 7h14M9.5 7V5.2A1.2 1.2 0 0 1 10.7 4h2.6a1.2 1.2 0 0 1 1.2 1.2V7"/>' +
      '<path d="M7.2 7l.7 11.2A1.9 1.9 0 0 0 9.8 20h4.4a1.9 1.9 0 0 0 1.9-1.8L16.8 7"/></svg>';
    del.addEventListener('click', function () { removeTodo(todo.id); });

    li.appendChild(check);
    li.appendChild(text);
    li.appendChild(del);
    return li;
  }

  function render() {
    var total = todos.length;
    var done = 0;
    for (var i = 0; i < total; i++) { if (todos[i].done) done++; }
    var remaining = total - done;

    el.remainingCount.textContent = String(remaining);
    el.doneSummary.textContent = total === 0
      ? '开始安排今天'
      : '已完成 ' + done + ' / ' + total;

    var percent = total === 0 ? 0 : Math.round((done / total) * 100);
    el.progressBar.style.width = percent + '%';
    el.progressBar.parentNode.setAttribute('aria-valuenow', String(percent));

    el.taskList.textContent = '';
    for (var j = 0; j < total; j++) {
      el.taskList.appendChild(taskNode(todos[j]));
    }
    el.emptyState.hidden = total !== 0;
  }

  /* ------------------------------------------------------------------
   * 数据读写
   * ------------------------------------------------------------------ */
  function requireSession() {
    if (session) return true;
    showAuthView();
    showAuthError('请先登录后再管理待办');
    return false;
  }

  function handleAuthLost() {
    clearSessionState();
    showAuthView();
    showAuthError('登录状态已失效，请重新登录');
  }

  async function loadTodos() {
    showListError('');
    var res = await request('/api/todos');
    if (res.error) {
      showListError(friendlyMessage(res.error, '待办加载失败，请稍后重试'));
      if (res.error.status === 401) handleAuthLost();
      return;
    }
    todos = Array.isArray(res.data) ? res.data : [];
    render();
  }

  async function addTodo() {
    var content = el.taskInput.value.trim();
    if (!content) {
      showToast('先写点什么吧，空白任务不会添加');
      el.taskInput.focus();
      return;
    }
    if (adding || !requireSession()) return;

    adding = true;
    el.addBtn.disabled = true;

    var res = await request('/api/todos', { method: 'POST', body: { content: content } });

    adding = false;
    el.addBtn.disabled = false;

    if (res.error) {
      showToast(friendlyMessage(res.error, '添加失败，请重试'));
      if (res.error.status === 401) handleAuthLost();
      return;
    }

    todos.unshift({
      id: res.data.id,
      content: res.data.content,
      done: res.data.done,
      created_at: res.data.created_at
    });
    el.taskInput.value = '';
    showListError('');
    render();
  }

  async function toggleTodo(id) {
    if (!requireSession()) return;
    var index = -1;
    for (var i = 0; i < todos.length; i++) { if (todos[i].id === id) { index = i; break; } }
    if (index < 0) return;

    var todo = todos[index];
    var next = !todo.done;
    todo.done = next;
    render();

    var res = await request('/api/todos/' + id, { method: 'PATCH', body: { done: next } });

    // 失败或没改到这一行（404）都要回滚
    if (res.error) {
      todo.done = !next;
      render();
      showToast(friendlyMessage(res.error, '更新失败，请重试'));
      if (res.error.status === 401) handleAuthLost();
    }
  }

  async function removeTodo(id) {
    if (!requireSession()) return;
    var index = -1;
    for (var i = 0; i < todos.length; i++) { if (todos[i].id === id) { index = i; break; } }
    if (index < 0) return;

    var removed = todos[index];
    todos.splice(index, 1);
    render();

    var res = await request('/api/todos/' + id, { method: 'DELETE' });

    if (res.error) {
      todos.splice(index, 0, removed);   // 用原索引插回，顺序才不会乱
      render();
      showToast(friendlyMessage(res.error, '删除失败，请重试'));
      if (res.error.status === 401) handleAuthLost();
    }
  }

  /* ------------------------------------------------------------------
   * 登录 / 注册
   * ------------------------------------------------------------------ */
  async function submitAuth() {
    var username = el.usernameInput.value.trim();
    var password = el.passwordInput.value;

    setFieldError('username', '');
    setFieldError('password', '');

    if (!USERNAME_RE.test(username)) {
      setFieldError('username', '账号需 3–20 位字母、数字或下划线');
      el.usernameInput.focus();
      return;
    }
    if (password.length < PASSWORD_MIN) {
      setFieldError('password', '密码至少 ' + PASSWORD_MIN + ' 位');
      el.passwordInput.focus();
      return;
    }

    showAuthError('');
    var registering = mode === 'register';
    setBusy(el.loginBtn, true, registering ? '注册中…' : '登录中…', buttonLabel());

    var res = await request(registering ? '/auth/register' : '/auth/login', {
      method: 'POST',
      body: { username: username, password: password }
    });

    setBusy(el.loginBtn, false, '', buttonLabel());

    if (res.error) {
      showAuthError(friendlyMessage(res.error, registering ? '注册失败，请重试' : '登录失败，请重试'));
      return;
    }

    session = res.data;
    el.passwordInput.value = '';
    if (registering) showToast('账号已创建，欢迎使用');
    await enterApp();
  }

  async function enterApp() {
    showTodoView();
    await loadTodos();
  }

  async function start() {
    renderToday();
    render();
    bindEvents();

    var res = await request('/auth/me');
    if (res.error || !res.data) {
      showAuthView();
      return;
    }
    session = res.data;
    await enterApp();
  }

  /* ------------------------------------------------------------------
   * 事件绑定
   * ------------------------------------------------------------------ */
  function bindEvents() {
    el.addForm.addEventListener('submit', function (event) {
      event.preventDefault();
      addTodo();
    });

    el.usernameInput.addEventListener('input', function () { setFieldError('username', ''); });
    el.passwordInput.addEventListener('input', function () { setFieldError('password', ''); });

    el.loginBtn.addEventListener('click', submitAuth);

    el.passwordInput.addEventListener('keydown', function (event) {
      if (event.key === 'Enter') { event.preventDefault(); submitAuth(); }
    });
    el.usernameInput.addEventListener('keydown', function (event) {
      if (event.key === 'Enter') { event.preventDefault(); el.passwordInput.focus(); }
    });

    el.switchModeBtn.addEventListener('click', function () {
      setMode(mode === 'login' ? 'register' : 'login');
      el.usernameInput.focus();
    });

    el.logoutBtn.addEventListener('click', async function () {
      el.logoutBtn.disabled = true;
      await request('/auth/logout', { method: 'POST' });
      el.logoutBtn.disabled = false;
      clearSessionState();
      resetAuthForm();
      setMode('login');
      showAuthView();
      showToast('已退出登录');
    });

    el.userBtn.addEventListener('click', function () {
      showToast('当前账号：' + (session ? session.username : '未登录'));
    });
  }

  start();
})();
