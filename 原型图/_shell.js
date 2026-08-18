/* =====================================================================
   _shell.js · 统一外壳（侧边栏 + 顶栏）· 全部原型页共用
   职责：注入统一侧边栏/顶栏、导航跳转与当前页高亮、
        主题持久化(localStorage wv_theme)、登录态展示与退出(wv_user)。
   页面挂载方式：
     <aside class="sidebar" id="shellSidebar"></aside>
     <header class="topbar" id="shellTopbar"></header>
     本脚本在页面自身 <script> 之前引入。
   页面可注入钩子（window.Shell）：
     - Shell.beforeNav(href) → return false 取消跳转（设置页未保存拦截）
     - Shell.onProfile()     → "个人资料"自定义行为（设置页锚定 P0）
     - Shell.refreshUser()   → 登录态变化后刷新外壳展示
   ===================================================================== */
(function(){
'use strict';

const PAGE = decodeURIComponent((location.pathname.split('/').pop() || '首页.html'));
const TITLES = {
  '首页.html':'首页',
  '上传识别.html':'上传识别',
  '数据概览.html':'数据概览',
  '历史记录.html':'识别历史',
  '设置.html':'系统设置',
};
const PAGE_KEY = {
  '首页.html':'home', '上传识别.html':'upload', '数据概览.html':'overview',
  '历史记录.html':'history', '设置.html':'settings',
};
const TITLE_KEY = 'shell.title.' + (PAGE_KEY[PAGE] || 'home');
const THEME_KEY = 'wv_theme';
const USER_KEY  = 'wv_user';
const MODE_TXT  = { operator:'操作员', guest:'游客' };   // 兜底（I18N 未引入时）
/* i18n 兜底：_i18n.js 未引入时文本原样，翻译静默失效不报错 */
const T = window.I18N ? I18N.t.bind(I18N) : k => k;
const applyI18n = () => { if (window.I18N) I18N.applyStatic(); };
const esc = s => String(s).replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));

/* ---------- 主题：html[data-theme] + body.light 双通道，兼容各页写法 ---------- */
function applyTheme(t){
  const light = t === 'light';
  const root = document.documentElement;
  if (light) root.setAttribute('data-theme', 'light'); else root.removeAttribute('data-theme');
  document.body.classList.toggle('light', light);
}
let theme = 'dark';
try{ theme = localStorage.getItem(THEME_KEY) || 'dark'; }catch(e){}
applyTheme(theme);

/* ---------- 登录态（登录/设置页写入，这里只读展示） ---------- */
let user = null;
try{ user = JSON.parse(localStorage.getItem(USER_KEY) || 'null'); }catch(e){}
if (!user || !user.mode){
  user = { mode:'guest', nickname:'游客', letter:'客', account:'', loginAt:'' };
}

/* ---------- 注入侧边栏 + 顶栏 ---------- */
const NAV = [
  { href:'首页.html',    ico:'🏠', label:'首页',     key:'shell.nav.home' },
  { href:'上传识别.html', ico:'⬆️', label:'上传识别', key:'shell.nav.upload' },
  { href:'数据概览.html', ico:'📊', label:'数据概览', key:'shell.nav.overview' },
  { href:'历史记录.html', ico:'🕘', label:'识别历史', key:'shell.nav.history' },
  { href:'设置.html',     ico:'⚙️', label:'设置',     key:'shell.nav.settings' },
];
const ACTIVE = NAV.findIndex(n => n.href === PAGE);

const sidebar = document.getElementById('shellSidebar');
if (sidebar){
  sidebar.innerHTML =
    '<div class="nav-logo" data-nav="首页.html" title="返回首页" data-i18n-t="shell.backHome">♻️</div>' +
    '<nav class="nav-items">' +
    NAV.map((n, i) =>
      `<div class="nav-item ${i === ACTIVE ? 'active' : ''}" data-nav="${n.href}" title="${n.label}" data-i18n-t="${n.key}">` +
        `<span class="nav-ico">${n.ico}</span><span class="nav-label" data-i18n="${n.key}">${n.label}</span>` +
      '</div>').join('') +
    '</nav>' +
    '<div class="sidebar-user" data-go="profile" title="个人资料" data-i18n-t="shell.profile">' +
      `<span class="side-avatar" id="shellSideAvatar">${esc(user.letter || '客')}</span>` +
      `<div class="side-info"><b id="shellSideNick">${esc(user.nickname || '游客')}</b>` +
      `<span id="shellSideMode">${MODE_TXT[user.mode] || '游客'}</span></div>` +
    '</div>' +
    '<div class="sidebar-ver">v2.1.3</div>';
}

