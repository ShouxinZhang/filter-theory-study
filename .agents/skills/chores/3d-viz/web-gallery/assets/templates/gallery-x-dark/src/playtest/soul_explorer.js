/**
 * @module playtest/soul_explorer
 * Free-fly no-clip Soul Explorer Mode (`G` out-of-body / `G` return / `F` summon actor).
 * Zero per-frame GC, 1-draw-call body anchor ring, never binds `KeyC`.
 */
import * as THREE from 'three';

const MIN_SPEED = 5;
const MAX_SPEED = 240;
const SPRINT_MULT = 3.5;
const MOUSE_SENS = 0.0024;
const PITCH_LIMIT = 1.48;
const KEY_MAP = Object.freeze({
  KeyW: 'forward', KeyS: 'backward', KeyA: 'left', KeyD: 'right',
  Space: 'up', ControlLeft: 'down', ControlRight: 'down',
  ShiftLeft: 'sprint', ShiftRight: 'sprint',
});

export function createSoulExplorer({
  scene, camera, domElement, getActorRoot, getWorldBridge, onToast, onModeChange, onSummon, hudEl,
} = {}) {
  let active = false;
  let yaw = 0;
  let pitch = 0;
  let baseSpeed = 32;
  let dragging = false;
  let lastX = 0;
  let lastY = 0;
  let hudAccum = 0;
  let anchorRing = null;
  let anchorMat = null;
  let disposed = false;

  const keys = { forward: false, backward: false, left: false, right: false, up: false, down: false, sprint: false };
  const _euler = new THREE.Euler(0, 0, 0, 'YXZ');
  const _forward = new THREE.Vector3();
  const _right = new THREE.Vector3();
  const _move = new THREE.Vector3();

  function clearKeys() {
    keys.forward = keys.backward = keys.left = keys.right = keys.up = keys.down = keys.sprint = false;
    dragging = false;
  }

  function ensureAnchorRing() {
    if (anchorRing || !scene) return anchorRing;
    const geo = new THREE.RingGeometry(0.65, 0.94, 36);
    geo.rotateX(-Math.PI / 2);
    anchorMat = new THREE.MeshBasicMaterial({
      color: 0x38bdf8, transparent: true, opacity: 0.78, side: THREE.DoubleSide, depthWrite: false,
    });
    anchorRing = new THREE.Mesh(geo, anchorMat);
    anchorRing.name = '__Viz3D_SoulBodyAnchor';
    anchorRing.castShadow = anchorRing.receiveShadow = anchorRing.visible = false;
    scene.add(anchorRing);
    return anchorRing;
  }

  function syncHud() {
    const el = hudEl || (typeof document !== 'undefined' ? document.getElementById('pt-soul-hud') : null);
    if (!el) return;
    el.classList.toggle('pt-hidden', !active);
    if (!active || !camera) return;
    const spd = Math.round(keys.sprint ? baseSpeed * SPRINT_MULT : baseSpeed);
    const p = camera.position;
    el.textContent = `灵魂探索 · ${spd} m/s · (${p.x.toFixed(0)}, ${p.y.toFixed(0)}, ${p.z.toFixed(0)}) · [G]回身 [F]召回肉身`;
  }

  function syncCameraRotation() {
    if (!camera) return;
    _euler.set(pitch, yaw, 0, 'YXZ');
    camera.quaternion.setFromEuler(_euler);
  }

  function enter() {
    if (disposed || active || !camera) return false;
    _euler.setFromQuaternion(camera.quaternion, 'YXZ');
    yaw = _euler.y;
    pitch = THREE.MathUtils.clamp(_euler.x, -PITCH_LIMIT, PITCH_LIMIT);
    clearKeys();
    active = true;
    const actorRoot = getActorRoot?.();
    const ring = ensureAnchorRing();
    if (ring && actorRoot?.position) {
      ring.position.set(actorRoot.position.x, actorRoot.position.y + 0.08, actorRoot.position.z);
      ring.visible = true;
    }
    hudAccum = 0;
    syncHud();
    onModeChange?.(true);
    onToast?.('灵魂出窍 · WASD 穿墙飞游 · Space 上升 · Ctrl 下降 · 滚轮调速 · G 回身 · F 召回');
    return true;
  }

  function exit({ silent = false } = {}) {
    if (!active) return false;
    active = false;
    clearKeys();
    if (anchorRing) anchorRing.visible = false;
    syncHud();
    onModeChange?.(false);
    if (!silent) onToast?.('已回归肉身');
    return true;
  }

  function summonActorHere() {
    if (!active || !camera) return false;
    const actorRoot = getActorRoot?.();
    if (!actorRoot?.position) return false;
    const { x: cx, y: cy, z: cz } = camera.position;
    const groundY = getWorldBridge?.()?.queryGround?.(cx, cz, cy);
    const targetY = Number.isFinite(groundY) ? groundY + 0.05 : cy;
    actorRoot.position.set(cx, targetY, cz);
    onSummon?.({ x: cx, y: targetY, z: cz, yaw });
    exit({ silent: true });
    onToast?.('已将肉身召回至当前位置');
    return true;
  }

  function setSpeed(next) {
    if (Number.isFinite(next)) baseSpeed = THREE.MathUtils.clamp(next, MIN_SPEED, MAX_SPEED);
    syncHud();
    return baseSpeed;
  }

  function handleWheel(deltaY) {
    if (!active) return false;
    setSpeed(baseSpeed * (deltaY < 0 ? 1.18 : 1 / 1.18));
    return true;
  }

  function handleKeyDown(code, evt) {
    const flag = active ? KEY_MAP[code] : null;
    if (!flag) return false;
    if (flag === 'up' || flag === 'down') evt?.preventDefault?.();
    keys[flag] = true;
    if (flag === 'sprint') syncHud();
    return true;
  }

  function handleKeyUp(code) {
    const flag = KEY_MAP[code];
    if (!flag) return;
    keys[flag] = false;
    if (flag === 'sprint' && active) syncHud();
  }

  const onPointerDown = (e) => {
    if (!active || e.button !== 0) return;
    dragging = true;
    lastX = e.clientX;
    lastY = e.clientY;
  };
  const onPointerUp = () => { dragging = false; };
  const onPointerMove = (e) => {
    if (!active) return;
    const locked = typeof document !== 'undefined' && document.pointerLockElement === domElement;
    const dx = locked ? (e.movementX || 0) : (dragging ? e.clientX - lastX : 0);
    const dy = locked ? (e.movementY || 0) : (dragging ? e.clientY - lastY : 0);
    if (!locked && !dragging) return;
    if (!locked) { lastX = e.clientX; lastY = e.clientY; }
    yaw -= dx * MOUSE_SENS;
    pitch = THREE.MathUtils.clamp(pitch - dy * MOUSE_SENS, -PITCH_LIMIT, PITCH_LIMIT);
    syncCameraRotation();
  };
  const onWheelEvent = (e) => {
    if (!active) return;
    e.preventDefault();
    e.stopImmediatePropagation?.();
    handleWheel(e.deltaY);
  };

  domElement?.addEventListener('pointerdown', onPointerDown);
  domElement?.addEventListener('wheel', onWheelEvent, { passive: false, capture: true });
  if (typeof window !== 'undefined') {
    window.addEventListener('pointermove', onPointerMove);
    window.addEventListener('pointerup', onPointerUp);
  }

  function update(dt, elapsed = 0) {
    if (!active || disposed || !camera) return;
    const step = Number.isFinite(dt) && dt > 0 ? Math.min(dt, 0.1) : 0;
    syncCameraRotation();
    const speed = baseSpeed * (keys.sprint ? SPRINT_MULT : 1);
    _forward.set(0, 0, -1).applyQuaternion(camera.quaternion);
    _right.set(1, 0, 0).applyQuaternion(camera.quaternion);
    _move.set(0, 0, 0);
    if (keys.forward) _move.add(_forward);
    if (keys.backward) _move.sub(_forward);
    if (keys.right) _move.add(_right);
    if (keys.left) _move.sub(_right);
    if (keys.up) _move.y += 1;
    if (keys.down) _move.y -= 1;
    if (_move.lengthSq() > 1e-6) camera.position.add(_move.normalize().multiplyScalar(speed * step));

    if (anchorRing?.visible) {
      const p = getActorRoot?.()?.position;
      if (p) anchorRing.position.set(p.x, p.y + 0.08, p.z);
      const pulse = Math.sin(elapsed * 4.2);
      anchorRing.scale.set(1 + 0.09 * pulse, 1, 1 + 0.09 * pulse);
      if (anchorMat) anchorMat.opacity = 0.56 + 0.24 * pulse;
    }
    hudAccum += step;
    if (hudAccum >= 0.1) { hudAccum = 0; syncHud(); }
  }

  function dispose() {
    if (disposed) return;
    disposed = true;
    exit({ silent: true });
    domElement?.removeEventListener('pointerdown', onPointerDown);
    domElement?.removeEventListener('wheel', onWheelEvent, true);
    if (typeof window !== 'undefined') {
      window.removeEventListener('pointermove', onPointerMove);
      window.removeEventListener('pointerup', onPointerUp);
    }
    anchorRing?.parent?.remove(anchorRing);
    anchorRing?.geometry?.dispose?.();
    anchorMat?.dispose?.();
    anchorRing = anchorMat = null;
  }

  return {
    isActive: () => active, enter, exit, toggle: () => (active ? exit() : enter()),
    summonActorHere, getSpeed: () => baseSpeed, setSpeed, clearKeys,
    handleKeyDown, handleKeyUp, handleWheel, update, dispose,
  };
}
