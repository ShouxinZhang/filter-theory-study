/**
 * @module @viz3d/kit-input-map
 * Unified keymap standard across 4 actor roles (`biped`, `ground`, `air`, `soul`) + `host`.
 * Zero external dependencies. Explicitly reserves `KeyC` (`C`) untouched for user extensions.
 */

export const RESERVED_KEYS = Object.freeze(['KeyC']);

const bind = (keys, code, action) => Object.freeze({ keys, code, action });
const group = (id, label, summary, rows) => Object.freeze({
  id, label, summary, bindings: Object.freeze(rows.map(([k, c, a]) => bind(k, c, a))),
});

export const UNIFIED_KEYMAP = Object.freeze({
  host: group('host', '全局宿主系统', '任意大世界与任意角色通用', [
    ['G', 'KeyG', '灵魂探索出窍 / 回归肉身'],
    ['F', 'KeyF', '灵魂召回肉身吸地 / 场景互动'],
    ['T', 'KeyT', '天气 · 时光 · 画质悬浮面板'],
    ['V', 'KeyV', '切换视角（追尾 / 1P 光学 / 特写）'],
    ['M', 'KeyM', '切换鼠标指针锁定自由环视'],
    ['P', 'KeyP', '暂停 / 恢复仿真'],
    ['H', 'KeyH', '打开 / 关闭统一键位速查表'],
    ['`', 'Backquote', '展开 / 收起详细性能监测'],
    ['全屏按钮', 'Fullscreen', '全屏沉浸锁键（长按 Esc 退出）'],
  ]),
  biped: group('biped', '双足角色 / 机器人', '地面机动、跑酷与战术动作', [
    ['W A S D', 'KeyW/KeyA/KeyS/KeyD', '四向移动'],
    ['Shift', 'ShiftLeft', '加速冲刺'],
    ['Space', 'Space', '跳跃 / 攀爬'],
    ['Ctrl', 'ControlLeft', '蹲伏 / 缓步（全屏锁键下无冲突）'],
    ['Q / E', 'KeyQ/KeyE', '翻滚闪避 / 侧移'],
    ['鼠标左键', 'Mouse0', '主攻 / 射击'],
    ['鼠标右键', 'Mouse2', '瞄准 / 格挡'],
    ['1 - 4', 'Digit1-Digit4', '武器 / 动作姿态切换'],
    ['R', 'KeyR', '装填弹药 / 重置靶标'],
  ]),
  ground: group('ground', '地面载具 / 坦克', '履带与轮式驾驶及炮塔火控', [
    ['W A S D', 'KeyW/KeyA/KeyS/KeyD', '驾驶与转向'],
    ['Shift', 'ShiftLeft', '加速推进'],
    ['Space', 'Space', '手刹制动'],
    ['X', 'KeyX', '炮塔快速归中'],
    ['Q / E', 'KeyQ/KeyE', '炮塔水平微调'],
    ['鼠标左键', 'Mouse0', '主炮击发'],
    ['鼠标右键', 'Mouse2', '副武器 / 瞄准'],
    ['1 - 4', 'Digit1-Digit4', '弹种 / 上装切换'],
    ['R', 'KeyR', '装填 / 重置靶标'],
  ]),
  air: group('air', '空中载具 / 直升机', '六自由度悬停与空中火力', [
    ['W A S D', 'KeyW/KeyA/KeyS/KeyD', '水平平飞与横移'],
    ['Space', 'Space', '垂直爬升'],
    ['Ctrl', 'ControlLeft', '垂直下降'],
    ['Q / E', 'KeyQ/KeyE', '航向偏航'],
    ['Shift', 'ShiftLeft', '巡航加速'],
    ['X', 'KeyX', '悬停归平'],
    ['鼠标左键', 'Mouse0', '机炮射击'],
    ['鼠标右键', 'Mouse2', '导弹 / 瞄准'],
    ['1 - 4', 'Digit1-Digit4', '切换武器挂载'],
  ]),
  soul: group('soul', '灵魂探索模式', '无碰撞自由穿墙飞游看全景', [
    ['W A S D', 'KeyW/KeyA/KeyS/KeyD', '沿视角方向自由平飞'],
    ['Space', 'Space', '垂直上升'],
    ['Ctrl', 'ControlLeft', '垂直下降'],
    ['Shift', 'ShiftLeft', '3.5x 极速冲刺'],
    ['滚轮', 'Wheel', '无级调速 5 - 240 m/s'],
    ['G', 'KeyG', '回归肉身'],
    ['F', 'KeyF', '召回肉身吸地至此并回归'],
  ]),
});