const topbar = document.getElementById('shellTopbar');
if (topbar){
  topbar.innerHTML =
    `<div class="tb-title"><small data-i18n="shell.subtitle">垃圾分类识别系统</small><h1 data-i18n="${TITLE_KEY}">${TITLES[PAGE] || '首页'}</h1></div>` +
    '<div class="tb-actions">' +
      '<div class="lang-wrap" id="shellLangWrap">' +
        `<button type="button" class="icon-btn" id="shellLang" data-i18n="shell.langCurrent" data-i18n-t="shell.langChoose">中文</button>` +
        '<div class="drop lang-drop" id="shellLangDrop">' +
          `<button type="button" class="drop-item" data-lang="zh">中文</button>` +
          `<button type="button" class="drop-item" data-lang="en">English</button>` +
        '</div>' +
      '</div>' +
      `<button type="button" class="icon-btn" id="shellTheme" title="深浅色切换" data-i18n-t="shell.theme.tip">${theme === 'light' ? '☀️' : '🌙'}</button>` +
      '<div class="avatar-wrap" id="shellAvatarWrap">' +
        `<div class="avatar" id="shellAvatarTop" title="用户菜单" data-i18n-t="shell.userMenu">${esc(user.letter || '客')}</div>` +
        '<div class="drop" id="shellDrop">' +
          `<div class="drop-head"><b id="dropNick">${esc(user.nickname || '游客')}</b><span id="dropMode">${MODE_TXT[user.mode] || '游客'}</span></div>` +
          `<button type="button" class="drop-item" data-go="settings" data-i18n="shell.drop.settings">⚙️ 系统设置</button>` +
          `<button type="button" class="drop-item danger" data-go="logout" data-i18n="shell.drop.logout">🚪 退出登录</button>` +
        '</div>' +
      '</div>' +
    '</div>';
}

/* ---------- 对外 API（页面可挂钩） ---------- */
window.Shell = {
  beforeNav: null,      // 页面注入导航前拦截钩子：return false 取消跳转
  onProfile: null,      // 页面注入"个人资料"行为（如设置页锚定 P0）
  refreshUser(){        // 登录态变化后刷新外壳展示
    try{ user = JSON.parse(localStorage.getItem(USER_KEY) || 'null') || user; }catch(e){}
    renderUserUI();
  },
  get user(){ return user; },
  get theme(){ return theme; },
};
function renderUserUI(){
  const guest = user.mode === 'guest';
  const letter = T(guest ? 'shell.letter.guest' : 'shell.letter.operator');
  const isEn = !!(window.I18N && I18N.lang === 'en');
  const nick = isEn
    ? T(guest ? 'shell.nick.guest' : 'shell.nick.operator')
    : (user.nickname || T(guest ? 'shell.nick.guest' : 'shell.nick.operator'));
  const mode = T('shell.mode.' + user.mode);
  [['shellSideAvatar', letter], ['shellSideNick', nick], ['shellSideMode', mode],
   ['shellAvatarTop', letter],  ['dropNick', nick],      ['dropMode', mode]].forEach(([id, txt]) => {
    const el = document.getElementById(id);
    if (el) el.textContent = txt;
  });
}

/* ---------- 导航 ---------- */
async function go(href){
  if (!href || href === PAGE) return;
  if (window.Shell.beforeNav){
    const allow = await window.Shell.beforeNav(href);
    if (allow === false) return;
  }
  location.href = href;
}
document.addEventListener('click', e => {
  const nav = e.target.closest('[data-nav]');
  if (nav){ go(nav.dataset.nav); return; }
  const goEl = e.target.closest('[data-go]');
  if (goEl){
    const g = goEl.dataset.go;
    if (g === 'logout'){
      openLogoutConfirm();
    } else if (g === 'settings'){
      go('设置.html');
    } else if (g === 'profile'){
      if (window.Shell.onProfile) window.Shell.onProfile();
      else go('设置.html');
    } else {
      go(g);
    }
  }
});

/* 页面内 [data-path] 快捷入口（首页快捷入口 / 查看全部）统一绑定 */
document.querySelectorAll('[data-path]').forEach(el => {
  el.addEventListener('click', ev => {
    ev.preventDefault();
    const href = el.dataset.path;
    if (href && /\.html$/i.test(href)) go(href);
  });
});

