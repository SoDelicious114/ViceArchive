'use strict';
const $ = (s) => document.querySelector(s);
const $$ = (s) => Array.from(document.querySelectorAll(s));
const api = window.vice;

const esc = (s) =>
  String(s ?? '').replace(/[&<>"']/g, (a) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[a]));

function ico(name, n = 17, w = 1.9) {
  const shapes = ICONS[name] || ICONS.CircleHelp;
  return (
    '<svg width="' + n + '" height="' + n + '" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="' +
    w + '" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">' +
    shapes.map(([tag, a]) => '<' + tag + ' ' + Object.entries(a).map(([k, v]) => k + '="' + v + '"').join(' ') + '/>').join('') +
    '</svg>'
  );
}

const navSq = (iconName, color) => '<span class="navSq" style="--sq:' + color + '">' + ico(iconName, 14, 2.1) + '</span>';
const rowSq = (iconName, color, soft = false) =>
  '<span class="rowSq' + (soft ? ' soft' : '') + '" style="--sq:' + color + '">' + ico(iconName, 16, 2) + '</span>';
const btn = (a, text, icon = '', cls = 'btn', extra = '') =>
  '<button class="' + cls + '" data-a="' + esc(a) + '" ' + extra + '>' + (icon ? ico(icon, 15) : '') + text + '</button>';
const ib = (a, icon, title, cls = 'icon') =>
  btn(a, '', icon, cls, 'title="' + esc(title) + '" aria-label="' + esc(title) + '"');
const pad = (n) => String(n).padStart(2, '0');
const num = (n) => Number(n ?? 0).toLocaleString('zh-CN');
const opt = (v, text, s) =>
  '<option value="' + esc(v) + '" ' + (String(v) === String(s) ? 'selected' : '') + '>' + esc(text) + '</option>';
const input = (id, type, value, extra = '') =>
  '<input id="' + id + '" type="' + type + '" value="' + esc(value) + '" ' + extra + '>';

function fmtDate(ms, full = false) {
  if (!ms) return '—';
  const d = new Date(ms);
  return (
    (full ? d.getFullYear() + '-' : '') +
    pad(d.getMonth() + 1) + '-' + pad(d.getDate()) + ' ' +
    pad(d.getHours()) + ':' + pad(d.getMinutes()) +
    (full ? ':' + pad(d.getSeconds()) : '')
  );
}

const NAV_ITEMS = {
  saves: ['所有存档', 'FolderOpen', '#007aff'],
  home: ['存档概览', 'LayoutDashboard', '#5856d6'],
  finance: ['资产与银行', 'Wallet', '#34c759'],
  chars: ['角色与外貌', 'Heart', '#ff2d55'],
  rpg: ['属性与专精', 'Zap', '#ff9500'],
  vehicles: ['个人载具库', 'Car', '#af52de'],
  weapons: ['武器军械库', 'Crosshair', '#ff3b30'],
  inventory: ['随身与弹药', 'PackageOpen', '#30b0c7'],
  wardrobe: ['衣柜与纹身', 'Shirt', '#32ade6'],
  world: ['世界与剧情', 'Compass', '#00c7be'],
  stats: ['生涯统计', 'ChartNoAxesCombined', '#0071e3'],
  blocks: ['底层数据块', 'FileCode', '#8e8e93'],
  backup: ['备份与还原', 'History', '#ff9f0a'],
};

const ACCT_STYLE = {
  wallet: { color: '#5856d6', icon: 'Wallet', desc: '随身折叠皮夹 · 街头与零售直接消费' },
  pocket: { color: '#34c759', icon: 'Coins', desc: '随身零钱袋 · 便利店与摊贩快捷直付' },
  checking: { color: '#0071e3', icon: 'Store', desc: '手机银行活期支票 · 购车与改车行刷卡结算' },
  savings: { color: '#ff9500', icon: 'ShieldCheck', desc: '手机银行独立储蓄 · 5 阶大额存款体系' },
  safe: { color: '#af52de', icon: 'Archive', desc: '安全屋床头保险箱与藏匿袋现金储备' },
};

const SAFE_SLOT_HARD_CAP = 25000000;

let appVer = '2.1.0';
let versionInfo = { current: '2.1.0', base: '2.1.0', prepared: null };
let updateOffer = null;
let backupRootPath = '独立外部备份目录';
let dict = null;
let scanData = { groups: [], total: 0, game: 'unknown', defaultHint: '' };
let db = null;

let view = 'saves';
let charTab = 'lucia';
let ownerFilter = 'all';
let catFilter = '全部';
let wardSub = 'items';
let worldSub = 'env';
let blockKindFilter = 'all';
let query = '';
let saveQuery = '';
let bringVehOnTeleport = true;
let allowRuntimeCashCap = false;
let page = 0;
const PAGE_LIMIT = 40;

let pending = new Map();
let cardCache = new Map();
let toastTimer = null;
let busy = false;
let draft = null;

const G = (key, orig) => (pending.has(key) ? pending.get(key).value : orig);

function emptyState(title, sub = '', icon = 'CircleCheck', act = '') {
  return (
    '<div class="emptyState">' +
    ico(icon, 34, 1.5) +
    '<h3>' + esc(title) + '</h3>' +
    (sub ? '<p>' + esc(sub) + '</p>' : '') +
    (act ? '<div style="margin-top:8px">' + act + '</div>' : '') +
    '</div>'
  );
}

function toast(text) {
  clearTimeout(toastTimer);
  const el = $('#toast');
  el.textContent = text;
  el.classList.add('open');
  toastTimer = setTimeout(() => el.classList.remove('open'), 3600);
}

function viewHasDirty(v) {
  for (const k of pending.keys()) {
    if (v === 'home' && k === 'title') return true;
    if (
      v === 'finance' &&
      (k.startsWith('wallet:') ||
        k.startsWith('account:') ||
        k.startsWith('bank_unfreeze:') ||
        k.startsWith('bank_unlock_tiers:'))
    )
      return true;
    if (
      v === 'chars' &&
      (k.startsWith('metab:') ||
        k === 'player:activeProtagonist' ||
        k === 'player:health' ||
        k === 'player:armor' ||
        k.endsWith(':weightOffset'))
    )
      return true;
    if (v === 'rpg' && k.startsWith('rpg:') && !k.endsWith(':weightOffset')) return true;
    if (
      v === 'vehicles' &&
      (k.startsWith('plate:') || k.startsWith('pv:') || k.startsWith('replace_pv:') || k.startsWith('veh_mod:'))
    )
      return true;
    if (v === 'weapons' && k.startsWith('weapon:')) return true;
    if (v === 'inventory' && k.startsWith('item:')) return true;
    if (v === 'wardrobe' && (k.startsWith('wardrobe:') || k === 'unlock_shops:all')) return true;
    if (v === 'world' && (k.startsWith('clock:') || k === 'player:coords' || k === 'clear_heat:all')) return true;
    if (v === 'stats' && k.startsWith('stat:')) return true;
    if (v === 'blocks' && k.startsWith('raw_block:')) return true;
  }
  return false;
}

function stage(key, raw, value, name, desc, quiet = false) {
  if (raw !== null && JSON.stringify(raw) === JSON.stringify(value)) pending.delete(key);
  else pending.set(key, { value, name, desc });
  if (!quiet) sync();
}

function sync() {
  api.window(pending.size ? 'dirty' : 'clean');
  shell();
}

function shell() {
  const night = document.documentElement.classList.contains('night');
  const navEntry = (k) => {
    const [label, icon, sq] = NAV_ITEMS[k];
    const disabled = !db && k !== 'saves' ? 'disabled' : '';
    return (
      '<button class="navItem ' + (k === view ? 'active' : '') + '" data-a="go:' + k + '" ' + disabled + '>' +
      navSq(icon, sq) +
      '<span class="ell">' + esc(label) + '</span>' +
      (viewHasDirty(k) ? '<i class="navdot"></i>' : '') +
      '</button>'
    );
  };
  const cap = (s) => '<div class="navcap">' + esc(s) + '</div>';

  $('#nav').innerHTML =
    navEntry('saves') +
    navEntry('home') +
    cap('角色与资产') +
    ['finance', 'chars', 'rpg'].map(navEntry).join('') +
    cap('车库与装备') +
    ['vehicles', 'weapons', 'inventory', 'wardrobe'].map(navEntry).join('') +
    cap('世界与系统') +
    ['world', 'stats', 'blocks', 'backup'].map(navEntry).join('');

  const subText = db ? esc(db.slotId || db.verName) + ' · 完成度 ' + db.completionPct + '%' : 'GTA VI v1.0.2.1 · VODKA';
  $('#sidefoot').innerHTML =
    '<button data-a="settings">' +
    navSq('Settings2', '#8e8e93') +
    '<div class="grow ell"><b style="font-size:12.8px;font-weight:580">设置与软件更新</b><small class="ell">' + subText + '</small></div>' +
    (versionInfo?.prepared ? '<span class="badge blue">待重启</span>' : ico('ChevronRight', 15)) +
    '</button>';

  const isWarn = (db?.game || scanData.game) === 'running';
  const gState = isWarn ? '游戏运行中 · 保存前请退出' : '可安全读写';
  const ctxPill =
    db && view !== 'saves'
      ? '<button class="saveContextPill" data-a="go:saves" title="点击切换存档槽位（当前路径：' +
        esc(db.source) +
        '）">' +
        esc(db.slotId) +
        ' · ' +
        esc(G('title', db.title)) +
        '</button>'
      : '';

  $('#head').innerHTML =
    '<div class="headLeft">' +
    '<h1>' + esc(NAV_ITEMS[view][0]) + '</h1>' +
    ctxPill +
    '</div>' +
    '<div class="headRight">' +
    '<span class="statusDot ' + (isWarn ? 'warn' : '') + '">' + gState + '</span>' +
    (db && view !== 'saves' ? ib('refresh', 'RefreshCw', '从磁盘重新加载当前存档') : '') +
    (pending.size ? btn('discardAllConfirm', '撤销', 'RotateCcw', 'btn') : '') +
    btn(
      'review',
      pending.size ? '保存更改 (' + pending.size + ')' : '已同步',
      pending.size ? 'Save' : 'Check',
      'blue',
      pending.size ? '' : 'disabled'
    ) +
    '<span class="winSep"></span>' +
    ib('theme', night ? 'Sun' : 'Moon', night ? '切换浅色外观' : '切换深色外观', 'winBtn') +
    ib('min', 'Minus', '最小化', 'winBtn') +
    ib('max', 'Square', '最大化 / 还原', 'winBtn') +
    ib('close', 'X', '关闭', 'winBtn closeBtn') +
    '</div>';
}

function modal(title, body, foot = '', wide = false) {
  $('#layer').innerHTML =
    '<div class="sheet ' + (wide ? 'wide' : '') + '" role="dialog" aria-modal="true">' +
    '<div class="sheetHead"><h2>' + esc(title) + '</h2>' + ib('dismiss', 'X', '关闭') + '</div>' +
    '<div class="sc">' + body + '</div>' +
    (foot ? '<footer>' + foot + '</footer>' : '') +
    '</div>';
  $('main').inert = true;
  $('#side').inert = true;
}

const modalButtons = (act, okLabel = '加入更改') => btn('dismiss', '取消', '', 'btn') + btn(act, okLabel, '', 'blue');

function dismiss() {
  draft = null;
  $('#layer').innerHTML = '';
  $('main').inert = false;
  $('#side').inert = false;
}

async function request(action, payload = null, waitText = '正在处理…') {
  if (busy && action !== 'card') return null;
  if (action !== 'card') {
    busy = true;
    $('#wait span').textContent = waitText;
    $('#wait').hidden = false;
  }
  try {
    const r = await api.call(action, payload);
    if (r?.error) throw new Error(r.error);
    return r?.value;
  } finally {
    if (action !== 'card') {
      busy = false;
      $('#wait').hidden = true;
    }
  }
}

function move(nextView) {
  view = nextView;
  page = 0;
  query = '';
  catFilter = '全部';
  draw();
  $('#body').scrollTop = 0;
}

function segControl(items, currentVal, actionPrefix) {
  return (
    '<div class="seg">' +
    items
      .map(
        ([val, label]) =>
          '<button class="' + (String(val) === String(currentVal) ? 'on' : '') + '" data-a="' + esc(actionPrefix + ':' + val) + '">' +
          esc(label) +
          '</button>'
      )
      .join('') +
    '</div>'
  );
}

function pagerBar(totalItems, curPage) {
  const totalPages = Math.max(1, Math.ceil(totalItems / PAGE_LIMIT));
  if (totalPages <= 1) return '';
  return (
    '<div class="pager">' +
    btn('page:' + (curPage - 1), '上一页', 'ChevronLeft', 'btn', curPage <= 0 ? 'disabled' : '') +
    '<span>第 ' + (curPage + 1) + ' / ' + totalPages + ' 页（共 ' + num(totalItems) + ' 项）</span>' +
    btn('page:' + (curPage + 1), '下一页', 'ChevronRight', 'btn', curPage >= totalPages - 1 ? 'disabled' : '') +
    '</div>'
  );
}

// ===========================================================================
// 金融有效状态计算器 (支持解冻、5阶扩容与多槽安全上限)
// ===========================================================================
function getEffectiveFinance(who) {
  const fin = db?.finances?.[who];
  if (!fin) {
    return {
      bankInitialized: false,
      bankFrozen: false,
      allBankTiersUnlocked: false,
      unfreezeStaged: false,
      unlockTiersStaged: false,
      totalCash: 0,
      totalVanillaCap: 0,
      accounts: [],
      menyooRuntime: { present: false, keepCustomCaps: false, customCashCap: SAFE_SLOT_HARD_CAP, customSavingsCap: 0 },
    };
  }
  const unfreezeStaged = Boolean(G('bank_unfreeze:' + who, false));
  const unlockTiersStaged = Boolean(G('bank_unlock_tiers:' + who, false));
  const effBankFrozen = Boolean(fin.bankFrozen && !unfreezeStaged && !unlockTiersStaged);
  const effBankInit = Boolean(fin.bankInitialized || unlockTiersStaged);
  const effAllTiers = Boolean(fin.allBankTiersUnlocked || unlockTiersStaged);

  const accounts = fin.accounts.map((a) => {
    const isBank = a.key === 'checking' || a.key === 'savings';
    const effInit = Boolean(a.initialized || (isBank && unlockTiersStaged));
    const effVanillaCap = isBank && unlockTiersStaged ? a.maxVanillaCap : a.vanillaCap;
    const effUnlockedTiers = isBank && unlockTiersStaged ? a.totalTiers : a.unlockedTiers;
    const effSlotCnt = isBank && unlockTiersStaged ? 5 : Math.max(1, a.slots?.length || 1);
    const effSafeHardCap = effInit ? effSlotCnt * SAFE_SLOT_HARD_CAP : 0;
    const akey = 'account:' + who + ':' + a.key;
    const stagedSpec = pending.get(akey)?.value;
    const effAmount = stagedSpec !== undefined ? Number(stagedSpec.amount ?? stagedSpec) : a.amount;
    const effFrozen = Boolean(isBank && effBankFrozen);
    const maxInputAllowed = !effInit
      ? 0
      : allowRuntimeCashCap
      ? effSafeHardCap
      : a.hasDynamicVault
      ? Math.max(effVanillaCap, SAFE_SLOT_HARD_CAP)
      : effVanillaCap;
    return {
      ...a,
      akey,
      effInit,
      effFrozen,
      effAmount,
      effVanillaCap,
      effUnlockedTiers,
      effSafeHardCap,
      maxInputAllowed,
      dirty: pending.has(akey) || (isBank && (unfreezeStaged || unlockTiersStaged)),
      effAtCap: Boolean(effInit && effVanillaCap > 0 && effAmount >= effVanillaCap),
      effOverVanilla: Boolean(effInit && effVanillaCap > 0 && effAmount > effVanillaCap),
    };
  });

  return {
    ...fin,
    bankInitialized: effBankInit,
    bankFrozen: effBankFrozen,
    allBankTiersUnlocked: effAllTiers,
    unfreezeStaged,
    unlockTiersStaged,
    totalCash: accounts.reduce((acc, x) => acc + x.effAmount, 0),
    totalVanillaCap: accounts.reduce((acc, x) => acc + (x.effInit && x.effVanillaCap > 0 ? x.effVanillaCap : 0), 0),
    accounts,
  };
}

function fmtElapsedMs(ms) {
  if (!ms || ms <= 0) return '当前驻留 / 活跃基准';
  const mins = Math.round(ms / 60000);
  if (mins < 60) return '距上次刷新 ' + Math.max(1, mins) + ' 分钟';
  return '距上次刷新 ' + (ms / 3600000).toFixed(1) + ' 小时';
}

function getEffectiveWorldState() {
  const wp = db?.worldProgress || {
    completionPct: db?.completionPct || 0,
    shops: { luciaUnlocked: 0, luciaTotal: 1624, jasonUnlocked: 0, jasonTotal: 1453, allUnlocked: false },
    heat: { crimeRecordCount: 0, totalRegionalHeat: 0, regions: [] },
    missions: { recordedCount: 0, totalCatalog: 0, list: [] },
    roster: [],
  };
  const shopsStaged = Boolean(G('unlock_shops:all', false));
  const heatCleared = Boolean(G('clear_heat:all', false));
  const lTot = wp.shops.luciaTotal || 1624;
  const jTot = wp.shops.jasonTotal || 1453;
  const lUnl = shopsStaged ? lTot : wp.shops.luciaUnlocked;
  const jUnl = shopsStaged ? jTot : wp.shops.jasonUnlocked;
  const allUnl = Boolean(wp.shops.allUnlocked || shopsStaged);
  const crimeCnt = heatCleared ? 0 : wp.heat.crimeRecordCount;
  const totalHeat = heatCleared ? 0 : wp.heat.totalRegionalHeat;
  const regions = (wp.heat.regions || []).map((r) => ({ ...r, effHeat: heatCleared ? 0 : r.heatValue }));
  return { wp, shopsStaged, heatCleared, lUnl, lTot, jUnl, jTot, shopsUnlocked: lUnl + jUnl, shopsTotal: lTot + jTot, allUnl, crimeCnt, totalHeat, regions };
}

// ===========================================================================
// 页面 1: 所有存档 (macOS Sequoia Finder / System Settings List)
// ===========================================================================
function renderSavesFinder() {
  const words = saveQuery.trim().toLowerCase().split(/\s+/).filter(Boolean);
  const matchFn = (txt) => !words.length || words.every((w) => txt.toLowerCase().includes(w));

  const groupsHtml = scanData.groups
    .map((g) => {
      const slots = g.slots.filter((s) =>
        matchFn([g.account, g.dir, s.slotId, s.verName, s.title, s.slotFolder].join(' '))
      );
      if (!slots.length) return '';
      const rows = slots
        .map((s) => {
          const isCur = db && db.source === s.verDir && db.hash === s.hash;
          const sqColor = !s.isStory ? '#8e8e93' : s.isAuto ? '#5856d6' : '#007aff';
          const sqIcon = !s.isStory ? 'Lock' : s.isAuto ? 'FileClock' : 'Save';
          const actionCtrl = !s.isStory
            ? '<span class="badge">系统配置保护</span>'
            : isCur
            ? btn('go:home', '正在编辑', 'Check', 'tinted')
            : btn('openSave:' + encodeURIComponent(s.verDir), '打开', '', 'btn');

          return (
            '<div class="insetRow withIcon">' +
            '<div class="rowLead">' +
            rowSq(sqIcon, sqColor) +
            '<div class="rowText">' +
            '<div class="rowTitle">' +
            '<b>' + esc(s.title) + '</b>' +
            '<span class="badge">' + esc(s.slotId) + ' · ' + esc(s.verName) + '</span>' +
            (s.isStory ? '<span class="badge blue">完成度 ' + s.completionPct + '%</span>' : '') +
            '</div>' +
            '<small>保存于 ' + fmtDate(s.mtime, true) + ' · 存档包 ' + (s.fileSize / 1024).toFixed(1) + ' KB · 明文 ' + (s.jsavSize / 1024).toFixed(0) + ' KB</small>' +
            '</div>' +
            '</div>' +
            '<div class="rowCtrl">' +
            (s.checksumOk
              ? '<span class="badge good">' + ico('ShieldCheck', 13) + ' 签名校验通过</span>'
              : '<span class="badge bad">校验异常</span>') +
            actionCtrl +
            '</div>' +
            '</div>'
          );
        })
        .join('');

      return (
        '<section class="groupSection">' +
        '<div class="groupHead">' +
        '<h3>账户存档库 · ' + esc(g.account) + '</h3>' +
        '<div style="display:flex;align-items:center;gap:8px">' +
        btn('copyPath:' + encodeURIComponent(g.dir), '复制路径', 'Copy', 'link') +
        btn('openFolder:' + encodeURIComponent(g.dir), '在资源管理器中显示', 'FolderOpen', 'link') +
        '</div>' +
        '</div>' +
        '<div class="insetGroup">' + rows + '</div>' +
        '<div class="groupFoot">' + esc(g.dir) + '</div>' +
        '</section>'
      );
    })
    .join('');

  return (
    '<div class="canvas">' +
    '<div class="filterBar">' +
    '<div class="searchBox">' +
    ico('Search', 16) +
    input('saveQuery', 'search', saveQuery, 'placeholder="搜索存档标题、槽位号 (SARC0001 / SARC0015) 或版本号 (Ctrl+F)…"') +
    '</div>' +
    btn('rescan', '重新扫描', 'RefreshCw', 'btn') +
    btn('chooseDir', '选择目录…', 'FolderOpen', 'blue') +
    '</div>' +
    (pending.size
      ? '<div class="insetGroup"><div class="insetRow"><div class="rowLead">' +
        rowSq('CircleAlert', '#ff9500') +
        '<div class="rowText"><div class="rowTitle"><b>当前有 ' + pending.size + ' 项修改尚未写入磁盘</b></div><small>切换存档槽位前，请先点击右上角「保存更改」或「撤销」。</small></div></div>' +
        '<div class="rowCtrl">' + btn('review', '查看并保存', 'Save', 'blue') + '</div></div></div>'
      : '') +
    (groupsHtml ||
      emptyState(
        scanData.groups.length ? '未找到匹配的存档槽位' : '未扫描到本机 GTA 6 存档',
        scanData.groups.length ? '请尝试清空或更换搜索关键词。' : '默认扫描位置：' + scanData.defaultHint + '。也可点击右上角手动选择包含文件 0 与 1 的存档目录。',
        'FolderOpen'
      )) +
    '</div>'
  );
}

// ===========================================================================
// 页面 2: 存档概览 (Apple Overview Bento + Quick Tuning)
// ===========================================================================
function renderHome() {
  const curTitle = G('title', db.title);
  const curWho = G('player:activeProtagonist', db.player.activeProtagonist);
  const whoZh = curWho === 'lucia' ? '露西亚' : '杰森';
  const hr = G('clock:hour', db.clock.hour);
  const mn = G('clock:minute', db.clock.minute);
  const yr = G('clock:year', db.clock.year);
  const mo = G('clock:month', db.clock.month);
  const dy = G('clock:day', db.clock.day);
  const seasonHash = G('clock:seasonHash', db.clock.seasonHash);
  const seasonObj = dict.seasons?.find((s) => s.hash === seasonHash);
  const seasonLabel = seasonObj ? seasonObj.name.split(' ')[0] : '动态季节';

  const hp = G('player:health', db.player.health);
  const ap = G('player:armor', db.player.armor);
  const lFin = getEffectiveFinance('lucia');
  const jFin = getEffectiveFinance('jason');
  const ws = getEffectiveWorldState();
  const lastBak = db.backups[0];

  const actionRow = (act, icon, color, title, sub, rightBadge = '') =>
    '<button class="insetRow withIcon" data-a="' + esc(act) + '">' +
    '<div class="rowLead">' +
    rowSq(icon, color) +
    '<div class="rowText"><div class="rowTitle"><b>' + esc(title) + '</b>' + rightBadge + '</div><small>' + esc(sub) + '</small></div>' +
    '</div>' +
    '<div class="rowCtrl">' + ico('ChevronRight', 16) + '</div>' +
    '</button>';

  return (
    '<div class="canvas">' +
    '<section class="heroCard">' +
    '<div class="heroTop">' +
    '<div>' +
    '<div class="heroEyebrow">LEONIDA ARCHIVE · ' + esc(db.slotId) + ' / ' + esc(db.verName) + ' · 总完成度 ' + db.completionPct + '%</div>' +
    '<h2>' + esc(curTitle) + '</h2>' +
    '<div class="heroSub" style="margin-top:6px">' +
    '<span>' + ico('MapPin', 13) + ' ' + esc(db.player.landmark) + '</span>' +
    '<span>·</span>' +
    '<span>' + ico('Clock', 13) + ' ' + yr + '-' + pad(mo) + '-' + pad(dy) + ' ' + pad(hr) + ':' + pad(mn) + ' (' + esc(seasonLabel) + ')</span>' +
    '</div>' +
    '</div>' +
    '<div style="display:flex;gap:8px;flex-wrap:wrap">' +
    '<button class="heroGlassBtn" data-a="toggleProtagonist">' + ico('ArrowRightLeft', 13) + ' 操控主角：' + whoZh + '</button>' +
    '<button class="heroGlassBtn" data-a="renameTitle">' + ico('Pencil', 13) + ' 修改标题</button>' +
    '</div>' +
    '</div>' +
    '<div class="heroMetrics">' +
    '<button class="heroMetric" data-a="go:vehicles"><b>' + db.vehicles.personal.length + ' / ' + (db.vehicles.garageCap || 20) + '</b><span>个人车库登记车位</span></button>' +
    '<button class="heroMetric" data-a="go:weapons"><b>' + db.summary.weaponCount + ' 把</b><span>随身与枪柜武器</span></button>' +
    '<button class="heroMetric" data-a="go:inventory"><b>' + db.summary.itemCount + ' 项</b><span>背包与弹药储备</span></button>' +
    '<button class="heroMetric" data-a="go:wardrobe"><b>' + num(ws.shopsUnlocked) + ' / ' + num(ws.shopsTotal) + '</b><span>全州商店商品已解锁</span></button>' +
    '</div>' +
    '</section>' +

    '<section class="bento3">' +
    '<button class="bentoCard" data-a="openFinanceChar:lucia">' +
    '<small>露西亚 · 账户总净资产</small>' +
    '<strong>$' + num(lFin.totalCash) + '</strong>' +
    '<span class="bentoMeta">当前原版总额度 $' + num(lFin.totalVanillaCap) + ' · ' +
    (lFin.bankFrozen ? '银行剧情冻结中' : lFin.allBankTiersUnlocked ? '5 阶银行已满额开放' : '可扩容至 $400万+') +
    '</span>' +
    '</button>' +
    '<button class="bentoCard" data-a="openFinanceChar:jason">' +
    '<small>杰森 · 账户总净资产</small>' +
    '<strong>$' + num(jFin.totalCash) + '</strong>' +
    '<span class="bentoMeta">当前原版总额度 $' + num(jFin.totalVanillaCap) + ' · ' +
    (jFin.allBankTiersUnlocked ? '5 阶银行已满额开放' : jFin.bankInitialized ? '银行已开通' : '可一键开通 5 阶银行') +
    '</span>' +
    '</button>' +
    '<button class="bentoCard" data-a="go:chars">' +
    '<small>体征与护甲 · ' + whoZh + '</small>' +
    '<strong>' + Math.round(hp) + ' HP · ' + Math.round(ap) + ' AP</strong>' +
    '<span class="bentoMeta">官方标准生命上限 200 (强化 250) · 满护甲 150</span>' +
    '</button>' +
    '</section>' +

    '<section class="groupSection">' +
    '<div class="groupHead"><h3>一键快捷调优</h3></div>' +
    '<div class="insetGroup">' +
    actionRow(
      'quickMaxFinance',
      'Wallet',
      '#34c759',
      '解冻并拉满双主角 5 阶银行与随身资金',
      '解除剧情银行冻结，开通支票 $2,005,000 + 储蓄 $2,000,000 全 5 阶上限并安全填满全部账户'
    ) +
    actionRow(
      'quickMaxVitalsRpg',
      'Zap',
      '#ff9500',
      '双主角满血满护甲与全属性满级',
      '生命升至 200、防弹护甲升至 150，双主角全部核心专精属性满级并清零疲劳黑眼圈'
    ) +
    actionRow(
      'quickMaxAmmo',
      'PackageOpen',
      '#30b0c7',
      '按游戏携带上限补满全系枪械弹药',
      '依据官方武器袋单格真实上限，补满露西亚与杰森随身携带的全部弹药'
    ) +
    actionRow(
      'quickUnlockShops',
      'Store',
      '#32ade6',
      '一键解锁全州 3,077 项商店服饰、纹身与改装目录',
      '开放双主角全部服装店、纹身馆与改车工坊限制条目',
      ws.allUnl ? '<span class="badge good">已全部解锁</span>' : '<span class="badge blue">' + num(ws.shopsUnlocked) + ' / ' + num(ws.shopsTotal) + '</span>'
    ) +
    actionRow(
      'quickClearHeat',
      'ShieldCheck',
      '#00c7be',
      '清空全州犯罪案底并重置八大辖区态势计时',
      '清零五类犯罪追缉档案，并将罪恶城、礁岛群、草河沼泽等已探索辖区态势计时复位',
      ws.crimeCnt === 0 ? '<span class="badge good">0 条犯罪案底</span>' : '<span class="badge amber">' + ws.crimeCnt + ' 条活跃案底</span>'
    ) +
    '</div>' +
    '</section>' +

    '<section class="groupSection">' +
    '<div class="groupHead"><h3>存档位置与安全快照</h3></div>' +
    '<div class="insetGroup">' +
    '<div class="insetRow withIcon">' +
    '<div class="rowLead">' +
    rowSq('FolderOpen', '#007aff') +
    '<div class="rowText"><div class="rowTitle"><b>当前存档目录</b></div><small class="ell" title="' + esc(db.source) + '">' + esc(db.source) + '</small></div>' +
    '</div>' +
    '<div class="rowCtrl">' +
    btn('copyPath:' + encodeURIComponent(db.source), '复制路径', 'Copy', 'btn') +
    btn('openFolder:source', '打开目录', 'Folder', 'btn') +
    '</div>' +
    '</div>' +
    '<div class="insetRow withIcon">' +
    '<div class="rowLead">' +
    rowSq('History', '#ff9f0a') +
    '<div class="rowText"><div class="rowTitle"><b>外部隔离自动备份库</b></div><small>' +
    (lastBak ? '最近快照：' + fmtDate(lastBak.time, true) + '（共 ' + db.backups.length + ' 份快照）' : '每次写入前均自动在外部备份库生成无损快照') +
    '</small></div>' +
    '</div>' +
    '<div class="rowCtrl">' +
    btn('createBackupNow', '创建快照', 'Plus', 'btn') +
    btn('go:backup', '管理备份', '', 'tinted') +
    '</div>' +
    '</div>' +
    '</div>' +
    '</section>' +
    '</div>'
  );
}

// ===========================================================================
// 页面 3: 资产与银行 (Apple Wallet & macOS Storage Bar)
// ===========================================================================
function renderFinance() {
  const lFin = getEffectiveFinance('lucia');
  const jFin = getEffectiveFinance('jason');
  const fin = charTab === 'lucia' ? lFin : jFin;
  const whoZh = charTab === 'lucia' ? '露西亚 (Lucia)' : '杰森 (Jason)';
  const denom = Math.max(fin.totalVanillaCap, fin.totalCash, 40000);

  const segsHtml = fin.accounts
    .filter((a) => a.effAmount > 0)
    .map((a) => {
      const st = ACCT_STYLE[a.key] || ACCT_STYLE.wallet;
      const pct = Math.max(1.2, Math.min(100, (a.effAmount / denom) * 100));
      return '<div class="storageSeg" style="width:' + pct.toFixed(2) + '%;background:' + st.color + '" title="' + esc(a.name + ': $' + num(a.effAmount)) + '"></div>';
    })
    .join('');

  const legendHtml = fin.accounts
    .map((a) => {
      const st = ACCT_STYLE[a.key] || ACCT_STYLE.wallet;
      return '<span class="legendDot"><i style="background:' + st.color + '"></i>' + esc(a.name) + ' <b>$' + num(a.effAmount) + '</b></span>';
    })
    .join('');

  const acctRows = fin.accounts
    .map((ac) => {
      const st = ACCT_STYLE[ac.key] || ACCT_STYLE.wallet;
      const isBank = ac.key === 'checking' || ac.key === 'savings';
      const dispCap = ac.hasDynamicVault && !allowRuntimeCashCap
        ? Math.max(ac.effVanillaCap, SAFE_SLOT_HARD_CAP)
        : allowRuntimeCashCap
        ? ac.effSafeHardCap
        : ac.effVanillaCap;

      let tierDotsHtml = '';
      if (isBank) {
        const dots = [];
        for (let t = 1; t <= 5; t++) {
          const cls = ac.effFrozen ? 'frozen' : t <= ac.effUnlockedTiers ? 'on' : '';
          dots.push('<i class="' + cls + '"></i>');
        }
        tierDotsHtml = '<span class="tierDots" title="银行阶位 ' + ac.effUnlockedTiers + ' / 5">' + dots.join('') + '</span>';
      }

      let statusBadge = '';
      if (!ac.effInit) statusBadge = '<span class="badge">尚未开通</span>';
      else if (ac.effFrozen) statusBadge = '<span class="badge bad">' + ico('Lock', 11) + ' 剧情冻结</span>';
      else if (ac.effOverVanilla) statusBadge = '<span class="badge amber">扩展额度</span>';
      else if (ac.effAtCap) statusBadge = '<span class="badge good">已达上限</span>';
      else if (isBank) statusBadge = '<span class="badge blue">' + ac.effUnlockedTiers + ' / 5 阶</span>';

      const barPct = !ac.effInit || dispCap <= 0 ? 0 : Math.min(100, (ac.effAmount / dispCap) * 100);
      const barCls = ac.effOverVanilla ? 'capped' : barPct >= 99.9 ? 'full' : '';

      return (
        '<div class="insetRow withIcon ' + (ac.dirty ? 'dirty' : '') + '">' +
        '<div class="rowLead">' +
        rowSq(st.icon, st.color) +
        '<div class="rowText">' +
        '<div class="rowTitle">' +
        '<b>' + esc(ac.name) + '</b>' +
        tierDotsHtml +
        statusBadge +
        '</div>' +
        '<small>' +
        esc(st.desc) +
        (ac.effInit
          ? ' · 当前上限 $' + num(dispCap) + (isBank && !fin.allBankTiersUnlocked ? '（解锁 5 阶可达 $' + num(ac.maxVanillaCap) + '）' : '')
          : ' · 点击右侧开通即可解锁全 5 阶账户容量') +
        '</small>' +
        (ac.effInit ? '<div class="thinBar ' + barCls + '"><i style="width:' + barPct.toFixed(1) + '%"></i></div>' : '') +
        '</div>' +
        '</div>' +
        '<div class="rowCtrl">' +
        (!ac.effInit
          ? btn('unlockAllBankTiers:' + charTab, '开通 5 阶账户', 'Unlock', 'tinted')
          : '<div class="moneyField"><span>$</span><input type="number" min="0" max="' +
            ac.maxInputAllowed +
            '" step="1000" value="' +
            ac.effAmount +
            '" data-acct="' +
            charTab +
            ':' +
            ac.key +
            '"></div>' +
            btn('fillAcctVanilla:' + charTab + ':' + ac.key, '填满', '', 'btn') +
            (isBank || (ac.slots && ac.slots.length > 1)
              ? ib('inspectAcctSlots:' + charTab + ':' + ac.key, 'Info', '查看分阶储蓄槽明细')
              : '')) +
        '</div>' +
        '</div>'
      );
    })
    .join('');

  return (
    '<div class="canvas">' +
    '<div class="segBar">' +
    segControl(
      [
        ['lucia', '露西亚 Lucia · $' + num(lFin.totalCash)],
        ['jason', '杰森 Jason · $' + num(jFin.totalCash)],
      ],
      charTab,
      'charTab'
    ) +
    '<div style="display:flex;gap:8px;flex-wrap:wrap">' +
    (fin.bankFrozen || !fin.allBankTiersUnlocked
      ? btn(
          'unlockAllBankTiers:' + charTab,
          (fin.bankFrozen ? '解冻并' : '') + '解锁全 5 阶上限 ($400万+)',
          'Unlock',
          'tinted'
        )
      : '') +
    btn('maxAllVanillaAccounts:' + charTab, '一键填满当前角色全部上限', 'Sparkles', 'blue') +
    '</div>' +
    '</div>' +

    '<section class="walletSummary">' +
    '<div class="walletTop">' +
    '<div>' +
    '<small class="muted">' + esc(whoZh) + ' · 五大账户总净资产</small>' +
    '<div class="walletAmount">$' + num(fin.totalCash) + '</div>' +
    '</div>' +
    '<div style="display:flex;gap:8px;align-items:center;flex-wrap:wrap">' +
    (fin.bankFrozen
      ? '<span class="badge bad">' + ico('Lock', 12) + ' BuckMe 银行剧情冻结中</span>' +
        btn('unfreezeBank:' + charTab, '立即解冻银行', 'Unlock', 'red')
      : fin.allBankTiersUnlocked
      ? '<span class="badge good">' + ico('ShieldCheck', 13) + ' 5 阶银行全开 · 原版总额度 $' + num(fin.totalVanillaCap) + '</span>'
      : '<span class="badge amber">当前已解锁原版总额度 $' + num(fin.totalVanillaCap) + '</span>') +
    '</div>' +
    '</div>' +
    '<div class="storageTrack">' + segsHtml + '</div>' +
    '<div class="storageLegend">' + legendHtml + '</div>' +
    '</section>' +

    '<section class="groupSection">' +
    '<div class="groupHead"><h3>账户与存款阶位明细</h3></div>' +
    '<div class="insetGroup">' + acctRows + '</div>' +
    '<div class="groupFoot">所有存款与现金均按游戏原生分阶叶槽自动拆分写入（例如手机银行储蓄 5 阶依次为 $5,000 + $95,000 + $400,000 + $500,000 + $1,000,000 = $2,000,000），严格校验连续前序树结构。</div>' +
    '</section>' +

    '<section class="groupSection">' +
    '<div class="groupHead"><h3>高级防溢出与扩展上限</h3></div>' +
    '<div class="insetGroup">' +
    '<div class="insetRow withIcon">' +
    '<div class="rowLead">' +
    rowSq('SlidersHorizontal', '#8e8e93') +
    '<div class="rowText">' +
    '<div class="rowTitle"><b>运行时单槽 $2,500 万扩展上限模式</b>' +
    (fin.menyooRuntime?.keepCustomCaps ? '<span class="badge good">已检测到 Menyoo 扩展补丁</span>' : '') +
    '</div>' +
    '<small>默认关闭以严格遵循原版存档槽位上限；开启后允许单叶槽写入最高 $25,000,000（配合 Menyoo 内存上限补丁生效，同时杜绝 32 位整数溢出变负数）。</small>' +
    '</div>' +
    '</div>' +
    '<div class="rowCtrl">' +
    '<button class="toggle ' + (allowRuntimeCashCap ? 'on' : '') + '" data-a="toggleRuntimeCapMode" aria-label="切换运行时扩展上限模式"></button>' +
    '</div>' +
    '</div>' +
    '</div>' +
    '</section>' +
    '</div>'
  );
}

// ===========================================================================
// 页面 4: 角色与外貌 (Vitals 200/150 Caps + Physique + Tattoos + Outfits)
// ===========================================================================
function renderChars() {
  const curWho = G('player:activeProtagonist', db.player.activeProtagonist);
  const hp = G('player:health', db.player.health);
  const ap = G('player:armor', db.player.armor);
  const whoZh = charTab === 'lucia' ? '露西亚 (Lucia)' : '杰森 (Jason)';
  const app = db.appearance[charTab] || { c37Index: charTab === 'lucia' ? 0 : 1, fat: 0, muscle: 0, physiqueTone: 0, energyPool: 1000, staminaPool: 2000, tattoos: [], outfits: [] };
  const rpgChar = db.rpg[charTab] || { c30Index: charTab === 'lucia' ? 0 : 1, weightOffset: 0 };

  const fat = G('metab:' + app.c37Index + ':fat', app.fat);
  const muscle = G('metab:' + app.c37Index + ':muscle', app.muscle);
  const tone = G('metab:' + app.c37Index + ':physiqueTone', app.physiqueTone);
  const woff = G('rpg:' + rpgChar.c30Index + ':weightOffset', rpgChar.weightOffset);
  const energy = G('metab:' + app.c37Index + ':energyPool', app.energyPool);
  const stamina = G('metab:' + app.c37Index + ':staminaPool', app.staminaPool);

  const metabSliderRow = (title, sub, fld, val, min, max, step, isWeightOff = false) => {
    const dirty = isWeightOff
      ? pending.has('rpg:' + rpgChar.c30Index + ':weightOffset')
      : pending.has('metab:' + app.c37Index + ':' + fld);
    const attr = isWeightOff
      ? 'data-weightoff="' + rpgChar.c30Index + '"'
      : 'data-metab="' + app.c37Index + ':' + fld + '"';
    const dispVal = Number(Number(val).toFixed(3));
    return (
      '<div class="insetRow ' + (dirty ? 'dirty' : '') + '">' +
      '<div class="rowText"><div class="rowTitle"><b>' + esc(title) + '</b></div><small>' + esc(sub) + '</small></div>' +
      '<div class="rowCtrl"><div class="rangeWrap">' +
      '<input type="range" min="' + min + '" max="' + max + '" step="' + step + '" value="' + dispVal + '" ' + attr + '>' +
      '<input type="number" min="' + min + '" max="' + max + '" step="' + step + '" value="' + dispVal + '" ' + attr + ' style="width:92px;text-align:center">' +
      '</div></div>' +
      '</div>'
    );
  };

  const tattoosChips = (app.tattoos || []).length
    ? '<div class="modChips" style="margin-top:6px">' +
      app.tattoos.map((t) => '<span class="modChip">' + esc(t.zone + ' · ' + t.name) + '</span>').join('') +
      '</div>'
    : '<small>当前角色身上暂无已纹刺青记录</small>';

  const outfitRows = (app.outfits || [])
    .map(
      (o) =>
        '<div class="insetRow">' +
        '<div class="rowText"><div class="rowTitle"><b>' + esc(o.name) + '</b><span class="badge">' + o.pieceCount + ' 件服饰单品</span></div>' +
        '<small>' +
        esc(o.pieces.slice(0, 4).map((p) => p.name).join(' · ') || '基础装束槽') +
        (o.pieces.length > 4 ? ' 等' : '') +
        '</small></div>' +
        '<div class="rowCtrl">' + btn('inspectOutfitModal:' + charTab + ':' + o.index, '查看部件', '', 'btn') + '</div>' +
        '</div>'
    )
    .join('');

  return (
    '<div class="canvas">' +
    '<div class="segBar">' +
    segControl(
      [
        ['lucia', '露西亚 Lucia'],
        ['jason', '杰森 Jason'],
      ],
      charTab,
      'charTab'
    ) +
    '<div style="display:flex;align-items:center;gap:8px">' +
    '<span class="badge ' + (curWho === charTab ? 'good' : '') + '">' +
    (curWho === charTab ? '当前读档默认操控角色' : '当前读档操控为另一主角') +
    '</span>' +
    (curWho !== charTab ? btn('setActiveProtagonist:' + charTab, '设为读档默认主角', 'ArrowRightLeft', 'tinted') : '') +
    '</div>' +
    '</div>' +

    '<section class="groupSection">' +
    '<div class="groupHead"><h3>生命与防弹护甲（作用于当前操控角色：' + (curWho === 'lucia' ? '露西亚' : '杰森') + '）</h3></div>' +
    '<div class="insetGroup">' +
    '<div class="insetRow ' + (pending.has('player:health') ? 'dirty' : '') + '">' +
    '<div class="rowLead">' +
    rowSq('Heart', '#ff2d55') +
    '<div class="rowText"><div class="rowTitle"><b>生命值 (Health)</b><span class="badge">标准上限 200 · 强化 250</span></div>' +
    '<small>官方基础配置 100.0 ~ 200.0（满级最大生命 100 × 2.0），增益强化最高 250.0</small></div>' +
    '</div>' +
    '<div class="rowCtrl"><div class="rangeWrap">' +
    '<input type="range" min="100" max="250" step="1" value="' + Math.round(hp) + '" id="vitalHpRange">' +
    '<input type="number" min="100" max="250" step="1" value="' + Math.round(hp) + '" id="vitalHpInput" style="width:74px;text-align:center">' +
    btn('setVital:health:200', '200 满血', '', 'btn') +
    btn('setVital:health:250', '250 强化', '', 'tinted') +
    '</div></div>' +
    '</div>' +
    '<div class="insetRow ' + (pending.has('player:armor') ? 'dirty' : '') + '">' +
    '<div class="rowLead">' +
    rowSq('ShieldCheck', '#0071e3') +
    '<div class="rowText"><div class="rowTitle"><b>防弹护甲 (Body Armor)</b><span class="badge">全躯干上限 150</span></div>' +
    '<small>标准防弹背心 100.0，官方全躯干重型防弹插板上限 150.0</small></div>' +
    '</div>' +
    '<div class="rowCtrl"><div class="rangeWrap">' +
    '<input type="range" min="0" max="150" step="1" value="' + Math.round(ap) + '" id="vitalApRange">' +
    '<input type="number" min="0" max="150" step="1" value="' + Math.round(ap) + '" id="vitalApInput" style="width:74px;text-align:center">' +
    btn('setVital:armor:150', '150 满护甲', '', 'tinted') +
    '</div></div>' +
    '</div>' +
    '</div>' +
    '</section>' +

    '<section class="groupSection">' +
    '<div class="groupHead">' +
    '<h3>体型雕刻与新陈代谢 · ' + esc(whoZh) + '</h3>' +
    '<div style="display:flex;gap:6px">' +
    btn('bodyPreset:' + charTab + ':slim', '流线纤细', '', 'btn') +
    btn('bodyPreset:' + charTab + ':balanced', '标准匀称', '', 'btn') +
    btn('bodyPreset:' + charTab + ':athletic', '健美塑形', '', 'tinted') +
    '</div>' +
    '</div>' +
    '<div class="insetGroup">' +
    metabSliderRow('体脂比例 (Body Fat)', '负值更纤细紧致，正值更丰满圆润 (-1.00 ~ +1.00)', 'fat', fat, -1, 1, 0.05) +
    metabSliderRow('肌肉维度 (Muscle Mass)', '健身房力量训练累积的肌肉线条强度 (-0.60 ~ +1.20)', 'muscle', muscle, -0.6, 1.2, 0.05) +
    metabSliderRow('体态张力 (Physique Tone)', '核心肌群紧致度与姿态协调系数 (-1.00 ~ +1.00)', 'physiqueTone', tone, -1, 1, 0.05) +
    metabSliderRow('体重偏移基准 (Weight Offset)', '角色长期代谢体重偏移量 (-15.0 ~ +15.0)', 'weightOffset', woff, -15, 15, 0.5, true) +
    '<div class="insetRow">' +
    '<div class="rowText"><div class="rowTitle"><b>日常精力与耐力储备池</b></div>' +
    '<small>当前精力池 ' + num(energy) + ' / ' + num(Math.max(1500, energy)) + ' · 耐力池 ' + num(stamina) + ' / ' + num(Math.max(3000, stamina)) + '</small></div>' +
    '<div class="rowCtrl">' + btn('refillMetabPools:' + app.c37Index, '补满精力与耐力池', 'Sparkles', 'btn') + '</div>' +
    '</div>' +
    '</div>' +
    '</section>' +

    '<section class="groupSection">' +
    '<div class="groupHead"><h3>已纹刺青与保存的自定义穿搭 · ' + esc(whoZh) + '</h3></div>' +
    '<div class="insetGroup">' +
    '<div class="insetRow">' +
    '<div class="rowLead">' +
    rowSq('Sparkles', '#af52de') +
    '<div class="rowText"><div class="rowTitle"><b>角色当前已纹刺青</b><span class="badge">' + (app.tattoos?.length || 0) + ' 处</span></div>' +
    tattoosChips +
    '</div>' +
    '</div>' +
    '<div class="rowCtrl">' + btn('openTattooCatalog', '浏览纹身总库', '', 'link') + '</div>' +
    '</div>' +
    outfitRows +
    '</div>' +
    '</section>' +
    '</div>'
  );
}

// ===========================================================================
// 页面 5: 属性与专精 (33 Visible RPG Skills + Automatic 30..33 Engine Mirror Sync)
// ===========================================================================
function renderRpg() {
  const whoZh = charTab === 'lucia' ? '露西亚 (Lucia)' : '杰森 (Jason)';
  const rpgChar = db.rpg[charTab] || { c30Index: charTab === 'lucia' ? 0 : 1, attrs: [] };
  const ci = rpgChar.c30Index;
  const visibleAttrs = (dict.rpg_attributes || []).filter((m) => !m.isMirror);
  const groups = ['核心体能', '战斗专精', '载具驾驶', '潜行与街头', '代谢与恢复'];

  const sections = groups
    .filter((g) => catFilter === '全部' || catFilter === g)
    .map((g) => {
      const items = visibleAttrs.filter((m) => m.group === g);
      if (!items.length) return '';
      const rows = items
        .map((m) => {
          const rkey = 'rpg:' + ci + ':' + m.idx;
          const rawVal = rpgChar.attrs[m.idx] ?? 0;
          const val = G(rkey, rawVal);
          const isFatigue = m.idx === 36;
          return (
            '<div class="insetRow ' + (pending.has(rkey) ? 'dirty' : '') + '">' +
            '<div class="rowText">' +
            '<div class="rowTitle">' +
            '<b>' + esc(m.name) + '</b>' +
            (isFatigue
              ? '<span class="badge ' + (val === 0 ? 'good' : 'amber') + '">0 为无疲劳</span>'
              : '<span class="badge ' + (val >= m.max ? 'good' : '') + '">上限 ' + m.max + '</span>') +
            '</div>' +
            '<small>' + esc(m.desc) + '</small>' +
            '</div>' +
            '<div class="rowCtrl"><div class="rangeWrap">' +
            '<input type="range" min="0" max="' + m.max + '" step="1" value="' + val + '" data-rpg="' + ci + ':' + m.idx + ':' + m.max + '">' +
            '<input type="number" min="0" max="' + m.max + '" step="1" value="' + val + '" data-rpg="' + ci + ':' + m.idx + ':' + m.max + '" style="width:68px;text-align:center">' +
            '</div></div>' +
            '</div>'
          );
        })
        .join('');
      return '<section class="groupSection"><div class="groupHead"><h3>' + esc(g) + '</h3></div><div class="insetGroup">' + rows + '</div></section>';
    })
    .join('');

  return (
    '<div class="canvas">' +
    '<div class="segBar">' +
    segControl(
      [
        ['lucia', '露西亚 Lucia'],
        ['jason', '杰森 Jason'],
      ],
      charTab,
      'charTab'
    ) +
    btn('maxCharRpg:' + charTab, '一键满级当前角色属性并清疲劳', 'Sparkles', 'blue') +
    '</div>' +
    '<div class="pillTabs">' +
    ['全部', ...groups]
      .map((c) => '<button class="' + (catFilter === c ? 'sel' : '') + '" data-a="cat:' + esc(c) + '">' + esc(c) + '</button>')
      .join('') +
    '</div>' +
    sections +
    '<div class="groupFoot">提示：修改「最大生命 / 最大体力 / 肺活量 / 专注上限」时，底层引擎的 4 个基础等级镜像槽位将自动保持同步，无需手动维护。</div>' +
    '</div>'
  );
}

// ===========================================================================
// 页面 6: 个人载具库 (Studio Cards + Plate CRC + 0x2A Vehicle Mod Editor)
// ===========================================================================
function getEffectiveVehicleMods(v) {
  return (v.installedMods || []).map((m) => {
    const mkey = 'veh_mod:' + v.blobIdS32 + ':' + m.slotIndex;
    if (!pending.has(mkey)) return m;
    const nh = pending.get(mkey).value;
    const pm = dict.veh_mod_presets?.find((x) => x.hash === nh);
    return {
      ...m,
      hash: nh,
      name: pm ? pm.name : m.name,
      category: pm ? pm.category : m.category,
      dirty: true,
    };
  });
}

function renderVehicles() {
  const q = query.trim().toLowerCase();
  const pvs = (db.vehicles.personal || []).filter((v) => {
    if (ownerFilter !== 'all' && v.owner !== ownerFilter) return false;
    if (!q) return true;
    const effPlate = G('plate:' + v.blobIdS32, v.plate);
    return [v.name, v.vehId, effPlate, v.folderName].some((s) => String(s || '').toLowerCase().includes(q));
  });

  const activeStagedKey = Array.from(pending.keys()).find((k) => k.startsWith('pv:') && pending.get(k).value?.setActive);

  const cardsHtml = pvs
    .map((v) => {
      const pvKey = 'pv:' + v.containerIndex + ':' + v.rowIndex;
      const repKey = 'replace_pv:' + v.rowIndex;
      const plKey = 'plate:' + v.blobIdS32;
      const patch = G(pvKey, {});
      const repPatch = G(repKey, null);

      let effName = v.name;
      let effCard = v.card;
      if (repPatch) {
        const rec = db.vehicles.recent[repPatch.recentIndex];
        if (rec) {
          effName = rec.name + '（待转正入库）';
          effCard = rec.card || effCard;
        }
      } else if (patch.newVehId) {
        const vm = dict.vehicles.find((x) => x.id === patch.newVehId);
        if (vm) {
          effName = vm.name;
          effCard = vm.card || effCard;
        }
      }

      const effFolder = patch.folder ?? v.folder;
      const effFolderName = dict.folders[String(effFolder >>> 0)] || v.folderName;
      const effRadioS32 = patch.radioS32 ?? v.radioS32;
      const effRadioName = dict.radios.find((r) => r.s32 === effRadioS32)?.name || v.radioName;
      const effPlate = G(plKey, v.plate);
      const effActive = activeStagedKey ? activeStagedKey === pvKey : v.isActive;
      const effMods = getEffectiveVehicleMods(v);
      const hasModEdit = effMods.some((m) => m.dirty);
      const isChanged = pending.has(pvKey) || pending.has(repKey) || pending.has(plKey) || hasModEdit;

      const modChipsHtml = effMods.length
        ? '<div class="modChips">' +
          effMods
            .slice(0, 4)
            .map((m) => '<span class="modChip" ' + (m.dirty ? 'style="color:var(--blue);font-weight:600"' : '') + '>' + esc(m.name) + '</span>')
            .join('') +
          (effMods.length > 4 ? '<span class="modChip">+' + (effMods.length - 4) + ' 项改装</span>' : '') +
          '</div>'
        : '<div class="modChips"><span class="modChip">原厂标准出厂配置</span></div>';

      return (
        '<article class="mediaCard ' + (isChanged ? 'changed' : '') + '">' +
        '<div class="mediaThumb" ' + (effCard ? 'data-card="vehicle:' + esc(effCard) + '"' : '') + '>' +
        '<div class="thumbFallback">' + ico('Car', 30, 1.5) + '<span>' + esc(effName) + '</span></div>' +
        '<div class="mediaTopBadges">' +
        '<span class="frostedTag ' + (effActive ? 'activeTag' : '') + '">' +
        (effActive ? '当前主车' : esc(effFolderName)) +
        '</span>' +
        (v.hasPlate ? '<span class="plateBadge">' + esc(effPlate || 'NONE') + '</span>' : '') +
        '</div>' +
        '</div>' +
        '<div class="mediaBody">' +
        '<div>' +
        '<div class="mediaTitle">' + esc(effName) + '</div>' +
        '<div class="mediaSub">' + esc(effFolderName) + ' · ' + esc(effRadioName.split(' · ')[0]) + '</div>' +
        '</div>' +
        modChipsHtml +
        '<div class="mediaActions">' +
        btn('setActivePv:' + v.containerIndex + ':' + v.rowIndex, effActive ? '已为主车' : '设为主车', '', effActive ? 'btn' : 'tinted', effActive ? 'disabled' : '') +
        (v.hasPlate ? btn('editPlateModal:' + v.blobIdS32, '车牌', '', 'btn') : '') +
        btn('editPvModal:' + v.containerIndex + ':' + v.rowIndex, '换车/车库', '', 'btn') +
        (effMods.length ? btn('editVehModsModal:' + v.blobIdS32, '改装 (' + effMods.length + ')', 'Wrench', 'btn') : '') +
        '</div>' +
        '</div>' +
        '</article>'
      );
    })
    .join('');

  const recentRows = (db.vehicles.recent || [])
    .map(
      (r) =>
        '<div class="insetRow withIcon">' +
        '<div class="rowLead">' +
        rowSq('Car', '#af52de', true) +
        '<div class="rowText">' +
        '<div class="rowTitle"><b>' + esc(r.name) + '</b>' +
        (r.plate ? '<span class="badge">' + esc(r.plate) + '</span>' : '') +
        (r.installedMods?.length ? '<span class="badge blue">含 ' + r.installedMods.length + ' 项改装</span>' : '') +
        '</div>' +
        '<small>最近驾驶的未登记街头载具 · 可直接完整继承其外观与改装转正入库</small>' +
        '</div>' +
        '</div>' +
        '<div class="rowCtrl">' +
        (db.vehicles.personal.length ? btn('promoteRecentModal:' + r.recentIndex, '转正入库…', 'ArrowRight', 'tinted') : '') +
        '</div>' +
        '</div>'
    )
    .join('');

  return (
    '<div class="canvas">' +
    '<div class="segBar">' +
    '<div style="display:flex;align-items:center;gap:12px;flex-wrap:wrap">' +
    segControl(
      [
        ['all', '全部车库'],
        ['lucia', '露西亚'],
        ['jason', '杰森'],
      ],
      ownerFilter,
      'owner'
    ) +
    '<span class="badge blue">已登记 ' + db.vehicles.personal.length + ' / ' + (db.vehicles.garageCap || 20) + ' 个官方个人车位</span>' +
    '</div>' +
    '<div class="searchBox" style="max-width:300px">' +
    ico('Search', 15) +
    input('query', 'search', query, 'placeholder="搜索车型或车牌号…"') +
    '</div>' +
    '</div>' +

    (recentRows
      ? '<section class="groupSection"><div class="groupHead"><h3>最近驾驶的街头载具（未登记）</h3></div><div class="insetGroup">' +
        recentRows +
        '</div></section>'
      : '') +

    (cardsHtml ? '<section class="cardGrid">' + cardsHtml + '</section>' : emptyState('没有符合筛选的个人载具', '可切换角色筛选或清空搜索词。', 'Car')) +
    '</div>'
  );
}

// ===========================================================================
// 页面 7: 武器军械库 (Studio Cards + Official Attachment Tree Display & Swap)
// ===========================================================================
function renderWeapons() {
  const q = query.trim().toLowerCase();
  const playableWeapons = (db.weapons || []).filter((w) => !w.locked);
  const folderNames = ['全部', ...Array.from(new Set(playableWeapons.map((w) => w.folderName)))];

  const filtered = playableWeapons.filter((w) => {
    if (ownerFilter !== 'all' && w.owner !== ownerFilter) return false;
    const patch = G('weapon:' + w.containerIndex + ':' + w.rowIndex, {});
    const effFolderU32 = patch.folderU32 ?? w.folderU32;
    const effFolderName = dict.folders[String(effFolderU32 >>> 0)] || w.folderName;
    if (catFilter !== '全部' && effFolderName !== catFilter) return false;
    if (!q) return true;
    const effHash = patch.hash ?? w.hash;
    const wm = dict.weapons.find((x) => x.hash === effHash);
    const attText = (w.attachments || []).map((a) => a.name).join(' ');
    return [wm?.name || w.name, wm?.en || w.en, wm?.maker || w.maker, effFolderName, attText].some((s) =>
      String(s || '').toLowerCase().includes(q)
    );
  });

  const cardsHtml = filtered
    .map((w) => {
      const wkey = 'weapon:' + w.containerIndex + ':' + w.rowIndex;
      const patch = G(wkey, {});
      const effHash = patch.hash ?? w.hash;
      const swapped = effHash !== w.hash;
      const wm = swapped ? dict.weapons.find((x) => x.hash === effHash) : null;
      const effName = wm ? wm.name : w.name;
      const effCard = wm ? wm.card : w.card;
      const effCat = wm ? wm.category : w.category;
      const effMaker = wm ? wm.maker : w.maker;
      const effFolderU32 = patch.folderU32 ?? w.folderU32;
      const effFolderName = dict.folders[String(effFolderU32 >>> 0)] || w.folderName;
      const effWear = patch.wear ?? w.wear;
      const wearPct = Math.round((effWear / 255) * 100);

      let attHtml = '';
      if (swapped) {
        attHtml =
          '<div class="modChips"><span class="modChip" style="color:var(--blue);font-weight:600">' +
          (wm?.hasAttachmentTree ? '保存时自动装配新枪全套原厂默认配件树' : '独立武器 · 保存时自动清理旧枪配件') +
          '</span></div>';
      } else if (w.attachments && w.attachments.length) {
        const namedAtts = w.attachments.filter((a) => a.named);
        if (namedAtts.length) {
          const restCnt = w.attachments.length - Math.min(4, namedAtts.length);
          attHtml =
            '<div class="modChips">' +
            namedAtts
              .slice(0, 4)
              .map((a) => '<span class="modChip" title="' + esc(a.slotName) + '">' + esc(a.name) + '</span>')
              .join('') +
            (restCnt > 0 ? '<span class="modChip">+' + restCnt + ' 件原厂组件</span>' : '') +
            '</div>';
        } else {
          attHtml =
            '<div class="modChips"><span class="modChip">已装配原厂标准组件套装 (' + w.attachments.length + ' 件)</span></div>';
        }
      } else {
        attHtml = '<div class="modChips"><span class="modChip">标准无挂件装备</span></div>';
      }

      return (
        '<article class="mediaCard ' + (pending.has(wkey) ? 'changed' : '') + '">' +
        '<div class="mediaThumb" ' + (effCard ? 'data-card="weapon:' + esc(effCard) + '"' : '') + '>' +
        '<div class="thumbFallback">' + ico('Crosshair', 28, 1.5) + '<span>' + esc(effName) + '</span></div>' +
        '<div class="mediaTopBadges">' +
        '<span class="frostedTag">' + esc(w.ownerName + ' · ' + effCat) + '</span>' +
        '<span class="frostedTag ' + (effWear === 0 ? 'activeTag' : '') + '">' +
        (effWear === 0 ? '崭新 0%' : '磨损 ' + wearPct + '%') +
        '</span>' +
        '</div>' +
        '</div>' +
        '<div class="mediaBody">' +
        '<div>' +
        '<div class="mediaTitle">' + esc(effName) + '</div>' +
        '<div class="mediaSub">' + esc(effFolderName) + (effMaker ? ' · ' + esc(effMaker) : '') + '</div>' +
        '</div>' +
        attHtml +
        '<div class="mediaActions">' +
        (effWear > 0 ? btn('cleanOneWeapon:' + w.containerIndex + ':' + w.rowIndex, '保养翻新', 'Sparkles', 'tinted') : '') +
        btn('editWeaponModal:' + w.containerIndex + ':' + w.rowIndex, '更换枪型 / 转移位置', '', 'btn') +
        '</div>' +
        '</div>' +
        '</article>'
      );
    })
    .join('');

  return (
    '<div class="canvas">' +
    '<div class="segBar">' +
    segControl(
      [
        ['all', '全部角色'],
        ['lucia', '露西亚'],
        ['jason', '杰森'],
      ],
      ownerFilter,
      'owner'
    ) +
    '<div style="display:flex;gap:8px;align-items:center;flex-wrap:wrap">' +
    '<div class="searchBox" style="width:260px">' +
    ico('Search', 15) +
    input('query', 'search', query, 'placeholder="搜索武器、厂商或配件…"') +
    '</div>' +
    btn('cleanAllWeapons', '全部保养翻新', 'Sparkles', 'tinted') +
    '</div>' +
    '</div>' +
    '<div class="pillTabs">' +
    folderNames
      .map((c) => '<button class="' + (catFilter === c ? 'sel' : '') + '" data-a="cat:' + esc(c) + '">' + esc(c) + '</button>')
      .join('') +
    '</div>' +
    (cardsHtml ? '<section class="cardGrid">' + cardsHtml + '</section>' : emptyState('没有匹配的武器装备', '可切换收纳位置或清空搜索关键词。', 'Crosshair')) +
    '</div>'
  );
}

// ===========================================================================
// 页面 8: 随身与弹药 (Real Official Carry Caps)
// ===========================================================================
function getFilteredInventory() {
  const q = query.trim().toLowerCase();
  return (db.inventory || []).filter((it) => {
    if (ownerFilter !== 'all' && it.owner !== ownerFilter) return false;
    if (catFilter !== '全部' && it.category !== catFilter) return false;
    if (!q) return true;
    return [it.name, it.en, it.category, it.folderName].some((s) => String(s || '').toLowerCase().includes(q));
  });
}

function renderInventory() {
  const allCats = ['全部', ...Array.from(new Set((db.inventory || []).map((x) => x.category)))];
  const rowsAll = getFilteredInventory();
  const slice = rowsAll.slice(page * PAGE_LIMIT, (page + 1) * PAGE_LIMIT);

  const catColor = (cat) => {
    if (cat === '弹药补给') return ['#ff3b30', 'Crosshair'];
    if (cat === '医疗与增益') return ['#34c759', 'Heart'];
    if (cat.includes('工具') || cat.includes('战术')) return ['#5856d6', 'Wrench'];
    return ['#30b0c7', 'PackageOpen'];
  };

  const rowsHtml = slice
    .map((it) => {
      const ikey = 'item:' + it.containerIndex + ':' + it.rowIndex;
      const curQty = G(ikey, it.qty);
      const cap = it.maxCap || 10;
      const [clr, ic] = catColor(it.category);
      return (
        '<div class="insetRow withIcon ' + (pending.has(ikey) ? 'dirty' : '') + '">' +
        '<div class="rowLead">' +
        rowSq(ic, clr, true) +
        '<div class="rowText">' +
        '<div class="rowTitle">' +
        '<b>' + esc(it.name) + '</b>' +
        '<span class="badge">' + esc(it.ownerName) + '</span>' +
        '<span class="badge ' + (curQty >= cap ? 'good' : 'blue') + '">原生上限 ' + num(cap) + '</span>' +
        '</div>' +
        '<small>' + esc(it.category) + ' · ' + esc(it.folderName) + '</small>' +
        '</div>' +
        '</div>' +
        '<div class="rowCtrl">' +
        '<input type="number" min="1" max="999999" value="' + curQty + '" data-itemqty="' + it.containerIndex + ':' + it.rowIndex + '" style="width:94px;text-align:right">' +
        btn('fillItemCap:' + it.containerIndex + ':' + it.rowIndex, '补满', '', 'btn', curQty >= cap ? 'disabled' : '') +
        '</div>' +
        '</div>'
      );
    })
    .join('');

  return (
    '<div class="canvas">' +
    '<div class="segBar">' +
    segControl(
      [
        ['all', '全部角色'],
        ['lucia', '露西亚'],
        ['jason', '杰森'],
      ],
      ownerFilter,
      'owner'
    ) +
    '<div style="display:flex;gap:8px;flex-wrap:wrap">' +
    btn('openBulkInventory', '自定义批量数量…', 'SlidersHorizontal', 'btn') +
    btn('fillFilteredToRealCap', '补满当前筛选上限', 'Sparkles', 'blue') +
    '</div>' +
    '</div>' +
    '<div class="filterBar">' +
    '<div class="searchBox">' +
    ico('Search', 15) +
    input('query', 'search', query, 'placeholder="搜索弹药、医疗品、零食或抢劫工具…"') +
    '</div>' +
    '</div>' +
    '<div class="pillTabs">' +
    allCats
      .map((c) => '<button class="' + (catFilter === c ? 'sel' : '') + '" data-a="cat:' + esc(c) + '">' + esc(c) + '</button>')
      .join('') +
    '</div>' +
    (rowsHtml
      ? '<div class="insetGroup">' + rowsHtml + '</div>' + pagerBar(rowsAll.length, page)
      : emptyState('没有匹配的携带物品', '可切换上方分类标签或清空搜索词。', 'PackageOpen')) +
    '</div>'
  );
}

// ===========================================================================
// 页面 9: 衣柜与纹身 (10,264 Wardrobe + Saved Outfits + 1,458 Tattoos & 3,077 Shop Unlocks)
// ===========================================================================
function renderWardrobe() {
  const ws = getEffectiveWorldState();
  const q = query.trim().toLowerCase();

  let contentHtml = '';
  if (wardSub === 'items') {
    const allSlots = ['全部', ...Array.from(new Set((db.wardrobe || []).map((w) => w.slotZh)))];
    const filtered = (db.wardrobe || []).filter((w) => {
      if (ownerFilter !== 'all' && w.owner !== ownerFilter) return false;
      if (catFilter !== '全部' && w.slotZh !== catFilter) return false;
      if (!q) return true;
      return [w.name, w.en, w.slotZh, w.folderName].some((s) => String(s || '').toLowerCase().includes(q));
    });
    const slice = filtered.slice(page * PAGE_LIMIT, (page + 1) * PAGE_LIMIT);
    const rows = slice
      .map((w) => {
        const wkey = 'wardrobe:' + w.containerIndex + ':' + w.rowIndex;
        const patch = G(wkey, {});
        const curHash = patch.hash ?? w.hash;
        const curEq = patch.equipped ?? w.equipped;
        const wm = curHash !== w.hash ? dict.wardrobe.find((x) => x.hash === curHash) : null;
        return (
          '<div class="insetRow withIcon ' + (pending.has(wkey) ? 'dirty' : '') + '">' +
          '<div class="rowLead">' +
          rowSq('Shirt', '#32ade6', true) +
          '<div class="rowText">' +
          '<div class="rowTitle">' +
          '<b>' + esc(wm ? wm.name : w.name) + '</b>' +
          '<span class="badge">' + esc(w.ownerName + ' · ' + w.slotZh) + '</span>' +
          (curEq ? '<span class="badge good">当前穿戴</span>' : '') +
          '</div>' +
          '<small>' + esc(w.folderName) + '</small>' +
          '</div>' +
          '</div>' +
          '<div class="rowCtrl">' +
          btn('editWardrobeModal:' + w.containerIndex + ':' + w.rowIndex, '更换款式', '', 'btn') +
          '</div>' +
          '</div>'
        );
      })
      .join('');

    contentHtml =
      '<div class="filterBar"><div class="searchBox">' +
      ico('Search', 15) +
      input('query', 'search', query, 'placeholder="搜索已拥有服饰名称或部位…"') +
      '</div></div>' +
      '<div class="pillTabs">' +
      allSlots.slice(0, 16).map((c) => '<button class="' + (catFilter === c ? 'sel' : '') + '" data-a="cat:' + esc(c) + '">' + esc(c) + '</button>').join('') +
      '</div>' +
      (rows ? '<div class="insetGroup">' + rows + '</div>' + pagerBar(filtered.length, page) : emptyState('未找到匹配的衣柜单品', '', 'Shirt'));
  } else if (wardSub === 'outfits') {
    const pairs = [
      ['lucia', '露西亚 (Lucia)'],
      ['jason', '杰森 (Jason)'],
    ].filter(([k]) => ownerFilter === 'all' || ownerFilter === k);
    contentHtml = pairs
      .map(([who, label]) => {
        const outfits = db.appearance[who]?.outfits || [];
        if (!outfits.length) return '';
        const rows = outfits
          .map(
            (o) =>
              '<div class="insetRow withIcon">' +
              '<div class="rowLead">' +
              rowSq('Shirt', '#5856d6', true) +
              '<div class="rowText"><div class="rowTitle"><b>' + esc(o.name) + '</b><span class="badge blue">' + o.pieceCount + ' 件部件</span></div>' +
              '<small>' + esc(o.pieces.map((p) => p.name).join(' · ') || '空套装槽') + '</small></div>' +
              '</div>' +
              '<div class="rowCtrl">' + btn('inspectOutfitModal:' + who + ':' + o.index, '查看部件清单', '', 'btn') + '</div>' +
              '</div>'
          )
          .join('');
        return '<section class="groupSection"><div class="groupHead"><h3>' + esc(label) + ' · 已保存穿搭套装</h3></div><div class="insetGroup">' + rows + '</div></section>';
      })
      .join('');
  } else {
    const allZones = ['全部', ...Array.from(new Set((dict.tattoos || []).map((t) => t.zone)))];
    const appliedSet = new Set([
      ...(db.appearance.lucia?.tattoos || []).map((t) => t.hash),
      ...(db.appearance.jason?.tattoos || []).map((t) => t.hash),
    ]);
    const filteredTats = (dict.tattoos || []).filter((t) => {
      if (ownerFilter === 'lucia' && t.gender === 'M') return false;
      if (ownerFilter === 'jason' && t.gender === 'F') return false;
      if (catFilter !== '全部' && t.zone !== catFilter) return false;
      if (!q) return true;
      return [t.name, t.en, t.zone].some((s) => String(s || '').toLowerCase().includes(q));
    });
    const slice = filteredTats.slice(page * PAGE_LIMIT, (page + 1) * PAGE_LIMIT);
    const rows = slice
      .map(
        (t) =>
          '<div class="insetRow">' +
          '<div class="rowText"><div class="rowTitle"><b>' + esc(t.name) + '</b><span class="badge">' + esc(t.zone) + '</span>' +
          (appliedSet.has(t.hash) ? '<span class="badge good">当前已纹</span>' : '') +
          '</div><small>' + esc(t.en) + '</small></div>' +
          '<div class="rowCtrl"><span class="badge ' + (ws.allUnl ? 'good' : '') + '">' + (ws.allUnl ? '纹身店已解锁' : '商店目录项') + '</span></div>' +
          '</div>'
      )
      .join('');
    contentHtml =
      '<div class="filterBar"><div class="searchBox">' +
      ico('Search', 15) +
      input('query', 'search', query, 'placeholder="在全部 1,458 款官方刺青图鉴中检索名称或身体部位…"') +
      '</div></div>' +
      '<div class="pillTabs">' +
      allZones.map((c) => '<button class="' + (catFilter === c ? 'sel' : '') + '" data-a="cat:' + esc(c) + '">' + esc(c) + '</button>').join('') +
      '</div>' +
      (rows ? '<div class="insetGroup">' + rows + '</div>' + pagerBar(filteredTats.length, page) : emptyState('没有匹配的刺青条目', '', 'Sparkles'));
  }

  return (
    '<div class="canvas">' +
    '<div class="segBar">' +
    segControl(
      [
        ['items', '已拥有单品 (' + db.wardrobe.length + ')'],
        ['outfits', '保存的穿搭套装'],
        ['tattoos', '官方纹身总库 (1,458)'],
      ],
      wardSub,
      'wardSub'
    ) +
    segControl(
      [
        ['all', '全部'],
        ['lucia', '露西亚'],
        ['jason', '杰森'],
      ],
      ownerFilter,
      'owner'
    ) +
    '</div>' +

    '<div class="insetGroup">' +
    '<div class="insetRow withIcon ' + (ws.shopsStaged ? 'dirty' : '') + '">' +
    '<div class="rowLead">' +
    rowSq('Store', '#32ade6') +
    '<div class="rowText">' +
    '<div class="rowTitle"><b>全州服装店与纹身馆商品解锁进度</b><span class="badge ' + (ws.allUnl ? 'good' : 'blue') + '">' + num(ws.shopsUnlocked) + ' / ' + num(ws.shopsTotal) + '</span></div>' +
    '<small>露西亚目录已解锁 ' + num(ws.lUnl) + ' / ' + num(ws.lTot) + ' · 杰森目录已解锁 ' + num(ws.jUnl) + ' / ' + num(ws.jTot) + '</small>' +
    '</div>' +
    '</div>' +
    '<div class="rowCtrl">' +
    btn('quickUnlockShops', ws.allUnl ? '全部 3,077 项已解锁' : '一键解锁全店目录', 'Unlock', ws.allUnl ? 'btn' : 'blue', ws.allUnl ? 'disabled' : '') +
    '</div>' +
    '</div>' +
    '</div>' +

    contentHtml +
    '</div>'
  );
}

// ===========================================================================
// 页面 10: 世界与剧情 (4 Seasons + 21 Official Weathers + 152 Teleports + Heat & 145 Missions)
// ===========================================================================
function renderWorld() {
  const topSeg =
    '<div class="segBar">' +
    segControl(
      [
        ['env', '时间、四季与天气'],
        ['teleport', '152 处地标瞬移'],
        ['progress', '章节任务与治安态势'],
      ],
      worldSub,
      'worldSub'
    ) +
    '</div>';

  if (worldSub === 'env') {
    const hr = G('clock:hour', db.clock.hour);
    const mn = G('clock:minute', db.clock.minute);
    const yr = G('clock:year', db.clock.year);
    const mo = G('clock:month', db.clock.month);
    const dy = G('clock:day', db.clock.day);
    const paused = Boolean(G('clock:paused', db.clock.paused));
    const seasonHash = G('clock:seasonHash', db.clock.seasonHash);
    const wOverride = G('clock:weatherOverride', db.clock.weatherOverride);
    const wIntensity = G('clock:weatherIntensity', db.clock.weatherIntensity);

    return (
      '<div class="canvas">' +
      topSeg +
      '<section class="groupSection">' +
      '<div class="groupHead"><h3>世界时钟与日历</h3></div>' +
      '<div class="insetGroup">' +
      '<div class="insetRow ' + (pending.has('clock:hour') || pending.has('clock:minute') ? 'dirty' : '') + '">' +
      '<div class="rowLead">' +
      rowSq('Clock', '#007aff') +
      '<div class="rowText"><div class="rowTitle"><b>当前游戏时间</b></div><small>24 小时制实时日照与霓虹夜景时刻</small></div>' +
      '</div>' +
      '<div class="rowCtrl">' +
      btn('timePreset:6:30', '清晨 06:30', '', 'btn') +
      btn('timePreset:12:0', '正午 12:00', '', 'btn') +
      btn('timePreset:18:30', '日落 18:30', '', 'btn') +
      btn('timePreset:0:0', '午夜 00:00', '', 'btn') +
      '<input type="number" min="0" max="23" value="' + hr + '" data-clock="hour" style="width:62px;text-align:center">' +
      '<span>:</span>' +
      '<input type="number" min="0" max="59" value="' + mn + '" data-clock="minute" style="width:62px;text-align:center">' +
      '</div>' +
      '</div>' +
      '<div class="insetRow ' + (pending.has('clock:paused') ? 'dirty' : '') + '">' +
      '<div class="rowLead">' +
      rowSq('Lock', '#5856d6') +
      '<div class="rowText"><div class="rowTitle"><b>冻结世界时间流逝</b></div><small>开启后读档将锁定在当前时刻，便于黄金日落摄影与自由探索</small></div>' +
      '</div>' +
      '<div class="rowCtrl"><button class="toggle ' + (paused ? 'on' : '') + '" data-a="toggleClockPause"></button></div>' +
      '</div>' +
      '<div class="insetRow ' + (pending.has('clock:year') || pending.has('clock:month') || pending.has('clock:day') ? 'dirty' : '') + '">' +
      '<div class="rowLead">' +
      rowSq('FileClock', '#ff9500') +
      '<div class="rowText"><div class="rowTitle"><b>世界日历日期</b></div><small>年份 · 月份 · 日期（驱动月相与潮汐周期）</small></div>' +
      '</div>' +
      '<div class="rowCtrl">' +
      '<input type="number" min="2019" max="2035" value="' + yr + '" data-clock="year" style="width:78px;text-align:center">' +
      '<span>年</span>' +
      '<input type="number" min="1" max="12" value="' + mo + '" data-clock="month" style="width:60px;text-align:center">' +
      '<span>月</span>' +
      '<input type="number" min="1" max="31" value="' + dy + '" data-clock="day" style="width:60px;text-align:center">' +
      '<span>日</span>' +
      '</div>' +
      '</div>' +
      '</div>' +
      '</section>' +

      '<section class="groupSection">' +
      '<div class="groupHead"><h3>雷奥奈达四季与官方气象系统</h3></div>' +
      '<div class="insetGroup">' +
      '<div class="insetRow ' + (pending.has('clock:seasonHash') ? 'dirty' : '') + '">' +
      '<div class="rowLead">' +
      rowSq('Sun', '#34c759') +
      '<div class="rowText"><div class="rowTitle"><b>季节气候周期</b></div><small>切换雷奥奈达州春夏秋冬四季大气散射、植被色温与降雨概率</small></div>' +
      '</div>' +
      '<div class="rowCtrl">' +
      segControl(
        (dict.seasons || []).map((s) => [s.hash, s.name.split(' · ')[0]]),
        seasonHash,
        'setSeason'
      ) +
      '</div>' +
      '</div>' +
      '<div class="insetRow ' + (pending.has('clock:weatherOverride') ? 'dirty' : '') + '">' +
      '<div class="rowLead">' +
      rowSq('CloudSun', '#00c7be') +
      '<div class="rowText"><div class="rowTitle"><b>官方天气状态覆写</b></div><small>选为「动态自然演化」恢复原版区域天气循环，或指定任意一种官方气象（含海雾、雷暴与超级飓风）</small></div>' +
      '</div>' +
      '<div class="rowCtrl">' +
      '<select id="weatherOverrideSelect" style="min-width:260px">' +
      (dict.weathers || []).map((w) => opt(w.hash, w.name, wOverride)).join('') +
      '</select>' +
      '</div>' +
      '</div>' +
      '<div class="insetRow ' + (pending.has('clock:weatherIntensity') ? 'dirty' : '') + '">' +
      '<div class="rowLead">' +
      rowSq('Flame', '#32ade6') +
      '<div class="rowText"><div class="rowTitle"><b>风浪与降水强度系数</b></div><small>控制云层厚度、雨量与水面波浪幅度（0% ~ 100%）</small></div>' +
      '</div>' +
      '<div class="rowCtrl"><div class="rangeWrap">' +
      '<input type="range" min="0" max="1" step="0.05" value="' + wIntensity + '" id="weatherIntensityRange">' +
      '<span class="badge blue" style="min-width:54px;justify-content:center">' + Math.round(wIntensity * 100) + '%</span>' +
      '</div></div>' +
      '</div>' +
      '</div>' +
      '</section>' +
      '</div>'
    );
  }

  if (worldSub === 'teleport') {
    const coords = G('player:coords', { x: db.player.x, y: db.player.y, z: db.player.z });
    const allLocCats = ['全部', ...Array.from(new Set((dict.locations || []).map((l) => l.category)))];
    const q = query.trim().toLowerCase();
    const locs = (dict.locations || []).filter((l) => {
      if (catFilter !== '全部' && l.category !== catFilter) return false;
      if (!q) return true;
      return [l.name, l.en, l.category, l.desc].some((s) => String(s || '').toLowerCase().includes(q));
    });

    const tiles = locs
      .map(
        (l) =>
          '<button class="locTile" data-a="teleportLoc:' + l.id + '">' +
          '<span class="badge blue">' + esc(l.category) + '</span>' +
          '<b style="font-size:14px;margin-top:2px">' + esc(l.name) + '</b>' +
          (l.desc ? '<small style="color:var(--sub);font-size:12px">' + esc(l.desc) + '</small>' : '') +
          '<span class="locCoords">' + l.x.toFixed(1) + ', ' + l.y.toFixed(1) + ', ' + l.z.toFixed(1) + '</span>' +
          '</button>'
      )
      .join('');

    return (
      '<div class="canvas">' +
      topSeg +
      '<div class="insetGroup">' +
      '<div class="insetRow ' + (pending.has('player:coords') ? 'dirty' : '') + '">' +
      '<div class="rowLead">' +
      rowSq('Navigation', '#007aff') +
      '<div class="rowText"><div class="rowTitle"><b>当前读档出生坐标</b></div><small>附近地标：' + esc(db.player.landmark) + '</small></div>' +
      '</div>' +
      '<div class="rowCtrl">' +
      input('coordX', 'number', coords.x, 'step="0.5" style="width:94px" title="X 坐标"') +
      input('coordY', 'number', coords.y, 'step="0.5" style="width:94px" title="Y 坐标"') +
      input('coordZ', 'number', coords.z, 'step="0.5" style="width:82px" title="Z 高度"') +
      btn('applyCustomCoords', '应用坐标', '', 'tinted') +
      '</div>' +
      '</div>' +
      '<div class="insetRow">' +
      '<div class="rowLead">' +
      rowSq('Car', '#af52de') +
      '<div class="rowText"><div class="rowTitle"><b>瞬移时同步携带当前激活个人载具</b></div><small>将你的当前主车自动停放在目标传送点旁 4 米处</small></div>' +
      '</div>' +
      '<div class="rowCtrl"><button class="toggle ' + (bringVehOnTeleport ? 'on' : '') + '" data-a="toggleBringVeh"></button></div>' +
      '</div>' +
      '</div>' +
      '<div class="filterBar"><div class="searchBox">' +
      ico('Search', 15) +
      input('query', 'search', query, 'placeholder="搜索安全屋、改车行、夜店、机场、岛屿或地标…"') +
      '</div></div>' +
      '<div class="pillTabs">' +
      allLocCats.map((c) => '<button class="' + (catFilter === c ? 'sel' : '') + '" data-a="cat:' + esc(c) + '">' + esc(c) + '</button>').join('') +
      '</div>' +
      (tiles ? '<section class="locGrid">' + tiles + '</section>' : emptyState('没有匹配的传送地标', '', 'MapPin')) +
      '</div>'
    );
  }

  // worldSub === 'progress' (章节任务、区域治安热度与剧情人物)
  const ws = getEffectiveWorldState();
  const missionsAll = ws.wp.missions.list || [];
  const chapters = ['全部', ...Array.from(new Set(missionsAll.map((m) => m.chapter)))];
  const q = query.trim().toLowerCase();
  const filteredMissions = missionsAll.filter((m) => {
    if (catFilter !== '全部' && m.chapter !== catFilter) return false;
    if (!q) return true;
    return [m.name, m.en, m.chapter, m.protagonist, m.desc].some((s) => String(s || '').toLowerCase().includes(q));
  });
  const missionSlice = filteredMissions.slice(page * PAGE_LIMIT, (page + 1) * PAGE_LIMIT);

  const heatRows = ws.regions
    .map(
      (r) =>
        '<div class="insetRow ' + (ws.heatCleared ? 'dirty' : '') + '">' +
        '<div class="rowText"><div class="rowTitle"><b>' + esc(r.name) + '</b></div></div>' +
        '<div class="rowCtrl">' +
        (r.effHeat === 0
          ? '<span class="badge good">当前驻留 / 活跃基准</span>'
          : '<span class="badge blue">' + esc(fmtElapsedMs(r.effHeat)) + '</span>') +
        '</div>' +
        '</div>'
    )
    .join('');

  const missionRows = missionSlice
    .map((m) => {
      const stBadge =
        m.state >= 2
          ? '<span class="badge good">已完成</span>'
          : m.state === 1
          ? '<span class="badge blue">已触发 / 推进中</span>'
          : '<span class="badge">尚未触发</span>';
      return (
        '<div class="insetRow">' +
        '<div class="rowLead">' +
        rowSq('Award', m.state >= 1 ? '#34c759' : '#8e8e93', true) +
        '<div class="rowText">' +
        '<div class="rowTitle"><b>' + esc(m.name) + '</b><span class="badge">' + esc(m.chapter) + '</span><span class="badge blue">' + esc(m.protagonist) + '</span></div>' +
        '<small>' + esc(m.en) + (m.desc ? ' · ' + esc(m.desc) : '') + '</small>' +
        '</div>' +
        '</div>' +
        '<div class="rowCtrl">' + stBadge + '</div>' +
        '</div>'
      );
    })
    .join('');

  const rosterChips = (ws.wp.roster || [])
    .map((c) => '<span class="modChip">' + esc(c.name) + '</span>')
    .join('');

  return (
    '<div class="canvas">' +
    topSeg +
    '<section class="bento3">' +
    '<div class="bentoCard"><small>故事总完成度</small><strong>' + db.completionPct + '%</strong><span class="bentoMeta">存档头官方总进度百分比</span></div>' +
    '<div class="bentoCard"><small>章节与支线任务档案</small><strong>' + ws.wp.missions.recordedCount + ' / ' + ws.wp.missions.totalCatalog + '</strong><span class="bentoMeta">已触发或归档的官方章节任务数</span></div>' +
    '<div class="bentoCard"><small>全州犯罪与通缉案底</small><strong>' + (ws.crimeCnt === 0 ? '全州清白' : ws.crimeCnt + ' 条案底') + '</strong><span class="bentoMeta">已探索解锁 ' + ws.regions.length + ' 大雷奥奈达辖区</span></div>' +
    '</section>' +

    '<section class="groupSection">' +
    '<div class="groupHead">' +
    '<h3>雷奥奈达已探索辖区与态势计时 (' + ws.regions.length + ' / 8)</h3>' +
    btn('quickClearHeat', ws.totalHeat === 0 && ws.crimeCnt === 0 ? '案底与态势计时已复位' : '清空犯罪案底并重置辖区计时', 'ShieldCheck', ws.totalHeat === 0 && ws.crimeCnt === 0 ? 'btn' : 'blue', ws.totalHeat === 0 && ws.crimeCnt === 0 ? 'disabled' : '') +
    '</div>' +
    '<div class="insetGroup">' + heatRows + '</div>' +
    '</section>' +

    '<section class="groupSection">' +
    '<div class="groupHead"><h3>主线章节与支线任务进度追踪 (' + missionsAll.length + ')</h3></div>' +
    '<div class="filterBar"><div class="searchBox">' +
    ico('Search', 15) +
    input('query', 'search', query, 'placeholder="搜索任务名称、英文原名或所属章节…"') +
    '</div></div>' +
    '<div class="pillTabs">' +
    chapters.map((c) => '<button class="' + (catFilter === c ? 'sel' : '') + '" data-a="cat:' + esc(c) + '">' + esc(c) + '</button>').join('') +
    '</div>' +
    (missionRows ? '<div class="insetGroup">' + missionRows + '</div>' + pagerBar(filteredMissions.length, page) : emptyState('没有匹配的任务记录', '', 'Award')) +
    '</section>' +

    (rosterChips
      ? '<section class="groupSection"><div class="groupHead"><h3>存档已激活剧情人物关系网 (' + ws.wp.roster.length + ' 人)</h3></div>' +
        '<div class="insetGroup"><div class="insetRow"><div class="modChips">' + rosterChips + '</div></div></div></section>'
      : '') +
    '</div>'
  );
}

// ===========================================================================
// 页面 11: 生涯统计 (Career Telemetry & Stats)
// ===========================================================================
function renderStats() {
  const allCats = ['全部', ...Array.from(new Set((db.stats || []).map((s) => s.category)))];
  const q = query.trim().toLowerCase();
  const filtered = (db.stats || []).filter((s) => {
    if (catFilter !== '全部' && s.category !== catFilter) return false;
    if (!q) return true;
    return [s.name, s.category, s.scope].some((x) => String(x || '').toLowerCase().includes(q));
  });
  const slice = filtered.slice(page * PAGE_LIMIT, (page + 1) * PAGE_LIMIT);

  const rows = slice
    .map((s) => {
      const skey = 'stat:' + s.id;
      const val = G(skey, s.value);
      const ctrl =
        s.dtype === 'bool'
          ? '<button class="toggle ' + (val ? 'on' : '') + '" data-a="toggleStatBool:' + esc(s.id) + '"></button>'
          : '<input type="number" step="' + (s.dtype === 'float' ? '0.1' : '1') + '" value="' + val + '" data-statid="' + esc(s.id) + '" style="width:120px;text-align:right">';
      return (
        '<div class="insetRow ' + (pending.has(skey) ? 'dirty' : '') + '">' +
        '<div class="rowText"><div class="rowTitle"><b>' + esc(s.name) + '</b><span class="badge">' + esc(s.category) + '</span></div>' +
        '<small>作用域：' + esc(s.scope) + ' · 类型：' + esc(s.dtypeZh) + '</small></div>' +
        '<div class="rowCtrl">' + ctrl + '</div>' +
        '</div>'
      );
    })
    .join('');

  return (
    '<div class="canvas">' +
    '<div class="filterBar"><div class="searchBox">' +
    ico('Search', 15) +
    input('query', 'search', query, 'placeholder="搜索击杀、驾驶里程、抢劫收益或同伴统计…"') +
    '</div></div>' +
    '<div class="pillTabs">' +
    allCats.map((c) => '<button class="' + (catFilter === c ? 'sel' : '') + '" data-a="cat:' + esc(c) + '">' + esc(c) + '</button>').join('') +
    '</div>' +
    (rows ? '<div class="insetGroup">' + rows + '</div>' + pagerBar(filtered.length, page) : emptyState('没有匹配的生涯统计项', '', 'ChartNoAxesCombined')) +
    '</div>'
  );
}

// ===========================================================================
// 页面 12: 底层数据块 (82 JSAV Blocks + Plaintext Import/Export)
// ===========================================================================
function renderBlocks() {
  const q = query.trim().toLowerCase();
  const blocks = (db.rawBlocks || []).filter((b) => {
    if (blockKindFilter === 'Code' && b.kind !== 'Code') return false;
    if (blockKindFilter === 'Script' && b.kind !== 'Script') return false;
    if (!q) return true;
    return [b.kind + '[' + pad(b.index) + ']', b.desc, b.hashHex].some((s) => s.toLowerCase().includes(q));
  });

  const rows = blocks
    .map((b) => {
      const rkey = 'raw_block:' + b.globalIndex;
      const isCode = b.kind === 'Code';
      return (
        '<div class="insetRow withIcon ' + (pending.has(rkey) ? 'dirty' : '') + '">' +
        '<div class="rowLead">' +
        rowSq('FileCode', isCode ? '#007aff' : '#5856d6', true) +
        '<div class="rowText">' +
        '<div class="rowTitle"><b>' + esc(b.kind + '[' + pad(b.index) + '] · ' + b.desc) + '</b>' +
        (pending.has(rkey) ? '<span class="badge amber">已修改 JSON</span>' : '') +
        '</div>' +
        '<small>块签名 ' + esc(b.hashHex) + ' · 版本 v' + b.version + ' · 大小 ' + num(b.size) + ' B</small>' +
        '</div>' +
        '</div>' +
        '<div class="rowCtrl">' + btn('openRawBlock:' + b.globalIndex, '编辑 JSON', '', 'btn') + '</div>' +
        '</div>'
      );
    })
    .join('');

  return (
    '<div class="canvas">' +
    '<div class="insetGroup">' +
    '<div class="insetRow withIcon">' +
    '<div class="rowLead">' +
    rowSq('Download', '#34c759') +
    '<div class="rowText"><div class="rowTitle"><b>明文 JSAV 容器导入与导出</b></div>' +
    '<small>支持将解密解压后的完整明文 JSAV 导出供专业逆向分析，或将外部修改后的 JSAV 重新计算三道校验和与 TFIT 数字签名写回</small></div>' +
    '</div>' +
    '<div class="rowCtrl">' +
    btn('exportJsav', '导出明文 JSAV…', 'Download', 'btn') +
    btn('importJsav', '导入并重签名…', 'Upload', 'tinted') +
    '</div>' +
    '</div>' +
    '</div>' +

    '<div class="segBar">' +
    segControl(
      [
        ['all', '全部 (' + db.rawBlocks.length + ')'],
        ['Code', '引擎数据块 Code (38)'],
        ['Script', '脚本持久化块 Script (44)'],
      ],
      blockKindFilter,
      'blockKind'
    ) +
    '<div class="searchBox" style="max-width:320px">' +
    ico('Search', 15) +
    input('query', 'search', query, 'placeholder="搜索数据块编号、用途或哈希…"') +
    '</div>' +
    '</div>' +

    '<div class="insetGroup">' + rows + '</div>' +
    '</div>'
  );
}

// ===========================================================================
// 页面 13: 备份与还原 (Isolated External Vault + SHA-256 Verified Restore)
// ===========================================================================
function renderBackup() {
  const rows = (db.backups || [])
    .map(
      (b) =>
        '<div class="insetRow withIcon">' +
        '<div class="rowLead">' +
        rowSq('History', b.isCurrent ? '#34c759' : '#ff9f0a', !b.isCurrent) +
        '<div class="rowText">' +
        '<div class="rowTitle">' +
        '<b>' + esc(b.title) + '</b>' +
        '<span class="badge">' + esc(b.slotId) + '</span>' +
        '<span class="badge blue">' + esc(b.kind) + '</span>' +
        (b.isCurrent ? '<span class="badge good">与当前磁盘完全一致</span>' : '') +
        '</div>' +
        '<small>备份时间 ' + fmtDate(b.time, true) + (b.note ? ' · ' + esc(b.note) : '') + ' · SHA-256 ' + esc(b.hash.slice(0, 12)) + '…</small>' +
        '</div>' +
        '</div>' +
        '<div class="rowCtrl">' +
        btn('confirmRestore:' + encodeURIComponent(b.id), '还原此快照', 'RotateCcw', b.isCurrent ? 'btn' : 'tinted') +
        '</div>' +
        '</div>'
    )
    .join('');

  return (
    '<div class="canvas">' +
    '<div class="insetGroup">' +
    '<div class="insetRow withIcon">' +
    '<div class="rowLead">' +
    rowSq('ShieldCheck', '#34c759') +
    '<div class="rowText">' +
    '<div class="rowTitle"><b>独立外部备份金库</b></div>' +
    '<small>所有备份均隔离存储在 ' + esc(backupRootPath) + '，绝不污染 VODKA 游戏存档扫描目录；还原前均自动预检数字签名与校验和。</small>' +
    '</div>' +
    '</div>' +
    '<div class="rowCtrl">' +
    btn('openFolder:backup', '打开备份文件夹', 'FolderOpen', 'btn') +
    btn('createBackupNow', '立即创建快照', 'Plus', 'blue') +
    '</div>' +
    '</div>' +
    '</div>' +
    '<section class="groupSection">' +
    '<div class="groupHead"><h3>可用存档快照 (' + db.backups.length + ')</h3></div>' +
    (rows ? '<div class="insetGroup">' + rows + '</div>' : emptyState('尚无存档快照', '点击右上角「立即创建快照」或在保存修改时自动生成。', 'History')) +
    '</section>' +
    '</div>'
  );
}

// ===========================================================================
// 异步卡片缩略图水合与主视图渲染调度
// ===========================================================================
async function hydrateMediaCards() {
  const nodes = $$('[data-card]');
  for (const el of nodes) {
    const spec = el.dataset.card;
    if (!spec) continue;
    const [kind, file] = spec.split(':');
    if (!file) continue;
    if (cardCache.has(spec)) {
      const url = cardCache.get(spec);
      if (url) applyThumbImg(el, url);
      continue;
    }
    request('card', { kind, file })
      .then((url) => {
        cardCache.set(spec, url || '');
        if (url && el.isConnected) applyThumbImg(el, url);
      })
      .catch(() => {});
  }
}

function applyThumbImg(container, dataUrl) {
  const fb = container.querySelector('.thumbFallback');
  if (fb) fb.remove();
  if (!container.querySelector('img')) {
    const img = document.createElement('img');
    img.src = dataUrl;
    img.alt = '';
    container.prepend(img);
  }
}

function draw() {
  shell();
  const body = $('#body');
  if (view === 'saves' || !db) {
    body.innerHTML = renderSavesFinder();
    return;
  }
  const renderers = {
    home: renderHome,
    finance: renderFinance,
    chars: renderChars,
    rpg: renderRpg,
    vehicles: renderVehicles,
    weapons: renderWeapons,
    inventory: renderInventory,
    wardrobe: renderWardrobe,
    world: renderWorld,
    stats: renderStats,
    blocks: renderBlocks,
    backup: renderBackup,
  };
  body.innerHTML = (renderers[view] || renderHome)();
  hydrateMediaCards();
}

// ===========================================================================
// 弹窗：保存前更改审阅、设置面板、车牌、车型、0x2A 车辆改装、武器与衣柜
// ===========================================================================
function openReviewModal() {
  if (!pending.size) return;
  const rows = Array.from(pending.entries())
    .map(
      ([k, item]) =>
        '<div class="insetRow">' +
        '<div class="rowText"><div class="rowTitle"><b>' + esc(item.name) + '</b></div><small>' + esc(item.desc) + '</small></div>' +
        '<div class="rowCtrl">' + btn('dropChange:' + encodeURIComponent(k), '移除', '', 'link') + '</div>' +
        '</div>'
    )
    .join('');

  const isRunning = (db?.game || scanData.game) === 'running';
  modal(
    '确认保存 ' + pending.size + ' 项更改',
    (isRunning
      ? '<div class="summaryBox" style="background:var(--orange-soft);color:var(--orange-ink);margin-top:0;margin-bottom:12px">检测到 GTA 6 主程序正在运行。建议先退出游戏再写入存档，避免游戏退出时覆盖。</div>'
      : '') +
      '<p style="margin-bottom:10px">写入前将自动在外部备份库创建原档快照，并执行 17 轮白盒密码加密、三道有符号校验和与磁盘解密回读核验：</p>' +
      '<div class="insetGroup">' + rows + '</div>',
    btn('discardAll', '全部放弃', '', 'red') + btn('dismiss', '继续编辑', '', 'btn') + btn('commitSave', '立即备份并写入存档', 'Save', 'blue'),
    true
  );
}

function openSettingsModal() {
  const curV = versionInfo?.current || appVer;
  const baseV = versionInfo?.base || curV;
  const prepV = versionInfo?.prepared;
  const canRollback = curV !== baseV;

  modal(
    '设置与软件更新',
    '<section class="groupSection" style="margin-bottom:16px">' +
      '<div class="groupHead"><h3>软件更新（GitHub 正式版签名通道）</h3></div>' +
      '<div class="insetGroup">' +
      '<div class="insetRow withIcon">' +
      '<div class="rowLead">' +
      rowSq('ArrowUp', '#0071e3') +
      '<div class="rowText">' +
      '<div class="rowTitle"><b>罪城档案 · ViceArchive v' + esc(curV) + '</b>' +
      (prepV ? '<span class="badge good">v' + esc(prepV) + ' 已就绪</span>' : '<span class="badge blue">Apple Design</span>') +
      '</div>' +
      '<small>' +
      (prepV
        ? '新版本 v' + esc(prepV) + ' 已通过 SHA-256 与 Ed25519 签名校验，重启后即可启用'
        : canRollback
        ? '当前运行热更新版本（便携包随附基座版本为 v' + esc(baseV) + '）'
        : '仅在手动点击「检查更新」时访问 GitHub Releases 并验证 Ed25519 数字签名') +
      '</small>' +
      '</div>' +
      '</div>' +
      '<div class="rowCtrl">' +
      (canRollback ? btn('updateBack', '恢复随附版本', 'RotateCcw', 'btn') : '') +
      btn('updateCheck', prepV ? '重启生效' : '检查更新', prepV ? 'Check' : 'RefreshCw', 'blue') +
      '</div>' +
      '</div>' +
      '</div>' +
      '</section>' +
      '<section class="groupSection">' +
      '<div class="groupHead"><h3>原生密码学引擎与隔离备份状态</h3></div>' +
      '<div class="insetGroup">' +
      '<div class="insetRow"><div class="rowText"><div class="rowTitle"><b>原生加解密与签名管线</b></div><small>17 轮 TFIT 白盒密码 + Zlib + 三道有符号 JOAAT + 车辆 RVA 0x007e0400 CRC</small></div><span class="badge good">已就绪</span></div>' +
      '<div class="insetRow"><div class="rowText"><div class="rowTitle"><b>官方数据字典规模</b></div><small>327 款载具 · 27,400 项改装件 · 308 棵武器原厂配件树 · 10,264 件服饰 · 1,458 款刺青 · 145 个章节任务</small></div></div>' +
      '<div class="insetRow"><div class="rowText"><div class="rowTitle"><b>隔离备份金库</b></div><small>' + esc(backupRootPath) + '</small></div>' +
      '<div class="rowCtrl">' + btn('openFolder:backup', '打开目录', 'FolderOpen', 'btn') + '</div></div>' +
      '</div>' +
      '</section>',
    btn('updateWeb', 'GitHub 发布页', 'ArrowUpRight', 'link') + '<div class="grow"></div>' + btn('dismiss', '完成', '', 'blue')
  );
}

function updateSheet(msg = '', loading = false) {
  const x = updateOffer;
  const v = versionInfo || { current: appVer, base: appVer, prepared: null };
  const done = v.prepared;
  const title = done
    ? '新版本 v' + done + ' 已就绪，重启后生效'
    : loading
    ? '正在下载并校验签名更新包'
    : msg
    ? '暂时无法完成更新'
    : x?.available
    ? '发现新版本 v' + x.version
    : '当前已是最新正式版';

  const headIcon = done || (!msg && !x?.available) ? 'CircleCheck' : 'ArrowUp';
  const headColor = done ? '#28cd41' : msg ? '#ff9500' : '#0071e3';
  const head =
    '<div class="updateCardHead">' +
    rowSq(headIcon, headColor) +
    '<div><b>' + esc(title) + '</b><small>罪城档案 v' + esc(v.current) + (x?.available ? ' → v' + esc(x.version) : '') + '</small></div>' +
    '</div>';

  let body = msg ? '<p style="color:var(--orange-ink);margin-bottom:8px">' + esc(msg) + '</p>' : '';
  if (msg && x?.available) {
    body += '<p>可点击「重新检查」重试，或点击左下角「发布页」在浏览器下载完整便携包。</p>';
  }
  if (loading) {
    body +=
      '<progress id="releaseProgress" class="appleProgress" max="100" value="0"></progress>' +
      '<p id="releaseStatus">正在连接 GitHub Releases…</p>';
  } else if (done) {
    body += '<p>已完整校验 v' + esc(done) + ' 的 GitHub SHA-256 摘要与内置公钥对应的 Ed25519 数字签名。可以立即重启启用新版，或稍后下次启动时自动生效。</p>';
  } else if (x?.available && !msg) {
    const cleanNotes = String(x.notes || '')
      .replace(/^#+\s*/gm, '')
      .replace(/\*\*/g, '')
      .replace(/`/g, '')
      .trim();
    body +=
      (cleanNotes ? '<div class="updateNotesBox">' + esc(cleanNotes) + '</div>' : '') +
      (x.ready
        ? '<p>签名应用更新包约 ' + (x.size / 1048576).toFixed(2) + ' MiB。下载后会自动校验 Ed25519 签名与全部文件，确认重启前可继续安全编辑当前存档。</p>'
        : '<p>此版本涉及底层运行库升级，需下载完整便携压缩包，请点击左下角「发布页」获取。</p>');
  } else if (!msg) {
    body += '<p>当前运行的 v' + esc(v.current) + ' 已是 GitHub 上的最新正式版。检查更新仅通过只读隔离会话访问本项目发布页。</p>';
  }

  let foot = loading
    ? btn('updateCancel', '取消下载', '', 'btn')
    : btn('settings', '返回设置', '', 'btn') + btn('updateWeb', '发布页', 'ArrowUpRight', 'link') + '<div class="grow"></div>';
  if (!loading) {
    if (done) foot += btn('updateRestart', '立即重启', 'Check', 'blue');
    else if (x?.available && x.ready && !msg) foot += btn('updateDownload', '下载并校验', 'ArrowDown', 'blue');
    else if (msg) foot += btn('updateCheck', '重新检查', 'RefreshCw', 'blue');
    else foot += btn('dismiss', '完成', '', 'blue');
  }
  modal('软件更新', head + body, foot);
}

async function handleUpdateAction(key) {
  if (key === 'updateCancel') {
    api.window('updateCancel');
    return;
  }
  if (key === 'updateWeb') {
    await request('updateWeb', null, '正在打开 GitHub 发布页…');
    return;
  }
  if (key === 'updateBack') {
    modal(
      '恢复随附基座版本？',
      '<p>重启后将切回完整便携包内置的随附版本 <b>v' + esc(versionInfo?.base || appVer) + '</b>，你的所有游戏存档与外部快照备份均保持完好不变。</p>',
      btn('settings', '返回设置', '', 'btn') + btn('updateReset', '恢复并立即重启', 'RotateCcw', 'blue')
    );
    return;
  }
  if (['updateDownload', 'updateRestart', 'updateReset'].includes(key) && pending.size) {
    throw new Error('当前有未保存的存档更改，请先保存或撤销后再更新软件。');
  }
  try {
    if (key === 'updateCheck') {
      updateOffer = null;
      if (!versionInfo?.prepared) {
        updateOffer = await request('updateCheck', null, '正在检查 GitHub 最新正式版…');
      }
      updateSheet();
      return;
    }
    if (key === 'updateDownload') {
      const target = updateOffer?.version;
      updateSheet('', true);
      busy = true;
      try {
        const r = await api.call('updateDownload', target);
        if (r?.error) throw new Error(r.error);
        versionInfo.prepared = r.value;
        shell();
      } finally {
        busy = false;
      }
      updateSheet();
      return;
    }
    if (key === 'updateRestart' || key === 'updateReset') {
      await request(key, null, '正在重启罪城档案…');
    }
  } catch (e) {
    updateSheet(e.message || '请稍后重试。');
  }
}

function receiveUpdateProgress(n) {
  const bar = $('#releaseProgress');
  if (bar) {
    bar.value = n;
    const st = $('#releaseStatus');
    if (st) st.textContent = n >= 99 ? '正在校验 Ed25519 数字签名与文件完整性…' : '已下载 ' + n + '%';
  }
}

// ===========================================================================
// 路由动作处理器
// ===========================================================================
async function route(act) {
  const parts = act.split(':');
  const key = parts[0];
  const arg1 = parts[1] ?? '';
  const arg2 = parts[2] ?? '';

  if (key === 'min' || key === 'max' || key === 'close' || key === 'quit') {
    api.window(key);
    return;
  }
  if (key === 'theme') {
    const night = document.documentElement.classList.toggle('night');
    localStorage.setItem('vice_theme', night ? 'dark' : 'light');
    shell();
    return;
  }
  if (key === 'dismiss') {
    dismiss();
    return;
  }
  if (key === 'settings') {
    openSettingsModal();
    return;
  }
  if (['updateCheck', 'updateDownload', 'updateRestart', 'updateBack', 'updateReset', 'updateWeb', 'updateCancel'].includes(key)) {
    await handleUpdateAction(key);
    return;
  }
  if (key === 'go') {
    if (arg1 === 'saves' || db) move(arg1);
    return;
  }
  if (key === 'openFinanceChar') {
    charTab = arg1;
    move('finance');
    return;
  }
  if (key === 'openTattooCatalog') {
    wardSub = 'tattoos';
    move('wardrobe');
    return;
  }
  if (key === 'charTab') {
    charTab = arg1;
    draw();
    return;
  }
  if (key === 'owner') {
    ownerFilter = arg1;
    page = 0;
    draw();
    return;
  }
  if (key === 'cat') {
    catFilter = parts.slice(1).join(':');
    page = 0;
    draw();
    return;
  }
  if (key === 'wardSub') {
    wardSub = arg1;
    catFilter = '全部';
    query = '';
    page = 0;
    draw();
    return;
  }
  if (key === 'worldSub') {
    worldSub = arg1;
    catFilter = '全部';
    query = '';
    page = 0;
    draw();
    return;
  }
  if (key === 'blockKind') {
    blockKindFilter = arg1;
    draw();
    return;
  }
  if (key === 'page') {
    page = Math.max(0, Number(arg1) || 0);
    draw();
    $('#body').scrollTop = 0;
    return;
  }

  // --- 扫描、打开、刷新、保存与备份 ---
  if (key === 'rescan') {
    scanData = await request('scan', null, '正在重新扫描本机存档…');
    draw();
    toast('已扫描到 ' + scanData.total + ' 个存档版本');
    return;
  }
  if (key === 'chooseDir') {
    const res = await request('chooseDir', null, '正在扫描所选存档目录…');
    if (res) {
      scanData = res;
      draw();
      toast('目录扫描完成，共发现 ' + scanData.total + ' 个版本');
    }
    return;
  }
  if (key === 'openSave') {
    const targetDir = decodeURIComponent(parts.slice(1).join(':'));
    db = await request('openSave', targetDir, '正在解密并解析 82 个存档数据块…');
    pending.clear();
    sync();
    move('home');
    toast('已打开存档：' + db.title + ' (' + db.slotId + ')');
    return;
  }
  if (key === 'refresh') {
    if (pending.size) {
      modal(
        '重新从磁盘加载？',
        '<p>当前暂存的 <b>' + pending.size + '</b> 项未保存更改将被清空，并重新读取磁盘原档。</p>',
        btn('dismiss', '取消', '', 'btn') + btn('forceRefresh', '放弃更改并重读', 'RefreshCw', 'red')
      );
      return;
    }
    db = await request('reload', null, '正在从磁盘重新加载存档…');
    draw();
    toast('已同步磁盘最新状态');
    return;
  }
  if (key === 'forceRefresh') {
    dismiss();
    pending.clear();
    db = await request('reload', null, '正在从磁盘重新加载存档…');
    sync();
    draw();
    toast('已放弃未保存更改并重新加载');
    return;
  }
  if (key === 'copyPath') {
    const p = decodeURIComponent(parts.slice(1).join(':'));
    await request('copyPath', p);
    toast('路径已复制到剪贴板');
    return;
  }
  if (key === 'openFolder') {
    const p = arg1 === 'source' || arg1 === 'backup' ? arg1 : decodeURIComponent(parts.slice(1).join(':'));
    await request('folder', p);
    return;
  }
  if (key === 'review') {
    openReviewModal();
    return;
  }
  if (key === 'dropChange') {
    const k = decodeURIComponent(parts.slice(1).join(':'));
    pending.delete(k);
    sync();
    if (!pending.size) dismiss();
    else openReviewModal();
    draw();
    return;
  }
  if (key === 'discardAllConfirm') {
    modal(
      '撤销全部未保存更改？',
      '<p>将清空当前暂存的 <b>' + pending.size + '</b> 项修改，恢复为磁盘上的存档状态。</p>',
      btn('dismiss', '取消', '', 'btn') + btn('discardAll', '全部撤销', 'RotateCcw', 'red')
    );
    return;
  }
  if (key === 'discardAll') {
    pending.clear();
    dismiss();
    sync();
    draw();
    toast('已撤销全部未保存更改');
    return;
  }
  if (key === 'commitSave') {
    const payload = {};
    for (const [k, v] of pending.entries()) payload[k] = v.value;
    dismiss();
    db = await request('save', payload, '正在创建自动备份、加密签名并核验写回…');
    pending.clear();
    scanData = await request('scan', null, '正在刷新存档列表…');
    sync();
    draw();
    toast('保存成功！已自动备份并通过三道校验和与解密回读验证');
    return;
  }
  if (key === 'createBackupNow') {
    db.backups = await request('backup', null, '正在创建外部存档快照…');
    draw();
    toast('已在独立备份金库创建新快照');
    return;
  }
  if (key === 'confirmRestore') {
    const bid = decodeURIComponent(parts.slice(1).join(':'));
    const b = db.backups.find((x) => x.id === bid);
    if (!b) return;
    draft = { bid };
    modal(
      '还原至此存档快照？',
      '<p>即将把当前槽位 <b>' + esc(db.slotId) + '</b> 还原为快照 <b>' + esc(b.title) + '</b>（备份于 ' + fmtDate(b.time, true) + '）。</p>' +
        '<div class="summaryBox">还原前程序会自动为当前磁盘进度创建一份保护备份，并预检目标快照的数字签名完整性。</div>',
      btn('dismiss', '取消', '', 'btn') + btn('doRestore', '确认无损还原', 'RotateCcw', 'blue')
    );
    return;
  }
  if (key === 'doRestore') {
    const { bid } = draft;
    dismiss();
    db = await request('restore', bid, '正在校验快照签名并无损还原…');
    pending.clear();
    scanData = await request('scan', null, '正在刷新状态…');
    sync();
    draw();
    toast('已无损还原至所选快照！');
    return;
  }

  if (!db) return;

  // --- 标题、主角切换与一键快捷调优 ---
  if (key === 'renameTitle') {
    modal(
      '修改存档显示标题',
      '<p>自定义游戏读档菜单中显示的标题名称：</p>' +
        '<label>存档标题</label>' +
        input('modalTitleInput', 'text', G('title', db.title), 'maxlength="60"'),
      modalButtons('saveRenameTitle')
    );
    $('#modalTitleInput')?.select();
    return;
  }
  if (key === 'saveRenameTitle') {
    const nv = $('#modalTitleInput').value.trim();
    if (!nv) throw new Error('存档标题不能为空。');
    stage('title', db.title, nv, '存档显示标题', db.title + ' → ' + nv);
    dismiss();
    draw();
    return;
  }
  if (key === 'toggleProtagonist' || key === 'setActiveProtagonist') {
    const cur = G('player:activeProtagonist', db.player.activeProtagonist);
    const next = key === 'setActiveProtagonist' ? arg1 : cur === 'lucia' ? 'jason' : 'lucia';
    stage(
      'player:activeProtagonist',
      db.player.activeProtagonist,
      next,
      '读档默认操控主角',
      (db.player.activeProtagonist === 'lucia' ? '露西亚' : '杰森') + ' → ' + (next === 'lucia' ? '露西亚' : '杰森')
    );
    draw();
    toast('读档操控角色已切换为：' + (next === 'lucia' ? '露西亚' : '杰森'));
    return;
  }

  if (key === 'quickMaxFinance') {
    for (const who of ['lucia', 'jason']) {
      const whoZh = who === 'lucia' ? '露西亚' : '杰森';
      const rawFin = db.finances[who];
      if (rawFin.bankFrozen) stage('bank_unfreeze:' + who, false, true, whoZh + ' · 银行账户解冻', '移除剧情冻结标记', true);
      if (!rawFin.allBankTiersUnlocked) {
        stage('bank_unlock_tiers:' + who, false, true, whoZh + ' · 解锁 5 阶银行上限', '开通支票 $200.5万 + 储蓄 $200万全阶容器', true);
      }
      const eff = getEffectiveFinance(who);
      for (const ac of eff.accounts) {
        if (!ac.effInit) continue;
        const target = ac.hasDynamicVault ? Math.max(ac.effVanillaCap, 500000) : ac.effVanillaCap;
        if (target > 0 && ac.effAmount < target) {
          stage(ac.akey, null, { amount: target, allowRuntimeCap: false }, whoZh + ' · ' + ac.name, '$' + num(ac.amount) + ' → $' + num(target), true);
        }
      }
    }
    sync();
    draw();
    toast('已解冻并拉满双主角全 5 阶银行与随身账户（合计超 $815 万）');
    return;
  }

  if (key === 'quickMaxVitalsRpg') {
    stage('player:health', db.player.health, 200, '当前角色生命值', Math.round(db.player.health) + ' → 200 (标准满血)', true);
    stage('player:armor', db.player.armor, 150, '当前角色防弹护甲', Math.round(db.player.armor) + ' → 150 (全躯干满甲)', true);
    for (const who of ['lucia', 'jason']) {
      const whoZh = who === 'lucia' ? '露西亚' : '杰森';
      const rc = db.rpg[who];
      if (!rc) continue;
      for (const m of dict.rpg_attributes || []) {
        if (m.isMirror) continue;
        const target = m.idx === 36 ? 0 : m.max;
        const raw = rc.attrs[m.idx] ?? 0;
        if (raw !== target) {
          stage('rpg:' + rc.c30Index + ':' + m.idx, raw, target, whoZh + ' · ' + m.name, raw + ' → ' + target, true);
        }
      }
    }
    sync();
    draw();
    toast('已将生命升至 200、护甲升至 150，并拉满双主角全部专精属性');
    return;
  }

  if (key === 'quickUnlockShops') {
    const ws = getEffectiveWorldState();
    if (!ws.wp.shops.allUnlocked) {
      stage('unlock_shops:all', false, true, '解锁全州 3,077 项商店与纹身目录', '开放露西亚 1,624 项 + 杰森 1,453 项服饰、纹身与改车坊目录');
    }
    draw();
    toast('已暂存解锁全州 3,077 项商店目录，点击右上角保存生效');
    return;
  }

  if (key === 'quickClearHeat') {
    stage('clear_heat:all', false, true, '洗清全州八大辖区热度与犯罪案底', '清零 8 大区域警方/帮派态势热度与 5 类犯罪档案记录');
    draw();
    toast('已暂存洗清全州通缉热度与犯罪案底');
    return;
  }

  // --- 金融与银行操作 ---
  if (key === 'unfreezeBank') {
    const who = arg1;
    const whoZh = who === 'lucia' ? '露西亚' : '杰森';
    stage('bank_unfreeze:' + who, false, true, whoZh + ' · 解除银行冻结', '移除 BANK_FROZEN 剧情冻结限制');
    draw();
    toast('已解除 ' + whoZh + ' 的手机银行冻结');
    return;
  }
  if (key === 'unlockAllBankTiers') {
    const who = arg1;
    const whoZh = who === 'lucia' ? '露西亚' : '杰森';
    if (db.finances[who]?.bankFrozen) {
      stage('bank_unfreeze:' + who, false, true, whoZh + ' · 解除银行冻结', '移除 BANK_FROZEN 剧情冻结限制', true);
    }
    stage('bank_unlock_tiers:' + who, false, true, whoZh + ' · 解锁全 5 阶银行上限', '开通支票 $2,005,000 + 储蓄 $2,000,000 全部 5 阶容器');
    draw();
    toast('已为 ' + whoZh + ' 解锁全 5 阶银行上限（支票 $200.5万 + 储蓄 $200万）');
    return;
  }
  if (key === 'fillAcctVanilla') {
    const who = arg1;
    const acctKey = arg2;
    const whoZh = who === 'lucia' ? '露西亚' : '杰森';
    const fin = getEffectiveFinance(who);
    const ac = fin.accounts.find((x) => x.key === acctKey);
    if (!ac || !ac.effInit) return;
    const target = allowRuntimeCashCap
      ? ac.effSafeHardCap
      : ac.hasDynamicVault
      ? Math.max(ac.effVanillaCap, 1000000)
      : ac.effVanillaCap;
    stage(
      ac.akey,
      null,
      { amount: target, allowRuntimeCap: allowRuntimeCashCap },
      whoZh + ' · ' + ac.name,
      '$' + num(ac.amount) + ' → $' + num(target)
    );
    draw();
    return;
  }
  if (key === 'maxAllVanillaAccounts') {
    const who = arg1;
    const whoZh = who === 'lucia' ? '露西亚' : '杰森';
    const fin = getEffectiveFinance(who);
    for (const ac of fin.accounts) {
      if (!ac.effInit) continue;
      const target = allowRuntimeCashCap
        ? ac.effSafeHardCap
        : ac.hasDynamicVault
        ? Math.max(ac.effVanillaCap, 1000000)
        : ac.effVanillaCap;
      if (target > 0) {
        stage(ac.akey, null, { amount: target, allowRuntimeCap: allowRuntimeCashCap }, whoZh + ' · ' + ac.name, '$' + num(ac.amount) + ' → $' + num(target), true);
      }
    }
    sync();
    draw();
    toast('已填满 ' + whoZh + ' 当前全部已开通账户');
    return;
  }
  if (key === 'toggleRuntimeCapMode') {
    allowRuntimeCashCap = !allowRuntimeCashCap;
    draw();
    toast(allowRuntimeCashCap ? '已开启单槽 $2,500 万运行时扩展上限模式' : '已切换回严格原版存档上限模式');
    return;
  }
  if (key === 'inspectAcctSlots') {
    const who = arg1;
    const acctKey = arg2;
    const fin = getEffectiveFinance(who);
    const ac = fin.accounts.find((x) => x.key === acctKey);
    if (!ac) return;
    const schemaList = acctKey === 'savings' ? dict.financial_schema?.savingsTiers : acctKey === 'checking' ? dict.financial_schema?.checkingTiers : null;
    const rows = schemaList
      ? schemaList
          .map((t) => {
            const unlocked = t.tier <= ac.effUnlockedTiers;
            const existing = ac.slots?.find((s) => s.tier === t.tier);
            return (
              '<div class="insetRow">' +
              '<div class="rowText"><div class="rowTitle"><b>' + esc(t.name) + '</b>' +
              (unlocked ? '<span class="badge good">已解锁</span>' : '<span class="badge">未解锁</span>') +
              '</div><small>本阶独立容量 $' + num(t.cap) + ' · 累计总额度 $' + num(t.cumCap) + '</small></div>' +
              '<div class="rowCtrl"><b>$' + num(existing ? existing.amount : 0) + '</b></div>' +
              '</div>'
            );
          })
          .join('')
      : (ac.slots || [])
          .map(
            (s) =>
              '<div class="insetRow"><div class="rowText"><div class="rowTitle"><b>' + esc(s.name) + '</b></div>' +
              '<small>单格上限 ' + (s.vanillaCap < 0 ? '弹性金库格' : '$' + num(s.vanillaCap)) + '</small></div>' +
              '<div class="rowCtrl"><b>$' + num(s.amount) + '</b></div></div>'
          )
          .join('');
    modal(
      ac.name + ' · 分阶储蓄槽结构',
      '<p style="margin-bottom:10px">GTA 6 通过多级递进子容器管理存款上限。修改总额时，引擎会按以下阶位容量依次自动分账写入：</p>' +
        '<div class="insetGroup">' + rows + '</div>',
      btn('dismiss', '关闭', '', 'blue')
    );
    return;
  }

  // --- 体征、体型与 RPG ---
  if (key === 'setVital') {
    const fld = arg1;
    const v = Number(arg2);
    if (fld === 'health') stage('player:health', db.player.health, v, '当前角色生命值', Math.round(db.player.health) + ' → ' + v);
    else stage('player:armor', db.player.armor, v, '当前角色防弹护甲', Math.round(db.player.armor) + ' → ' + v);
    draw();
    return;
  }
  if (key === 'bodyPreset') {
    const who = arg1;
    const preset = arg2;
    const whoZh = who === 'lucia' ? '露西亚' : '杰森';
    const app = db.appearance[who];
    const rc = db.rpg[who];
    const map = {
      slim: { fat: -0.55, muscle: 0.15, tone: 0.45, woff: -0.35, label: '流线纤细' },
      balanced: { fat: 0.0, muscle: 0.25, tone: 0.2, woff: 0.0, label: '标准匀称' },
      athletic: { fat: -0.35, muscle: 0.85, tone: 0.75, woff: 0.15, label: '健美塑形' },
    }[preset];
    if (!app || !map) return;
    stage('metab:' + app.c37Index + ':fat', app.fat, map.fat, whoZh + ' · 体脂比例', app.fat + ' → ' + map.fat, true);
    stage('metab:' + app.c37Index + ':muscle', app.muscle, map.muscle, whoZh + ' · 肌肉维度', app.muscle + ' → ' + map.muscle, true);
    stage('metab:' + app.c37Index + ':physiqueTone', app.physiqueTone, map.tone, whoZh + ' · 体态张力', app.physiqueTone + ' → ' + map.tone, true);
    if (rc) stage('rpg:' + rc.c30Index + ':weightOffset', rc.weightOffset, map.woff, whoZh + ' · 体重偏移', rc.weightOffset + ' → ' + map.woff, true);
    sync();
    draw();
    toast('已应用 ' + whoZh + ' 体型预设：' + map.label);
    return;
  }
  if (key === 'refillMetabPools') {
    const ci = Number(arg1);
    const who = db.appearance.lucia?.c37Index === ci ? 'lucia' : 'jason';
    const whoZh = who === 'lucia' ? '露西亚' : '杰森';
    const app = db.appearance[who];
    const targetE = Math.max(1500, app.energyPool);
    const targetS = Math.max(3000, app.staminaPool);
    stage('metab:' + ci + ':energyPool', app.energyPool, targetE, whoZh + ' · 日常精力池', app.energyPool + ' → ' + num(targetE), true);
    stage('metab:' + ci + ':staminaPool', app.staminaPool, targetS, whoZh + ' · 耐力储备池', app.staminaPool + ' → ' + num(targetS));
    draw();
    toast('已补满 ' + whoZh + ' 的精力与耐力储备池');
    return;
  }
  if (key === 'inspectOutfitModal') {
    const who = arg1;
    const oidx = Number(arg2);
    const o = db.appearance[who]?.outfits?.find((x) => x.index === oidx);
    if (!o) return;
    const rows = o.pieces
      .map(
        (p) =>
          '<div class="insetRow"><div class="rowText"><div class="rowTitle"><b>' + esc(p.name) + '</b></div><small>' + esc(p.slotZh) + '</small></div></div>'
      )
      .join('');
    modal(
      o.name + ' · 穿搭部件清单',
      rows ? '<div class="insetGroup">' + rows + '</div>' : '<p>该套装槽当前未配置独立服饰部件。</p>',
      btn('dismiss', '关闭', '', 'blue')
    );
    return;
  }
  if (key === 'maxCharRpg') {
    const who = arg1;
    const whoZh = who === 'lucia' ? '露西亚' : '杰森';
    const rc = db.rpg[who];
    let cnt = 0;
    for (const m of dict.rpg_attributes || []) {
      if (m.isMirror) continue;
      const target = m.idx === 36 ? 0 : m.max;
      const rkey = 'rpg:' + rc.c30Index + ':' + m.idx;
      const raw = rc.attrs[m.idx] ?? 0;
      if (G(rkey, raw) !== target) {
        stage(rkey, raw, target, whoZh + ' · ' + m.name, raw + ' → ' + target, true);
        cnt++;
      }
    }
    sync();
    draw();
    toast(cnt ? '已将 ' + whoZh + ' 的 ' + cnt + ' 项属性升至最佳满级状态' : whoZh + ' 所有属性均已处于满级状态');
    return;
  }

  // --- 个人载具库、车牌、车型与 0x2A 改装件槽位编辑 ---
  if (key === 'setActivePv') {
    const cidx = Number(arg1);
    const ridx = Number(arg2);
    for (const k of Array.from(pending.keys())) {
      if (k.startsWith('pv:') && pending.get(k).value?.setActive) {
        const nextVal = { ...pending.get(k).value };
        delete nextVal.setActive;
        if (!Object.keys(nextVal).length) pending.delete(k);
        else pending.get(k).value = nextVal;
      }
    }
    const v = db.vehicles.personal.find((x) => x.containerIndex === cidx && x.rowIndex === ridx);
    const pvKey = 'pv:' + cidx + ':' + ridx;
    const cur = { ...G(pvKey, {}), setActive: true };
    stage(pvKey, null, cur, '设为当前主车 · ' + v.name, '读档默认激活并同步世界载具 UID');
    draw();
    toast('已将 ' + v.name + ' 设为当前激活个人主车');
    return;
  }
  if (key === 'editPlateModal') {
    const bid = Number(arg1);
    const v = db.vehicles.personal.find((x) => x.blobIdS32 === bid) || db.vehicles.blobs.find((x) => x.blobIdS32 === bid);
    if (!v) return;
    draft = { bid, v };
    modal(
      '定制车牌号 · ' + v.name,
      '<p>支持最多 8 位大写英文字母、数字与空格。保存时自动调用原生车辆校验函数重算 CRC：</p>' +
        '<label>8 位雷奥奈达车牌号</label>' +
        input('modalPlateInput', 'text', G('plate:' + bid, v.plate), 'maxlength="8" style="text-transform:uppercase;font-family:Consolas,monospace;font-weight:700;letter-spacing:2px"'),
      modalButtons('savePlateModal')
    );
    $('#modalPlateInput')?.select();
    return;
  }
  if (key === 'savePlateModal') {
    const { bid, v } = draft;
    const clean = $('#modalPlateInput').value.toUpperCase().replace(/[^A-Z0-9 ]/g, '').slice(0, 8).trim();
    if (!clean) throw new Error('车牌号至少需要包含 1 个字母或数字。');
    stage('plate:' + bid, v.plate, clean, v.name + ' · 定制车牌', (v.plate || '空') + ' → ' + clean);
    dismiss();
    draw();
    return;
  }
  if (key === 'editPvModal') {
    const cidx = Number(arg1);
    const ridx = Number(arg2);
    const v = db.vehicles.personal.find((x) => x.containerIndex === cidx && x.rowIndex === ridx);
    const pvKey = 'pv:' + cidx + ':' + ridx;
    const patch = G(pvKey, {});
    const curVehId = patch.newVehId || v.vehId;
    const curFolder = patch.folder ?? v.folder;
    const curRadio = patch.radioS32 ?? v.radioS32;
    draft = { v, pvKey };
    modal(
      '更换车型与车库归属 · ' + v.name,
      '<label>搜索 327 款官方载具目录</label>' +
        input('vehCatalogFilter', 'search', '', 'placeholder="输入中文车名或英文代号快速筛选…"') +
        '<label>选择目标车型</label>' +
        '<select id="modalPvVehId">' +
        dict.vehicles
          .filter((x) => x.label)
          .map((x) => opt(x.id, x.name + ' (' + x.id + ')', curVehId))
          .join('') +
        '</select>' +
        '<label>归属个人车库</label>' +
        '<select id="modalPvFolder">' +
        opt(576059957, '露西亚个人车库', curFolder) +
        opt(134948307, '杰森个人车库', curFolder) +
        '</select>' +
        '<label>默认车载广播电台</label>' +
        '<select id="modalPvRadio">' +
        dict.radios.map((r) => opt(r.s32, r.name, curRadio)).join('') +
        '</select>',
      modalButtons('savePvModal')
    );
    return;
  }
  if (key === 'savePvModal') {
    const { v, pvKey } = draft;
    const prev = G(pvKey, {});
    const nvid = $('#modalPvVehId').value;
    const nfolder = Number($('#modalPvFolder').value);
    const nradio = Number($('#modalPvRadio').value);
    const patch = {};
    const notes = [];
    if (prev.setActive) patch.setActive = true;
    if (nvid && nvid !== v.vehId) {
      patch.newVehId = nvid;
      const vm = dict.vehicles.find((x) => x.id === nvid);
      notes.push('车型 → ' + (vm ? vm.name : nvid));
    }
    if (nfolder !== v.folder) {
      patch.folder = nfolder;
      notes.push('车库 → ' + (nfolder === 576059957 ? '露西亚' : '杰森'));
    }
    if (nradio !== v.radioS32) {
      patch.radioS32 = nradio;
      const rm = dict.radios.find((r) => r.s32 === nradio);
      notes.push('电台 → ' + (rm ? rm.name.split(' · ')[0] : nradio));
    }
    if (!Object.keys(patch).length) pending.delete(pvKey);
    else stage(pvKey, null, patch, '个人载具 · ' + v.name, notes.join('，') || '设为主车');
    dismiss();
    draw();
    return;
  }
  if (key === 'editVehModsModal') {
    const bid = Number(arg1);
    const v = db.vehicles.personal.find((x) => x.blobIdS32 === bid) || db.vehicles.blobs.find((x) => x.blobIdS32 === bid);
    if (!v || !v.installedMods?.length) return;
    draft = { bid, v };
    const presets = dict.veh_mod_presets || [];
    const rows = v.installedMods
      .map((m) => {
        const mkey = 'veh_mod:' + bid + ':' + m.slotIndex;
        const curHash = G(mkey, m.hash);
        const sameCat = presets.filter((p) => p.category === m.category);
        const pool = sameCat.length ? sameCat : presets.slice(0, 120);
        return (
          '<div class="insetRow">' +
          '<div class="rowText"><div class="rowTitle"><b>槽位 #' + (m.slotIndex + 1) + ' · ' + esc(m.category) + '</b></div>' +
          '<small>原厂当前件：' + esc(m.name) + '</small></div>' +
          '<div class="rowCtrl">' +
          '<select data-vmodslot="' + m.slotIndex + '" style="width:300px">' +
          opt(m.hash, '保持原部件：' + m.name, curHash) +
          pool.filter((p) => p.hash !== m.hash).map((p) => opt(p.hash, '[' + p.category + '] ' + p.name, curHash)).join('') +
          '</select>' +
          '</div>' +
          '</div>'
        );
      })
      .join('');

    modal(
      '载具改装部件编辑 · ' + v.name,
      '<p style="margin-bottom:10px">已解析该载具持久化改装块中的 <b>' + v.installedMods.length + '</b> 个已安装部件槽位。更换通用轮毂、轮胎、卡钳、车漆或牌照框后，保存时自动重算原生车辆 CRC：</p>' +
        '<div class="insetGroup">' + rows + '</div>',
      modalButtons('saveVehModsModal'),
      true
    );
    return;
  }
  if (key === 'saveVehModsModal') {
    const { bid, v } = draft;
    const selects = $$('select[data-vmodslot]');
    for (const sel of selects) {
      const slotIdx = Number(sel.dataset.vmodslot);
      const nh = Number(sel.value);
      const origMod = v.installedMods.find((x) => x.slotIndex === slotIdx);
      if (!origMod) continue;
      const mkey = 'veh_mod:' + bid + ':' + slotIdx;
      if (nh === origMod.hash) pending.delete(mkey);
      else {
        const pm = dict.veh_mod_presets?.find((x) => x.hash === nh);
        stage(mkey, origMod.hash, nh, v.name + ' · 改装槽 #' + (slotIdx + 1), origMod.name + ' → ' + (pm ? pm.name : nh), true);
      }
    }
    dismiss();
    sync();
    draw();
    toast('已更新载具改装部件暂存清单');
    return;
  }
  if (key === 'promoteRecentModal') {
    const recIdx = Number(arg1);
    const rec = db.vehicles.recent[recIdx];
    if (!rec) return;
    draft = { recIdx, rec };
    modal(
      '街头载具转正入库 · ' + rec.name,
      '<p>选择要用 <b>' + esc(rec.name) + '</b> 替换的现有个人车库车位（原车辆的外观、车牌与全套改装数据将直接继承入库）：</p>' +
        '<label>目标替换车位</label>' +
        '<select id="modalReplacePvRow">' +
        db.vehicles.personal.map((v) => opt(v.rowIndex, '[' + v.folderName + '] ' + v.name + (v.plate ? ' · ' + v.plate : ''), 0)).join('') +
        '</select>',
      modalButtons('savePromoteRecent')
    );
    return;
  }
  if (key === 'savePromoteRecent') {
    const pvRow = Number($('#modalReplacePvRow').value);
    const targetPv = db.vehicles.personal.find((x) => x.rowIndex === pvRow);
    stage(
      'replace_pv:' + pvRow,
      null,
      { recentIndex: draft.recIdx },
      '街头载具转正入库',
      draft.rec.name + ' → 替换 ' + (targetPv ? targetPv.name : '车位 #' + pvRow)
    );
    dismiss();
    draw();
    return;
  }

  // --- 武器军械库保养与更换枪型 (自动重建官方默认配件树) ---
  if (key === 'cleanOneWeapon') {
    const cidx = Number(arg1);
    const ridx = Number(arg2);
    const w = db.weapons.find((x) => x.containerIndex === cidx && x.rowIndex === ridx);
    const wkey = 'weapon:' + cidx + ':' + ridx;
    const patch = { ...G(wkey, {}), wear: 0 };
    stage(wkey, null, patch, w.ownerName + ' · ' + w.name, '清洁保养磨损归零');
    draw();
    return;
  }
  if (key === 'cleanAllWeapons') {
    let cnt = 0;
    for (const w of db.weapons) {
      if (w.locked) continue;
      const wkey = 'weapon:' + w.containerIndex + ':' + w.rowIndex;
      const cur = G(wkey, {});
      const effWear = cur.wear ?? w.wear;
      if (effWear > 0) {
        stage(wkey, null, { ...cur, wear: 0 }, w.ownerName + ' · ' + w.name, '清洁保养磨损归零', true);
        cnt++;
      }
    }
    sync();
    draw();
    toast(cnt ? '已保养翻新 ' + cnt + ' 把有磨损的武器' : '全部武器均已处于崭新 0 磨损状态');
    return;
  }
  if (key === 'editWeaponModal') {
    const cidx = Number(arg1);
    const ridx = Number(arg2);
    const w = db.weapons.find((x) => x.containerIndex === cidx && x.rowIndex === ridx);
    const wkey = 'weapon:' + cidx + ':' + ridx;
    const patch = G(wkey, {});
    const curHash = patch.hash ?? w.hash;
    const curFolder = patch.folderU32 ?? w.folderU32;
    const curWear = patch.wear ?? w.wear;
    draft = { w, wkey };

    const curAttSummary = (w.attachments || []).length
      ? '<div class="summaryBox">当前已挂载原厂组件（' + w.attachments.length + ' 件）：' +
        w.attachments.map((a) => esc(a.name)).join('、') +
        '。更换为其他枪型时，引擎会自动剥离旧组件并按新枪官方配置装配全套默认配件树。</div>'
      : '<div class="summaryBox">更换为复合枪械时，引擎会自动为其挂载全套官方原厂默认配件树（机匣、枪管、瞄具与弹匣）。</div>';

    modal(
      '编辑武器与收纳位置 · ' + w.ownerName,
      '<label>搜索可玩武器军械库</label>' +
        input('weapCatalogFilter', 'search', '', 'placeholder="搜索手枪、突击步枪、狙击枪、霰弹枪或近战武器…"') +
        '<label>武器型号</label>' +
        '<select id="modalWeapHash">' +
        dict.weapons
          .filter((x) => x.playable !== false)
          .map((x) =>
            opt(
              x.hash,
              '[' + x.category + '] ' + x.name + (x.maker ? ' · ' + x.maker : '') + (x.hasAttachmentTree ? ' (含原厂配件树)' : ''),
              curHash
            )
          )
          .join('') +
        '</select>' +
        '<label>存放容器位置</label>' +
        '<select id="modalWeapFolder">' +
        opt(0x7a78c04d, '随身武器轮盘', curFolder) +
        opt(0xb0d77466, '个人载具后备箱枪袋', curFolder) +
        opt(0x1d2757a5, '安全屋武器柜', curFolder) +
        opt(0xc4de1c03, '随身战术工具栏', curFolder) +
        '</select>' +
        '<label>枪械磨损度 (0 = 崭新出厂, 255 = 重度磨损)</label>' +
        input('modalWeapWear', 'number', curWear, 'min="0" max="255"') +
        curAttSummary,
      modalButtons('saveWeaponModal')
    );
    return;
  }
  if (key === 'saveWeaponModal') {
    const { w, wkey } = draft;
    const nh = Number($('#modalWeapHash').value);
    const nf = Number($('#modalWeapFolder').value);
    const nw = Math.max(0, Math.min(255, Math.floor(Number($('#modalWeapWear').value) || 0)));
    const patch = {};
    const notes = [];
    if (nh !== w.hash) {
      patch.hash = nh;
      const wm = dict.weapons.find((x) => x.hash === nh);
      notes.push(w.name + ' → ' + (wm ? wm.name : nh) + ' (同步重建配件树)');
    }
    if (nf !== w.folderU32) {
      patch.folderU32 = nf;
      notes.push('位置 → ' + (dict.folders[String(nf >>> 0)] || nf));
    }
    if (nw !== w.wear) {
      patch.wear = nw;
      notes.push('磨损 ' + w.wear + ' → ' + nw);
    }
    if (!Object.keys(patch).length) pending.delete(wkey);
    else stage(wkey, null, patch, w.ownerName + ' · 武器军械', notes.join('，'));
    dismiss();
    draw();
    return;
  }

  // --- 随身物品与弹药 ---
  if (key === 'quickMaxAmmo') {
    let cnt = 0;
    for (const it of db.inventory) {
      if (it.category === '弹药补给') {
        const ikey = 'item:' + it.containerIndex + ':' + it.rowIndex;
        const cap = it.maxCap || 100;
        if (G(ikey, it.qty) < cap) {
          stage(ikey, it.qty, cap, it.ownerName + ' · ' + it.name, '数量 ' + it.qty + ' → ' + num(cap) + ' (原生上限)', true);
          cnt++;
        }
      }
    }
    sync();
    draw();
    toast(cnt ? '已按官方携带上限补满双主角 ' + cnt + ' 类枪械弹药' : '双主角全部弹药均已处于携带上限');
    return;
  }
  if (key === 'fillItemCap') {
    const cidx = Number(arg1);
    const ridx = Number(arg2);
    const it = db.inventory.find((x) => x.containerIndex === cidx && x.rowIndex === ridx);
    const cap = it.maxCap || 10;
    stage('item:' + cidx + ':' + ridx, it.qty, cap, it.ownerName + ' · ' + it.name, '数量 ' + it.qty + ' → ' + num(cap) + ' (携带上限)');
    draw();
    return;
  }
  if (key === 'fillFilteredToRealCap') {
    const rows = getFilteredInventory();
    if (!rows.length) throw new Error('当前筛选下没有可补满的物品。');
    let cnt = 0;
    for (const it of rows) {
      const cap = it.maxCap || 10;
      const ikey = 'item:' + it.containerIndex + ':' + it.rowIndex;
      if (G(ikey, it.qty) < cap) {
        stage(ikey, it.qty, cap, it.ownerName + ' · ' + it.name, '数量 ' + it.qty + ' → ' + num(cap) + ' (携带上限)', true);
        cnt++;
      }
    }
    sync();
    draw();
    toast(cnt ? '已将 ' + cnt + ' 项筛选物品补满至游戏携带上限' : '当前筛选物品均已达到携带上限');
    return;
  }
  if (key === 'openBulkInventory') {
    const rows = getFilteredInventory();
    if (!rows.length) throw new Error('当前筛选下没有可修改的物品。');
    draft = { rows };
    const defVal = catFilter === '弹药补给' ? 999 : 20;
    modal(
      '自定义批量补齐数量',
      '<p>将对当前筛选条件下的 <b>' + rows.length + '</b> 项物品批量补齐（高于目标值的条目保持不变）：</p>' +
        '<label>目标数量 (1 ~ 999,999)</label>' +
        input('modalBulkQty', 'number', defVal, 'min="1" max="999999"') +
        '<div class="summaryBox">包含示例：' + rows.slice(0, 5).map((x) => esc(x.ownerName + '·' + x.name)).join('、') + '</div>',
      modalButtons('applyBulkInventory', '批量补齐')
    );
    $('#modalBulkQty')?.select();
    return;
  }
  if (key === 'applyBulkInventory') {
    const goal = Math.floor(Number($('#modalBulkQty').value));
    if (!Number.isInteger(goal) || goal < 1 || goal > 999999) throw new Error('请输入 1 至 999,999 之间的整数。');
    let cnt = 0;
    for (const it of draft.rows) {
      const ikey = 'item:' + it.containerIndex + ':' + it.rowIndex;
      if (G(ikey, it.qty) < goal) {
        stage(ikey, it.qty, goal, it.ownerName + ' · ' + it.name, '数量 ' + it.qty + ' → ' + num(goal), true);
        cnt++;
      }
    }
    dismiss();
    sync();
    draw();
    toast(cnt ? '已批量补齐 ' + cnt + ' 项物品' : '筛选物品均已达到目标数量');
    return;
  }

  // --- 衣柜单品替换 ---
  if (key === 'editWardrobeModal') {
    const cidx = Number(arg1);
    const ridx = Number(arg2);
    const w = db.wardrobe.find((x) => x.containerIndex === cidx && x.rowIndex === ridx);
    const wkey = 'wardrobe:' + cidx + ':' + ridx;
    const patch = G(wkey, {});
    const curHash = patch.hash ?? w.hash;
    const curEq = patch.equipped ?? w.equipped;
    const genderNeed = w.owner === 'lucia' ? 'F' : 'M';
    const candidates = dict.wardrobe
      .filter((x) => (x.slot === w.slot || w.slot === 'other') && (x.gender === genderNeed || x.gender === 'U'))
      .slice(0, 450);
    draft = { w, wkey, genderNeed };
    modal(
      '更换衣柜单品 · ' + w.ownerName,
      '<p>当前部位：<b>' + esc(w.slotZh) + '</b>。可在 10,264 件官方服饰库中检索同角色适配款式替换：</p>' +
        '<label>关键词检索官方服饰库</label>' +
        input('wardCatalogSearch', 'search', '', 'placeholder="输入款式关键词 (如 Jacket, Bikini, Dress, Shades, Hat)…"') +
        '<label>替换款式</label>' +
        '<select id="modalWardHash">' +
        opt(w.hash, '原款式：' + w.name, curHash) +
        candidates.map((c) => opt(c.hash, '[' + c.slot_zh + '] ' + c.name, curHash)).join('') +
        '</select>' +
        '<label>穿戴状态</label>' +
        '<select id="modalWardEq">' +
        opt('false', '收纳于衣柜中', String(curEq)) +
        opt('true', '标记为当前穿戴', String(curEq)) +
        '</select>',
      modalButtons('saveWardrobeModal')
    );
    return;
  }
  if (key === 'saveWardrobeModal') {
    const { w, wkey } = draft;
    const nh = Number($('#modalWardHash').value);
    const neq = $('#modalWardEq').value === 'true';
    const patch = {};
    const descs = [];
    if (nh !== w.hash) {
      patch.hash = nh;
      const wm = dict.wardrobe.find((x) => x.hash === nh);
      descs.push(w.name + ' → ' + (wm ? wm.name : nh));
    }
    if (neq !== w.equipped) {
      patch.equipped = neq;
      descs.push(neq ? '设为当前穿戴' : '收纳回衣柜');
    }
    if (!Object.keys(patch).length) pending.delete(wkey);
    else stage(wkey, null, patch, w.ownerName + ' · 衣柜单品', descs.join('，'));
    dismiss();
    draw();
    return;
  }

  // --- 世界时钟、四季、天气与传送 ---
  if (key === 'timePreset') {
    const h = Number(arg1);
    const m = Number(arg2);
    stage('clock:hour', db.clock.hour, h, '游戏时间 (小时)', db.clock.hour + '时 → ' + h + '时', true);
    stage('clock:minute', db.clock.minute, m, '游戏时间 (分钟)', db.clock.minute + '分 → ' + m + '分');
    draw();
    return;
  }
  if (key === 'toggleClockPause') {
    const cur = Boolean(G('clock:paused', db.clock.paused));
    stage('clock:paused', db.clock.paused, !cur, '冻结世界时间流逝', (!cur ? '开启时间冻结' : '恢复正常时间流逝'));
    draw();
    return;
  }
  if (key === 'setSeason') {
    const sh = Number(arg1);
    const sm = dict.seasons?.find((s) => s.hash === sh);
    stage('clock:seasonHash', db.clock.seasonHash, sh, '雷奥奈达季节周期', '切换至 → ' + (sm ? sm.name : sh));
    draw();
    return;
  }
  if (key === 'toggleBringVeh') {
    bringVehOnTeleport = !bringVehOnTeleport;
    if (pending.has('player:coords')) {
      pending.get('player:coords').value = { ...pending.get('player:coords').value, bringVehicle: bringVehOnTeleport };
    }
    draw();
    return;
  }
  if (key === 'applyCustomCoords') {
    const tx = Number($('#coordX').value);
    const ty = Number($('#coordY').value);
    const tz = Number($('#coordZ').value);
    if ([tx, ty, tz].some((v) => !Number.isFinite(v))) throw new Error('请输入有效的三维坐标数值。');
    stage(
      'player:coords',
      { x: db.player.x, y: db.player.y, z: db.player.z },
      { x: tx, y: ty, z: tz, bringVehicle: bringVehOnTeleport },
      '自定义坐标传送',
      '(' + tx + ', ' + ty + ', ' + tz + ')' + (bringVehOnTeleport ? ' · 携带主车' : '')
    );
    draw();
    toast('已暂存自定义出生坐标');
    return;
  }
  if (key === 'teleportLoc') {
    const loc = dict.locations.find((l) => l.id === Number(arg1));
    if (!loc) return;
    stage(
      'player:coords',
      { x: db.player.x, y: db.player.y, z: db.player.z },
      { x: loc.x, y: loc.y, z: loc.z, bringVehicle: bringVehOnTeleport },
      '瞬移至 · ' + loc.name,
      loc.category + ' (' + loc.x + ', ' + loc.y + ', ' + loc.z + ')' + (bringVehOnTeleport ? ' · 携带主车' : '')
    );
    draw();
    toast('已设置传送点：' + loc.name);
    return;
  }

  // --- 统计布尔开关 ---
  if (key === 'toggleStatBool') {
    const sid = parts.slice(1).join(':');
    const s = db.stats.find((x) => x.id === sid);
    const skey = 'stat:' + sid;
    const next = !G(skey, s.value);
    stage(skey, s.value, next, '生涯统计 · ' + s.name, (s.value ? '开启' : '关闭') + ' → ' + (next ? '开启' : '关闭'));
    draw();
    return;
  }

  // --- 底层 JSAV 82 块 JSON 编辑与导入导出 ---
  if (key === 'openRawBlock') {
    const gidx = Number(arg1);
    const bmeta = db.rawBlocks[gidx];
    const rkey = 'raw_block:' + gidx;
    let jsonText;
    if (pending.has(rkey)) {
      jsonText = JSON.stringify(JSON.parse(pending.get(rkey).value), null, 2);
    } else {
      const res = await request('rawBlock', gidx, '正在读取 ' + bmeta.kind + '[' + pad(bmeta.index) + '] JSON…');
      jsonText = res.prettyJson;
    }
    draft = { gidx, bmeta };
    modal(
      bmeta.kind + '[' + pad(bmeta.index) + '] · ' + bmeta.desc,
      '<p style="margin-bottom:8px">直接编辑此数据块的 parGen JSON 结构。保存时将校验语法并严格按引擎浮点规范无损重序列化：</p>' +
        '<textarea id="rawBlockEditor" class="codeArea" spellcheck="false">' + esc(jsonText) + '</textarea>',
      modalButtons('saveRawBlockModal', '校验 JSON 并加入更改'),
      true
    );
    return;
  }
  if (key === 'saveRawBlockModal') {
    const txt = $('#rawBlockEditor').value;
    let parsed;
    try {
      parsed = JSON.parse(txt);
    } catch (e) {
      throw new Error('JSON 语法有误：' + e.message);
    }
    const { gidx, bmeta } = draft;
    stage(
      'raw_block:' + gidx,
      null,
      JSON.stringify(parsed),
      '底层数据块 ' + bmeta.kind + '[' + pad(bmeta.index) + ']',
      bmeta.desc + ' 自定义 JSON 编辑'
    );
    dismiss();
    draw();
    toast(bmeta.kind + '[' + pad(bmeta.index) + '] JSON 校验通过');
    return;
  }
  if (key === 'exportJsav') {
    const res = await request('exportJsav', null, '正在导出明文 JSAV…');
    if (res) toast('已导出明文 JSAV (' + num(res.size) + ' B) 至 ' + res.path);
    return;
  }
  if (key === 'importJsav') {
    const res = await request('importJsav', null, '正在导入外部明文 JSAV、自动备份并重签名…');
    if (res) {
      db = res;
      pending.clear();
      sync();
      draw();
      toast('外部明文 JSAV 已重签名写回并校验通过！');
    }
    return;
  }
}

// ===========================================================================
// 全局事件绑定
// ===========================================================================
document.addEventListener('click', (ev) => {
  const b = ev.target.closest('button[data-a]');
  if (!b || b.disabled) return;
  if (busy && b.dataset.a !== 'updateCancel') return;
  route(b.dataset.a).catch((e) => toast(e.message));
});

document.addEventListener('input', (ev) => {
  const el = ev.target;
  if (el.id === 'saveQuery') {
    saveQuery = el.value;
    draw();
    $('#saveQuery')?.focus();
    $('#saveQuery')?.setSelectionRange(saveQuery.length, saveQuery.length);
    return;
  }
  if (el.id === 'query') {
    query = el.value;
    page = 0;
    draw();
    $('#query')?.focus();
    $('#query')?.setSelectionRange(query.length, query.length);
    return;
  }
  if (el.id === 'vehCatalogFilter') {
    const q = el.value.trim().toLowerCase();
    const sel = $('#modalPvVehId');
    const cur = sel.value;
    sel.innerHTML = dict.vehicles
      .filter((x) => x.label && (!q || x.name.toLowerCase().includes(q) || x.id.toLowerCase().includes(q)))
      .map((x) => opt(x.id, x.name + ' (' + x.id + ')', cur))
      .join('');
    return;
  }
  if (el.id === 'weapCatalogFilter') {
    const q = el.value.trim().toLowerCase();
    const sel = $('#modalWeapHash');
    const cur = sel.value;
    sel.innerHTML = dict.weapons
      .filter(
        (x) =>
          x.playable !== false &&
          (!q || [x.name, x.en, x.category, x.maker].some((s) => String(s || '').toLowerCase().includes(q)))
      )
      .map((x) =>
        opt(
          x.hash,
          '[' + x.category + '] ' + x.name + (x.maker ? ' · ' + x.maker : '') + (x.hasAttachmentTree ? ' (含原厂配件树)' : ''),
          cur
        )
      )
      .join('');
    return;
  }
  if (el.id === 'wardCatalogSearch' && draft?.w) {
    const q = el.value.trim().toLowerCase();
    const sel = $('#modalWardHash');
    const cur = sel.value;
    const matches = dict.wardrobe
      .filter(
        (x) =>
          (x.gender === draft.genderNeed || x.gender === 'U') &&
          (!q ? x.slot === draft.w.slot : [x.name, x.en, x.slot_zh, x.slot].some((s) => String(s || '').toLowerCase().includes(q)))
      )
      .slice(0, 450);
    sel.innerHTML =
      opt(draft.w.hash, '原款式：' + draft.w.name, cur) +
      matches.map((c) => opt(c.hash, '[' + c.slot_zh + '] ' + c.name, cur)).join('');
  }
});

document.addEventListener('change', (ev) => {
  const el = ev.target;
  if (!db) return;
  try {
    if (el.id === 'vitalHpInput' || el.id === 'vitalHpRange') {
      const v = Math.max(100, Math.min(250, Math.round(Number(el.value) || 200)));
      stage('player:health', db.player.health, v, '当前角色生命值', Math.round(db.player.health) + ' → ' + v);
      draw();
      return;
    }
    if (el.id === 'vitalApInput' || el.id === 'vitalApRange') {
      const v = Math.max(0, Math.min(150, Math.round(Number(el.value) || 0)));
      stage('player:armor', db.player.armor, v, '当前角色防弹护甲', Math.round(db.player.armor) + ' → ' + v);
      draw();
      return;
    }
    if (el.id === 'weatherOverrideSelect') {
      const v = Number(el.value);
      const wm = dict.weathers?.find((w) => w.hash === v);
      stage('clock:weatherOverride', db.clock.weatherOverride, v, '官方天气覆写', '切换至 → ' + (wm ? wm.name : v));
      draw();
      return;
    }
    if (el.id === 'weatherIntensityRange') {
      const v = Math.max(0, Math.min(1, Number(Number(el.value).toFixed(2))));
      stage('clock:weatherIntensity', db.clock.weatherIntensity, v, '风浪与降水强度', Math.round(db.clock.weatherIntensity * 100) + '% → ' + Math.round(v * 100) + '%');
      draw();
      return;
    }
    if (el.dataset.acct) {
      const [who, acctKey] = el.dataset.acct.split(':');
      const whoZh = who === 'lucia' ? '露西亚' : '杰森';
      const fin = getEffectiveFinance(who);
      const ac = fin.accounts.find((x) => x.key === acctKey);
      if (!ac || !ac.effInit) return;
      const rawInput = Math.max(0, Math.floor(Number(el.value) || 0));
      const v = Math.min(ac.maxInputAllowed, rawInput);
      const wasClamped = rawInput > ac.maxInputAllowed;
      if (v === ac.amount && !fin.unlockTiersStaged) pending.delete(ac.akey);
      else {
        stage(
          ac.akey,
          null,
          { amount: v, allowRuntimeCap: allowRuntimeCashCap },
          whoZh + ' · ' + ac.name,
          '$' + num(ac.amount) + ' → $' + num(v) + (v > ac.effVanillaCap ? ' (运行时扩展额度)' : ''),
          true
        );
      }
      sync();
      draw();
      if (wasClamped) {
        toast(
          !allowRuntimeCashCap && (acctKey === 'savings' || acctKey === 'checking') && !fin.allBankTiersUnlocked
            ? '已自动限制至第 ' + ac.effUnlockedTiers + ' 阶上限 $' + num(ac.maxInputAllowed) + '；点击右上角「解锁全 5 阶上限」即可扩容至 $200 万'
            : '已自动限制至安全上限 $' + num(ac.maxInputAllowed)
        );
      }
      return;
    }
    if (el.dataset.metab) {
      const [ciStr, fld] = el.dataset.metab.split(':');
      const ci = Number(ciStr);
      const who = db.appearance.lucia?.c37Index === ci ? 'lucia' : 'jason';
      const whoZh = who === 'lucia' ? '露西亚' : '杰森';
      const raw = db.appearance[who][fld];
      const v = Number(Number(el.value).toFixed(4));
      stage('metab:' + ci + ':' + fld, raw, v, whoZh + ' · 体型代谢 (' + fld + ')', raw + ' → ' + v);
      draw();
      return;
    }
    if (el.dataset.weightoff !== undefined) {
      const ci = Number(el.dataset.weightoff);
      const who = db.rpg.lucia.c30Index === ci ? 'lucia' : 'jason';
      const raw = db.rpg[who].weightOffset;
      const v = Number(Number(el.value).toFixed(3));
      stage('rpg:' + ci + ':weightOffset', raw, v, (who === 'lucia' ? '露西亚' : '杰森') + ' · 体重偏移', raw + ' → ' + v);
      draw();
      return;
    }
    if (el.dataset.rpg) {
      const [ci, idx, mx] = el.dataset.rpg.split(':').map(Number);
      const who = db.rpg.lucia.c30Index === ci ? 'lucia' : 'jason';
      const raw = db.rpg[who].attrs[idx];
      const meta = dict.rpg_attributes.find((m) => m.idx === idx);
      const v = Math.max(0, Math.min(mx, Math.floor(Number(el.value) || 0)));
      stage('rpg:' + ci + ':' + idx, raw, v, (who === 'lucia' ? '露西亚' : '杰森') + ' · ' + (meta?.name || '属性 #' + idx), raw + ' → ' + v);
      draw();
      return;
    }
    if (el.dataset.itemqty) {
      const [cidx, ridx] = el.dataset.itemqty.split(':').map(Number);
      const it = db.inventory.find((x) => x.containerIndex === cidx && x.rowIndex === ridx);
      const v = Math.max(1, Math.min(999999, Math.floor(Number(el.value) || 1)));
      stage('item:' + cidx + ':' + ridx, it.qty, v, it.ownerName + ' · ' + it.name, '数量 ' + it.qty + ' → ' + num(v));
      draw();
      return;
    }
    if (el.dataset.clock) {
      const fld = el.dataset.clock;
      const raw = db.clock[fld];
      const v = Math.floor(Number(el.value) || 0);
      stage('clock:' + fld, raw, v, '世界时钟 · ' + fld, raw + ' → ' + v);
      draw();
      return;
    }
    if (el.dataset.statid) {
      const sid = el.dataset.statid;
      const s = db.stats.find((x) => x.id === sid);
      const v = s.dtype === 'float' ? Number(el.value) : Math.floor(Number(el.value) || 0);
      stage('stat:' + sid, s.value, v, '生涯统计 · ' + s.name, s.value + ' → ' + v);
      draw();
    }
  } catch (e) {
    toast(e.message);
  }
});

window.addEventListener('keydown', (ev) => {
  if (busy || ev.isComposing) return;
  if (ev.key === 'Escape' && $('.sheet')) {
    dismiss();
    return;
  }
  if (ev.key === 'Enter' && $('.sheet') && ev.target.tagName === 'INPUT' && ev.target.type !== 'search') {
    $('.sheet footer .blue')?.click();
    return;
  }
  if ($('.sheet')) return;
  if (ev.ctrlKey && ev.key.toLowerCase() === 's') {
    ev.preventDefault();
    if (document.activeElement && document.activeElement.tagName === 'INPUT') document.activeElement.blur();
    if (pending.size) openReviewModal();
    return;
  }
  if (ev.ctrlKey && ev.key.toLowerCase() === 'f') {
    ev.preventDefault();
    ($('#saveQuery') || $('#query'))?.focus();
  }
});

api.closing(() => {
  if (!busy) {
    modal(
      '尚有未保存的更改',
      '<p>直接关闭将放弃当前暂存的 <b>' + pending.size + '</b> 项修改，磁盘上的原存档保持不变。</p>',
      btn('dismiss', '继续编辑', '', 'btn') + btn('quit', '放弃并退出', '', 'red') + btn('review', '查看并保存', 'Save', 'blue')
    );
  }
});

document.documentElement.classList.toggle('night', localStorage.getItem('vice_theme') === 'dark');

window.addEventListener('focus', async () => {
  if (!busy) {
    try {
      const st = await request('status');
      if (st) {
        scanData.game = st;
        if (db) db.game = st;
        shell();
      }
    } catch {}
  }
});

api.progress?.(receiveUpdateProgress);

async function startup() {
  shell();
  try {
    const uinfo = await api.call('updateInfo');
    if (uinfo?.value) {
      versionInfo = uinfo.value;
      appVer = versionInfo.current || appVer;
    }
    const res = await request('init', null, '正在映射 GTA 6 密码学表并扫描本机存档…');
    if (!res) return;
    appVer = res.version || appVer;
    backupRootPath = res.backupRoot || backupRootPath;
    dict = res.dict;
    scanData = res.scan;
    if (!res.ping?.ready) {
      toast('密码学引擎提示：' + (res.ping?.initError || '请检查 GTA 6 主程序路径'));
    }
    const storySlots = scanData.groups.flatMap((g) => g.slots.filter((s) => s.isStory));
    if (storySlots.length === 1) {
      db = await request('openSave', storySlots[0].verDir, '正在解密存档…');
      view = 'home';
    } else {
      view = 'saves';
    }
    draw();
    api.window('updatedReady');
  } catch (e) {
    draw();
    toast(e.message);
  }
}

startup();