const ROLE_ALIASES = Object.freeze({
  host: 'host', soul: 'soul',
  biped: 'biped', robot: 'biped', robots: 'biped', humanoid: 'biped', character: 'biped', combat: 'biped', creatures: 'biped',
  ground: 'ground', tank: 'ground', vehicle: 'ground', vehicles: 'ground', track: 'ground', wheel: 'ground',
  air: 'air', uav: 'air', heli: 'air', helicopter: 'air', flight: 'air', aircraft: 'air',
});
const ORDERED_ROLES = Object.freeze(['host', 'biped', 'ground', 'air', 'soul']);

export function normalizeInputRole(role) {
  if (typeof role !== 'string') return 'biped';
  return ROLE_ALIASES[role.trim().toLowerCase()] || 'biped';
}

export function getKeymapForRole(role = 'biped') {
  const normalized = normalizeInputRole(role);
  const activeGroup = UNIFIED_KEYMAP[normalized] || UNIFIED_KEYMAP.biped;
  const bindings = normalized === 'host'
    ? activeGroup.bindings
    : Object.freeze([...activeGroup.bindings, ...UNIFIED_KEYMAP.host.bindings]);
  return { role: normalized, group: activeGroup, host: UNIFIED_KEYMAP.host, reserved: RESERVED_KEYS, bindings };
}

function el(tag, className, text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text != null) node.textContent = text;
  return node;
}

export function createKeybindHelpModal({ getActiveRole, onToggle } = {}) {
  let dialog = null;
  let cards = new Map();
  let currentRole = 'biped';
  let openState = false;

  function setActiveRole(role) {
    currentRole = normalizeInputRole(role);
    for (const [id, node] of cards.entries()) node.classList.toggle('is-active', id === currentRole);
  }

  function ensureDialog() {
    if (dialog || typeof document === 'undefined') return dialog;
    dialog = el('dialog', 'pt-kbd-dialog');
    dialog.id = 'pt-keybind-dialog';
    dialog.setAttribute('aria-label', '统一键位速查表');

    const shell = el('div', 'pt-kbd-shell');
    const head = el('div', 'pt-kbd-head');
    const titleRow = el('div', 'pt-kbd-title-row');
    const infoIcon = document.createElement('fs-icon');
    infoIcon.setAttribute('name', 'info');
    infoIcon.setAttribute('size', '16');
    titleRow.append(infoIcon, el('h2', 'pt-kbd-title', '统一键位速查表 (H)'));

    const closeBtn = el('button', 'fs-icon-btn fs-icon-btn--round');
    closeBtn.type = 'button';
    closeBtn.setAttribute('aria-label', '关闭键位速查表');
    const closeIcon = document.createElement('fs-icon');
    closeIcon.setAttribute('name', 'close');
    closeIcon.setAttribute('size', '15');
    closeBtn.appendChild(closeIcon);
    closeBtn.addEventListener('click', () => close());
    head.append(titleRow, closeBtn);

    const note = el('div', 'pt-kbd-note', '全屏沉浸自动锁定 Chrome 热键 · 字母键 C 已保留供后续自定义扩展，未被占用');
    const grid = el('div', 'pt-kbd-grid');
    cards = new Map();

    for (const roleId of ORDERED_ROLES) {
      const grp = UNIFIED_KEYMAP[roleId];
      const card = el('section', 'pt-kbd-card');
      card.dataset.role = roleId;
      const cHead = el('div', 'pt-kbd-card-head');
      cHead.append(el('span', 'pt-kbd-card-title', grp.label), el('span', 'pt-kbd-card-sub', grp.summary));
      const list = el('ul', 'pt-kbd-list');
      for (const item of grp.bindings) {
        const li = el('li', 'pt-kbd-item');
        li.append(el('kbd', 'pt-kbd', item.keys), el('span', 'pt-kbd-action', item.action));
        list.appendChild(li);
      }
      card.append(cHead, list);
      grid.appendChild(card);
      cards.set(roleId, card);
    }

    shell.append(head, note, grid);
    dialog.appendChild(shell);
    dialog.addEventListener('click', (e) => { if (e.target === dialog) close(); });
    dialog.addEventListener('close', () => { openState = false; onToggle?.(false); });
    document.body.appendChild(dialog);
    return dialog;
  }

  function open(role) {
    const dlg = ensureDialog();
    setActiveRole(role || getActiveRole?.() || currentRole);
    if (dlg && !dlg.open) {
      if (typeof dlg.showModal === 'function') dlg.showModal();
      else dlg.setAttribute('open', '');
    }
    openState = true;
    onToggle?.(true);
  }

  function close() {
    if (dialog?.open) {
      if (typeof dialog.close === 'function') dialog.close();
      else dialog.removeAttribute('open');
    }
    openState = false;
    onToggle?.(false);
  }

  function toggle(role) {
    if (openState || dialog?.open) close();
    else open(role);
  }

  function dispose() {
    close();
    dialog?.remove();
    dialog = null;
    cards.clear();
  }

  return { open, close, toggle, isOpen: () => Boolean(openState || dialog?.open), setActiveRole, dispose };
}