/* ---------- 顶栏交互：主题 / 铃铛 / 头像下拉 ---------- */
const themeBtn = document.getElementById('shellTheme');
if (themeBtn){
  themeBtn.addEventListener('click', () => {
    theme = (theme === 'light') ? 'dark' : 'light';
    try{ localStorage.setItem(THEME_KEY, theme); }catch(e){}
    applyTheme(theme);
    themeBtn.textContent = theme === 'light' ? '☀️' : '🌙';
    try{ document.dispatchEvent(new CustomEvent('wv:theme', { detail:{ theme } })); }catch(e){}
  });
}
const avaWrap = document.getElementById('shellAvatarWrap'), drop = document.getElementById('shellDrop');
if (avaWrap && drop){
  avaWrap.addEventListener('click', e => {
    // 仅点击头像本体时开关菜单；点击菜单项（系统设置/退出登录）不拦截，
    // 让其冒泡到全局事件委托执行跳转，否则 stopPropagation 会吞掉点击。
    if (e.target.closest('.avatar')){
      e.stopPropagation();
      const ld = document.getElementById('shellLangDrop');
      if (ld) ld.classList.remove('open');      // 关闭语言下拉
      drop.classList.toggle('open');
    }
  });
  document.addEventListener('click', () => drop.classList.remove('open'));
}

/* ---------- 退出登录确认弹窗 ---------- */
const logoutModal = document.createElement('div');
logoutModal.className = 'shell-mask';
logoutModal.id = 'shellLogoutModal';
logoutModal.innerHTML =
  '<div class="shell-modal">' +
    '<div class="shell-modal-ico">🚪</div>' +
    '<div class="shell-modal-title" data-i18n="shell.modal.title">退出登录</div>' +
    '<div class="shell-modal-desc" data-i18n="shell.modal.desc">确定要退出当前账号吗？</div>' +
    '<div class="shell-modal-actions">' +
      '<button type="button" class="shell-btn" data-confirm="cancel" data-i18n="shell.modal.cancel">取消</button>' +
      '<button type="button" class="shell-btn danger" data-confirm="ok" data-i18n="shell.modal.confirm">确认退出</button>' +
    '</div>' +
  '</div>';
document.body.appendChild(logoutModal);
/* 注入完成：按当前语言置值静态文本 + 渲染用户区 */
applyI18n();
renderUserUI();
logoutModal.addEventListener('click', e => {
  if (e.target === logoutModal) logoutModal.classList.remove('open');
  const btn = e.target.closest('[data-confirm]');
  if (!btn) return;
  if (btn.dataset.confirm === 'ok'){
    try{ localStorage.removeItem(USER_KEY); }catch(e){}
    location.href = '登录.html';
  } else {
    logoutModal.classList.remove('open');
  }
});
function openLogoutConfirm(){ logoutModal.classList.add('open'); }

/* ---------- 语言切换：下拉选择 + 就地更新（不重注入顶栏，避免主题按钮丢监听） ----------
   #shellLang 显示当前语言全名，点击展开下拉（中文 / English），选中 → setLang
   写库 + applyStatic + 广播 wv:lang。外壳侧 wv:lang 只需重刷静态文本与用户区。 */
if (window.I18N){
  function syncLangDrop(){
    const drop = document.getElementById('shellLangDrop');
    if (!drop) return;
    drop.querySelectorAll('[data-lang]').forEach(b => b.classList.toggle('active', b.dataset.lang === I18N.lang));
  }
  syncLangDrop();
  document.addEventListener('click', e => {
    const wrap = document.getElementById('shellLangWrap');
    const drop = document.getElementById('shellLangDrop');
    const lb = e.target.closest('#shellLang');
    if (lb && wrap && drop){
      e.stopPropagation();
      const open = drop.classList.toggle('open');
      if (open){
        const ad = document.getElementById('shellDrop');
        if (ad) ad.classList.remove('open');          // 关闭头像下拉
      }
      return;
    }
    const opt = e.target.closest('#shellLangDrop [data-lang]');
    if (opt && drop){
      e.stopPropagation();
      I18N.setLang(opt.dataset.lang);
      drop.classList.remove('open');
      return;
    }
    if (drop) drop.classList.remove('open');
  });
  document.addEventListener('wv:lang', () => { applyI18n(); renderUserUI(); syncLangDrop(); });
}

})();
