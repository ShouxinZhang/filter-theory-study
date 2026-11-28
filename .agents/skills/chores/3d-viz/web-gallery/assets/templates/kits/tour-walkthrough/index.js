/**
 * @module @viz3d/kit-tour-walkthrough
 * Reusable architectural & interior walkthrough engines (`BuildingTour`, `PalaceTour`, `TaiheTour`,
 * and generic `CameraWaypointTour`) + bundled `MeshoptDecoder`.
 * Zero coupling to gallery/playtest host source directories.
 */
import * as THREE from 'three';
import { MeshoptDecoder } from './meshopt_decoder.module.js';

export { MeshoptDecoder };

const zUpToYUp = ([x, y, z], h = 0) => new THREE.Vector3(x, z + h, -y);

function setSelectChoices(select, entries) {
  select.replaceChildren(...entries.map(([val, label]) => new Option(label, val)));
}

function createTourButton(text, action) {
  const el = document.createElement('button');
  el.type = 'button';
  el.textContent = text;
  el.className = 'tb-btn';
  el.onclick = action;
  return el;
}

function attachTourPanel(panel, container = null) {
  if (container && container.appendChild) {
    container.appendChild(panel);
    return;
  }
  const anchor = typeof document !== 'undefined' ? document.querySelector('.insp-section') : null;
  if (anchor && anchor.before) {
    anchor.before(panel);
  }
}

// ============================================================================
// 1. BuildingTour (Multi-story apartment/tower interior walkthrough + lift)
// ============================================================================

const TOWER_HEIGHTS = [0, 5.4, 9.6, 12.75, 15.90, 19.05, 22.20, 25.35, 28.50, 31.65];
const TOWER_CAMERAS = {
  street: [[39, -56, 14], [0, 0, 15]],
  lobby: [[-7.6, -11.55, 1.65], [3.2, -2.15, 2.05]],
  salon: [[-10, -8.5, 1.65], [-3, -3.4, 1.38]],
  garden: [[-17.7, -6.98, 1.64], [-7.2, -10.77, 2.09]],
  pergola: [[15.10, -10.50, 1.69], [-5, -8.0, 1.53]],
  stairs: [[-14.50, 3.79, 1.66], [-14.81, 6.39, 2.34]],
  lift: [[-3, 1.4, 1.6], [-0.35, 5.05, 1.52]],
  homeA: [[8.05, 8.16, 1.54], [13.65, 11.28, 1.13]],
  homeB: [[8.10, 0.02, 1.54], [13.10, -3.35, 1.0]],
  bed: [[3.30, 8.56, 1.50], [1.55, 11.4, 0.95]],
  kitchen: [[8.9, 8.65, 1.45], [11.09, 5.50, 1.12]],
  bath: [[4.54, 6.88, 1.53], [3.86, 5.37, 1.02]],
  bedB: [[3.3, -0.56, 1.50], [1.55, -3.40, 0.95]],
  kitchenB: [[12.48, 0.25, 1.53], [10.60, 2.57, 1.09]],
  bathB: [[4.08, 1.06, 1.59], [4.74, 2.64, 1.14]],
};
const TOWER_UNIT_VIEWS = [
  ['homeA', '北户客餐厅'], ['homeB', '南户客餐厅'],
  ['bed', '北户卧室'], ['kitchen', '北户厨房'], ['bath', '北户卫浴'],
  ['bedB', '南户卧室'], ['kitchenB', '南户厨房'], ['bathB', '南户卫浴'],
];

/**
 * Multi-story building interior walkthrough engine with floor slicing, on-demand interior packs,
 * animated stair climbing, and elevator ride simulation.
 */
export class BuildingTour {
  /**
   * @param {Object} viewer StudioViewer-compatible viewer (`scene`, `camera`, `controls`, `loader`, `_currentModel`)
   * @param {{ container?: HTMLElement|null }} [options]
   */
  constructor(viewer, { container = null } = {}) {
    this.v = viewer;
    if (viewer?.loader?.setMeshoptDecoder) {
      viewer.loader.setMeshoptDecoder(MeshoptDecoder);
    }
    this.generation = 0;
    this.viewRequest = 0;
    this.raf = 0;
    this.cache = new Map();

    const el = document.createElement('section');
    this.panel = el;
    el.hidden = true;
    el.className = 'insp-section building-tour';

    const title = document.createElement('div');
    title.className = 'insp-sec-title';
    title.textContent = '楼内导览';
    el.append(title);

    const line = (caption, id) => {
      const l = document.createElement('label');
      l.className = 'building-tour-row';
      l.append(caption);
      const s = document.createElement('select');
      s.id = id;
      l.append(s);
      el.append(l);
      return s;
    };

    this.floor = line('楼层', 'tower-floor');
    this.view = line('视角', 'tower-view');
    this.wing = line('住宅位置', 'tower-wing');
    setSelectChoices(this.wing, [['1', '东侧'], ['-1', '西侧镜像户']]);
    this.dest = line('电梯目的层', 'tower-destination');
    this.rideButton = createTourButton('乘坐电梯', () => this.ride());
    this.rideButton.id = 'tower-ride';
    this.homeButton = createTourButton('返回整楼', () => this.select(0));
    this.homeButton.id = 'tower-home';

    const buttons = document.createElement('div');
    buttons.className = 'building-actions';
    buttons.append(this.rideButton, this.homeButton);
    this.status = document.createElement('small');
    this.status.setAttribute('role', 'status');
    el.append(buttons, this.status);

    attachTourPanel(el, container);

    setSelectChoices(this.floor, [
      [0, '整栋建筑'],
      ...TOWER_HEIGHTS.map((_, i) => [i + 1, i === 0 ? '1F · 售楼大厅' : i === 1 ? '2F · 空中花园' : `${i + 1}F · 公寓`]),
    ]);
    setSelectChoices(this.dest, TOWER_HEIGHTS.map((_, i) => [i + 1, `${i + 1}F`]));
    this.dest.value = '2';

    this.floor.onchange = () => this.select(+this.floor.value);
    this.view.onchange = () => this.select(+this.floor.value, this.view.value);
    this.wing.onchange = () => this.select(+this.floor.value, this.view.value);
  }

  clear() {
    if (this.sky) {
      if (this.v.scene.background === this.sky) this.v.scene.background = new THREE.Color(0);
      this.sky.dispose();
      this.sky = null;
    }
    if (this.site) {
      this.site.removeFromParent();
      this.v._disposeObjectTree?.(this.site);
      this.site = null;
    }
    if (this.config) {
      this.v.camera.fov = this.defaultFov;
      this.v.camera.near = this.defaultNear;
      this.v.camera.updateProjectionMatrix();
      this.v.controls.minDistance = this.defaultMin;
      if (this.v._gridHelper) this.v._gridHelper.visible = true;
    }
    this.generation++;
    this.viewRequest++;
    cancelAnimationFrame(this.raf);
    this.riding = false;
    if (this.detail) {
      this.detail.removeFromParent();
      this.detail.clear();
    }
    if (this.lightGroup) this.lightGroup.removeFromParent();
    if (this.cache) {
      for (const promise of this.cache.values()) {
        promise.then((o) => this.v._disposeObjectTree?.(o)).catch(() => {});
      }
    }
    this.cache = new Map();
    this.panel.hidden = true;
    this.config = null;
  }

  mount(config) {
    this.config = config;
    const generation = this.generation;
    new THREE.TextureLoader().load(config.sky, (texture) => {
      if (this.generation !== generation) { texture.dispose(); return; }
      texture.colorSpace = THREE.SRGBColorSpace;
      texture.mapping = THREE.EquirectangularReflectionMapping;
      this.sky = texture;
      this.v.scene.background = texture;
    });
    this.siteReady = this.v.loader.loadAsync(config.site).then((g) => {
      if (this.generation !== generation) { this.v._disposeObjectTree?.(g.scene); return; }
      this.site = g.scene;
      this.site.traverse((o) => { if (o.isMesh) { o.receiveShadow = true; o.castShadow = false; } });
      this.v.scene.add(this.site);
    }).catch(() => {});

    this.root = this.v._currentModel;
    this.panel.hidden = false;
    this.current = 1;
    this.detail = new THREE.Group();
    this.detail.name = 'Interior view';
    this.v.scene.add(this.detail);
    this.lightGroup = new THREE.Group();
    this.v.scene.add(this.lightGroup);
    this.fixed = new Map();
    for (const o of this.root.children) this.fixed.set(o.name, o.position.clone());
    this.defaultMin = this.v.controls.minDistance;
    this.defaultNear = this.v.camera.near;
    this.defaultFov = this.v.camera.fov;
    this.select(0);
  }

  setView(eye, at, h, fov = 61, reflection = 1) {
    const v = this.v;
    v.controls.minDistance = 0.06;
    v.camera.near = 0.035;
    v.camera.fov = fov;
    v.camera.updateProjectionMatrix();
    const e = zUpToYUp(eye, h);
    const t = zUpToYUp(at, h);
    e.x *= reflection;
    t.x *= reflection;
    v.camera.position.copy(e);
    v.controls.target.copy(t);
    v.controls.update();
  }

  moveCabin(z, open, station) {
    for (const o of this.root.children) {
      if (o.name.startsWith('Car1_')) {
        const p = this.fixed.get(o.name);
        o.position.copy(p);
        o.position.y += z;
        if (o.name.endsWith('DoorL')) o.position.x -= 0.72 * open;
        if (o.name.endsWith('DoorR')) o.position.x += 0.72 * open;
      }
      const match = o.name.match(/^F(\d\d)_Lift1_Door([LR])$/);
      if (match) {
        o.position.copy(this.fixed.get(o.name));
        if (+match[1] === station) o.position.x += (match[2] === 'L' ? -0.72 : 0.72) * open;
      }
    }
  }

  filter(floor, kind) {
    const interior = !['plan', 'whole', 'street'].includes(kind);
    for (const o of this.root.children) {
      const name = o.name;
      const m = name.match(/^F(\d\d)_/);
      const n = m ? +m[1] : 0;
      let visible = true;
      if (floor) {
        if (name.startsWith('Roof')) visible = interior && floor === 10;
        else if (n) visible = n <= floor || (interior && n === floor + 1 && name.endsWith('_Structure'));
        if (n === floor && name.includes('_Proxy_')) visible = false;
        if (floor === 1 && name.includes('_ProxyLobby_')) visible = false;
        if (floor === 2 && name.includes('GardenPreview')) visible = false;
        if (floor === 1 && kind === 'plan' && name.includes('ArrivalCanopy')) visible = false;
      }
      o.visible = visible;
    }
    if (this.v._gridHelper) this.v._gridHelper.visible = false;
    if (this.sky) this.v.scene.background = this.sky;
  }

  pack(name) {
    if (!this.cache.has(name)) {
      const p = this.v.loader.loadAsync(this.config.packs[name]).then((g) => {
        g.scene.traverse((o) => { if (o.isMesh) { o.castShadow = true; o.receiveShadow = true; } });
        return g.scene;
      }).catch((e) => {
        if (this.cache.get(name) === p) this.cache.delete(name);
        throw e;
      });
      this.cache.set(name, p);
    }
    return this.cache.get(name);
  }

  lights(floor, kind) {
    this.lightGroup.clear();
    if (!floor || ['plan', 'garden', 'pergola'].includes(kind)) return;
    const points = floor === 1
      ? [[0, -3, 4.6], [7, -2, 4.3], [-8, -5, 4.3], [-1.2, 6.3, 2.19]]
      : floor === 2
        ? [[0, 3, 3.6]]
        : [[11, 9, 2.68], [11, -1.1, 2.68], [-11, 9, 2.68], [-11, -1.1, 2.68], [1.9, 11, 2.6], [0, 4, 2.64]];
    for (const p of points) {
      const l = new THREE.PointLight(0xffe6c7, floor === 1 ? 58 : 23, floor === 1 ? 17 : 10, 2);
      l.position.copy(zUpToYUp(p, TOWER_HEIGHTS[floor - 1]));
      this.lightGroup.add(l);
    }
  }

  async select(floor, kind) {
    if (!this.config) return;
    const rev = ++this.viewRequest;
    cancelAnimationFrame(this.raf);
    this.riding = false;
    this.rideButton.disabled = false;
    this.floor.value = String(floor);

    const list = floor === 0
      ? [['whole', '整楼鸟瞰'], ['street', '街边立面']]
      : floor === 1
        ? [['lobby', '入口与沙盘'], ['salon', '洽谈区'], ['plan', '剖面俯视']]
        : floor === 2
          ? [['garden', '花园步道'], ['pergola', '露台坐席'], ['plan', '剖面俯视']]
          : [['plan', '本层俯视'], ...TOWER_UNIT_VIEWS];
    if (floor) list.push(['lift', '候梯厅'], ['stairs', '西侧楼梯']);
    if (floor && floor < 10) list.push(['walk', '沿楼梯上行一层']);

    setSelectChoices(this.view, list);
    kind = kind || list[0][0];
    this.view.value = kind;
    this.wing.parentElement.hidden = !TOWER_UNIT_VIEWS.some(([v]) => v === kind);
    this.filter(floor, kind);
    this.detail.clear();
    this.lights(floor, kind);

    const h = floor ? TOWER_HEIGHTS[floor - 1] : 0;
    const v = this.v;
    if (kind === 'walk') { this.walk(floor); return; }
    if (kind === 'whole') {
      v.controls.minDistance = this.defaultMin;
      v.camera.near = this.defaultNear;
      v.camera.fov = this.defaultFov;
      v.camera.updateProjectionMatrix();
      v.resetView();
    } else if (kind === 'plan') {
      this.setView([0, -12, 39], [0, 2.6, 0], h, 53);
    } else {
      this.setView(
        ...TOWER_CAMERAS[kind],
        h,
        kind === 'street' ? 47 : 65,
        TOWER_UNIT_VIEWS.some(([a]) => a === kind) ? +this.wing.value : 1
      );
    }
    if (floor) this.current = floor;
    this.moveCabin(TOWER_HEIGHTS[this.current - 1], 1, this.current);
    this.status.textContent = '';
    if (!floor) return;

    this.status.textContent = '正在载入本层细节…';
    try {
      const assets = await Promise.all((floor === 1 ? ['lobby'] : floor === 2 ? ['garden'] : ['home-a', 'home-b']).map((k) => this.pack(k)));
      if (this.viewRequest !== rev) return;
      for (const [i, asset] of assets.entries()) {
        for (const sign of floor >= 3 ? [1, -1] : [1]) {
          const o = asset.clone(true);
          o.name = floor >= 3 ? `F${String(floor).padStart(2, '0')}_${i ? 'B' : 'A'}_${sign === 1 ? 'E' : 'W'}` : 'Public';
          o.scale.x *= sign;
          o.position.y += h;
          this.detail.add(o);
        }
      }
      this.status.textContent = `${floor}F · ${this.view.selectedOptions[0].textContent}`;
    } catch {
      if (this.viewRequest === rev) this.status.textContent = '本层载入失败，重新选择楼层可重试';
    }
  }

  walk(floor) {
    const z = TOWER_HEIGHTS[floor - 1];
    const rise = TOWER_HEIGHTS[floor] - z;
    const count = floor === 1 ? 4 : 2;
    this.filter(0, 'whole');
    this.current = floor;
    this.riding = true;
    this.rideButton.disabled = true;

    const points = [[-15.19, 3.78, z + 1.55], [-15.19, 4.54, z + 1.55]];
    for (let f = 0; f < count; f++) {
      const out = f % 2 === 0;
      const x = out ? -15.19 : -13.81;
      const y = out ? 7.05 : 4.54;
      const h = z + 1.55 + rise * (f + 1) / count;
      points.push([x, y, h], [x, y + (out ? 0.40 : -0.40), h]);
      if (f + 1 < count) {
        points.push([out ? -13.81 : -15.19, y + (out ? 0.40 : -0.40), h], [out ? -13.81 : -15.19, y, h]);
      }
    }
    points.push([-13.54, 3.94, z + rise + 1.55], [-12.65, 3.94, z + rise + 1.55]);

    const curve = new THREE.CatmullRomCurve3(points.map((p) => zUpToYUp(p)), false, 'centripetal');
    const len = curve.getLength();
    const start = performance.now();
    this.status.textContent = `${floor}F → ${floor + 1}F · 西侧楼梯`;

    const tick = (now) => {
      if (!this.riding) return;
      const t = Math.max(0, Math.min(1, (now - start) / (len * 620)));
      if (t === 1) { this.select(floor + 1, 'stairs'); return; }
      const eye = curve.getPointAt(t);
      const next = curve.getPointAt(Math.min(1, t + 0.035));
      const v = this.v;
      v.camera.near = 0.035;
      v.camera.fov = 72;
      v.camera.updateProjectionMatrix();
      v.controls.minDistance = 0.02;
      v.camera.position.copy(eye);
      v.controls.target.copy(next);
      v.controls.update();
      this.raf = requestAnimationFrame(tick);
    };
    tick(start);
  }

  ride() {
    if (!this.config || this.riding) return;
    const arrival = +this.dest.value;
    const departure = this.current;
    if (arrival === departure) { this.select(arrival, 'lift'); return; }
    this.viewRequest++;
    this.riding = true;
    this.rideButton.disabled = true;
    this.detail.clear();
    this.lightGroup.clear();
    this.filter(0, 'whole');

    const sceneLight = new THREE.PointLight(0xffe9c4, 9, 4, 2);
    this.lightGroup.add(sceneLight);
    const a = TOWER_HEIGHTS[departure - 1];
    const b = TOWER_HEIGHTS[arrival - 1];
    const travel = 1000 + Math.abs(a - b) * 110;
    const t0 = performance.now();
    const camera = (z) => {
      this.setView([-1.20, 7.00, 1.60], [-1.20, 4.55, 1.42], z, 74);
      sceneLight.position.copy(zUpToYUp([-1.25, 6.15, 2.2], z));
    };
    const tick = (now) => {
      if (!this.riding) return;
      const t = Math.max(0, now - t0);
      let z = a;
      let open = 0;
      let station = 0;
      if (t < 800) { open = 1 - t / 800; station = departure; }
      else if (t < 800 + travel) { const u = (t - 800) / travel; z = a + (b - a) * (u * u * (3 - 2 * u)); }
      else { z = b; station = arrival; open = Math.min(1, (t - 800 - travel) / 800); }
      this.moveCabin(z, open, station);
      camera(z);
      const nearest = TOWER_HEIGHTS.reduce((best, h, i) => (Math.abs(h - z) < Math.abs(TOWER_HEIGHTS[best] - z) ? i : best), 0);
      this.status.textContent = `轿厢 ${nearest + 1}F → ${arrival}F`;
      if (t >= 2000 + travel) { this.current = arrival; this.select(arrival, 'lift'); return; }
      this.raf = requestAnimationFrame(tick);
    };
    tick(performance.now());
  }

  dispose() {
    this.clear();
    this.panel.remove();
  }
}

// ============================================================================
// 2. PalaceTour (Cloud Palace megastructure tour + LOD swap + live pool water)
// ============================================================================

const PALACE_VIEWS = {
  overview: ['全城鸟瞰', [579, -912, 410], [0, 9, 69], 42],
  eaves: ['长廊檐瓦近观', [159.05, 51.98, 96.84], [157.94, 53.82, 96.48], 38],
  paving: ['廊内铺地近观', [158.85, 54.85, 80.0], [157.94, 54.78, 79.53], 38],
  bank: ['东镜池 · 灯影', [110, -143.4, 81.15], [116, -152.8, 79.45], 38],
  bankWest: ['西镜池 · 灯影', [-38, -143.4, 81.15], [-32, -152.8, 79.45], 38],
  gallery: ['擎云长廊 · 侧立面', [222, -122, 86], [220, 64, 72], 55],
  colonnade: ['巨柱下仰望', [231, 3, 34], [200, 66, 76], 64],
  walk: ['高廊内平视', [164, 66, 86], [280, 64, 110], 65],
  mirror: ['双池水岸', [115, -154, 84], [-15, -54, 88], 54],
  axis: ['南天门中轴', [84, -522, 126], [0, 134, 95], 56],
  court: ['朝会大殿', [70, -32, 94], [0, 72, 104], 53],
  summit: ['北部上宫', [175, 203, 198], [0, 349, 155], 53],
  islands: ['悬阁离岛', [525, -352, 181], [234, 82, 92], 54],
};

/**
 * Megastructure palace walkthrough with sky dome, close-range bay-skin LOD replacement,
 * cloud-mist toggle, and dynamic mirror-pool water surface mounting.
 */
export class PalaceTour {
  constructor(viewer, { container = null, assetId = 'architecture.cloud_palace' } = {}) {
    this.v = viewer;
    this.assetId = assetId;
    const panel = document.createElement('section');
    panel.id = 'palace-tour';
    panel.className = 'insp-section building-tour';
    panel.hidden = true;

    const title = document.createElement('h3');
    title.textContent = '云海天宫导览';
    const label = document.createElement('label');
    label.className = 'building-tour-row';
    label.textContent = '游览位置';
    this.select = document.createElement('select');
    this.select.id = 'palace-view';
    this.select.setAttribute('aria-label', '游览位置');
    for (const [key, [text]] of Object.entries(PALACE_VIEWS)) this.select.add(new Option(text, key));
    label.append(this.select);
    this.select.onchange = () => this.view(this.select.value);

    const cloudLabel = document.createElement('label');
    this.cloud = document.createElement('input');
    this.cloud.type = 'checkbox';
    this.cloud.id = 'palace-mist';
    cloudLabel.append(this.cloud, document.createTextNode(' 显示云海'));
    this.cloud.onchange = () => { if (this.mist) this.mist.visible = this.cloud.checked; };

    const links = document.createElement('div');
    links.style.cssText = 'display:flex;gap:.6rem;flex-wrap:wrap';
    for (const [key, text] of [['island-gallery', '整条长廊'], ['skywalk-bent', '双柱排架'], ['titan-pier', '单根巨柱']]) {
      const a = document.createElement('a');
      a.href = `?asset=${encodeURIComponent(this.assetId)}&part=${key}`;
      a.textContent = text;
      links.append(a);
    }
    this.structure = document.createElement('a');
    this.structure.textContent = '无云构造立面';
    this.structure.target = '_blank';
    this.structure.rel = 'noopener';
    links.append(this.structure);

    this.photos = document.createElement('details');
    const summ = document.createElement('summary');
    summ.textContent = '模型摄影';
    this.photos.append(summ);
    this.photoGrid = document.createElement('div');
    this.photoGrid.style.cssText = 'display:grid;grid-template-columns:repeat(2,1fr);gap:.4rem';
    this.photos.append(this.photoGrid);
    this.photos.ontoggle = () => {
      if (!this.config || !this.photos.open || this.photoGrid.children.length) return;
      for (const [key, [text]] of Object.entries(PALACE_VIEWS)) {
        const a = document.createElement('a');
        a.href = `${this.config.base}/photos/${key}.jpg`;
        a.target = '_blank';
        a.rel = 'noopener';
        const img = document.createElement('img');
        img.src = a.href;
        img.alt = text;
        img.loading = 'lazy';
        img.style.width = '100%';
        a.append(img, document.createTextNode(text));
        this.photoGrid.append(a);
      }
    };

    panel.append(title, label, cloudLabel, links, this.photos);
    attachTourPanel(panel, container);
    this.panel = panel;
  }

  mount(config) {
    const v = this.v;
    this.config = config;
    this.structure.href = `${config.base}/photos/skywalk-structure.jpg`;
    this.saved = {
      fov: v.camera.fov,
      near: v.camera.near,
      far: v.camera.far,
      min: v.controls.minDistance,
      max: v.controls.maxDistance,
      grid: v._gridHelper?.visible,
      floor: v._shadowFloor?.visible,
      background: v.scene.background,
    };
    this.root = v._currentModel;
    this.mist = this.root.getObjectByName('mist');
    this.cloud.checked = true;
    this.panel.hidden = false;
    if (v._gridHelper) v._gridHelper.visible = false;
    if (v._shadowFloor) v._shadowFloor.visible = false;
    this.mist?.traverse((o) => {
      if (o.isMesh) {
        o.castShadow = false;
        o.receiveShadow = false;
        for (const m of [].concat(o.material)) m.depthWrite = false;
      }
    });

    const token = (this.generation = (this.generation || 0) + 1);
    new THREE.TextureLoader().load(`${config.base}/realm-sky.jpg`, (texture) => {
      if (token !== this.generation) { texture.dispose(); return; }
      texture.colorSpace = THREE.SRGBColorSpace;
      texture.mapping = THREE.EquirectangularReflectionMapping;
      this.sky = texture;
      v.scene.background = texture;
    });

    this.skins = [];
    this.surfaces = [];
    this.root.updateMatrixWorld(true);
    this.root.traverse((o) => {
      if (/^bay-skin-/.test(o.name)) this.skins.push(o);
      if (/^live-water-/.test(o.name)) this.surfaces.push(o);
    });
    this.nearby = new THREE.Vector3();
    this.onMove = () => this.updateCloseRange();
    v.controls.addEventListener('change', this.onMove);

    import(new URL(`${config.base}/pool-water.js`, document.baseURI).href).then((module) => {
      if (this.generation === token) {
        this.waterModule = module;
        this.updateCloseRange();
      }
    }).catch((error) => console.error('镜池水面载入失败', error));

    const initial = new URL(location.href).searchParams.get('skyview');
    this.view(Object.hasOwn(PALACE_VIEWS, initial) ? initial : 'overview');
  }

  updateCloseRange() {
    const v = this.v;
    const eye = v.camera.position;
    let nearest = null;
    let shortest = 31;
    for (const skin of this.skins) {
      skin.getWorldPosition(this.nearby);
      this.nearby.y += 10;
      const distance = eye.distanceTo(this.nearby);
      if (distance < shortest) { nearest = skin; shortest = distance; }
    }
    if (nearest && !this.high && !this.highRequest) {
      const generation = this.generation;
      this.highRequest = v.loader.loadAsync(`${this.config.base}/detail/near-bay-skin.glb`).then((g) => {
        if (generation !== this.generation) { v._disposeObjectTree?.(g.scene); return; }
        this.high = g.scene;
        this.high.traverse((o) => { if (o.isMesh) { o.castShadow = true; o.receiveShadow = true; } });
        this.high.matrixAutoUpdate = false;
        v.scene.add(this.high);
        this.updateCloseRange();
      }).catch((error) => console.error('长廊近景载入失败', error));
    }
    if (this.high) {
      if (this.hiddenSkin) this.hiddenSkin.visible = true;
      this.hiddenSkin = nearest;
      this.high.visible = Boolean(nearest);
      if (nearest) {
        nearest.visible = false;
        this.high.matrix.copy(nearest.matrixWorld);
        this.high.matrixWorldNeedsUpdate = true;
      }
    }

    let pool = null;
    let min = 90;
    for (const surface of this.surfaces) {
      surface.getWorldPosition(this.nearby);
      const dx = Math.max(0, Math.abs(eye.x - this.nearby.x) - 46.25);
      const dz = Math.max(0, Math.abs(eye.z - this.nearby.z) - 54.75);
      const above = eye.y - this.nearby.y;
      const distance = Math.hypot(dx, dz, above);
      if (above > 0 && distance < min) { pool = surface; min = distance; }
    }
    if (this.waterModule && pool !== this.pool) {
      this.water?.dispose();
      this.pool = pool;
      this.water = pool ? this.waterModule.mountWater(v.scene, v.renderer, pool) : null;
    }
  }

  view(key) {
    this.select.value = key;
    const v = this.v;
    const [, pos, aim, fov] = PALACE_VIEWS[key];
    const lo = key === 'overview' || key === 'islands';
    const target = zUpToYUp(aim);
    const eye = zUpToYUp(pos);
    if (key === 'overview' && v.camera.aspect < 0.94) {
      eye.sub(target).multiplyScalar(0.94 / Math.max(v.camera.aspect, 0.48)).add(target);
    }
    v.camera.fov = fov;
    v.camera.near = 0.15;
    v.camera.far = 7000;
    v.camera.updateProjectionMatrix();
    v.controls.minDistance = 0.25;
    v.controls.maxDistance = 3400;
    v.camera.position.copy(eye);
    v.controls.target.copy(target);
    v.controls.update();
    v._updateShadowFrustum?.(target, lo ? 520 : key === 'walk' ? 68 : 175);
  }

  clear() {
    if (!this.saved) return;
    const v = this.v;
    const s = this.saved;
    v.camera.fov = s.fov;
    v.camera.near = s.near;
    v.camera.far = s.far;
    v.camera.updateProjectionMatrix();
    v.controls.minDistance = s.min;
    v.controls.maxDistance = s.max;
    if (v._gridHelper) v._gridHelper.visible = s.grid;
    if (v._shadowFloor) v._shadowFloor.visible = s.floor;
    if (this.sky) {
      if (v.scene.background === this.sky) v.scene.background = s.background;
      this.sky.dispose();
      this.sky = null;
    }
    v.controls.removeEventListener('change', this.onMove);
    this.water?.dispose();
    this.water = null;
    this.pool = null;
    this.waterModule = null;
    if (this.hiddenSkin) this.hiddenSkin.visible = true;
    this.hiddenSkin = null;
    if (this.high) {
      this.high.removeFromParent();
      v._disposeObjectTree?.(this.high);
    }
    this.high = null;
    this.highRequest = null;
    this.skins = [];
    this.surfaces = [];
    this.generation++;
    this.panel.hidden = true;
    this.photos.open = false;
    this.photoGrid.replaceChildren();
    this.root = null;
    this.mist = null;
    this.config = null;
    this.saved = null;
  }

  dispose() {
    this.clear();
    this.panel.remove();
  }
}

// ============================================================================
// 3. TaiheTour (Hall of Supreme Harmony tour + layer cutaway + roof detail LOD)
// ============================================================================

const TAIHE_VIEWS = {
  hero: ['东南全景', [44, -142, 28], [0, -4, 13], 44],
  south: ['南立面', [0, -135, 14], [0, 0, 15], 45],
  stone: ['御路与月台', [18, -66, 8], [5, -27, 9], 50],
  timber: ['外檐斗栱', [11, -30, 13], [6, -17, 16.8], 48],
  interior: ['宝座与座屏', [2.75, -1.95, 12.05], [0, 4.12, 11.03], 48],
  throne: ['宝座正面近观', [0.05, 0.47, 11.52], [0, 3.82, 10.93], 36],
  caisson: ['仰看藻井', [1.5, 1.4, 13.8], [0, 3.8, 21], 58],
  roof: ['上檐脊饰', [40, -29, 29], [25, -11, 26], 46],
  section: ['木架剖视', [44, -75, 52], [0, 0, 13], 48],
};

const TAIHE_LAYERS = {
  upper: ['上檐屋面', /^zone-roof-upper$/],
  lower: ['下檐屋面', /^zone-roof-lower$/],
  facade: ['南、东外檐', /^zone-(timber-(south|east)|finish-(upper|lower)-(south|east)|plaque-nameboard)$/],
  ceiling: ['天花、藻井', /^zone-in-(ceiling|caisson)$/],
  attic: ['上部木架', /^zone-(timber-(upper|attic)|finish-upper-.*)$/],
};

/**
 * Heritage palace hall walkthrough engine with camera presets, structural layer toggles,
 * close-range roof tile LOD loading, interior warm lighting, and photography gallery.
 */
export class TaiheTour {
  constructor(viewer, { container = null } = {}) {
    this.viewer = viewer;
    const p = document.createElement('section');
    p.className = 'insp-section building-tour';
    p.id = 'taihe-tour';
    p.hidden = true;

    const heading = document.createElement('h3');
    heading.textContent = '太和殿导览';
    p.append(heading);

    const select = document.createElement('select');
    select.id = 'taihe-view';
    select.setAttribute('aria-label', '太和殿视角');
    for (const [id, [label]] of Object.entries(TAIHE_VIEWS)) select.add(new Option(label, id));
    this.select = select;
    p.append(select);
    select.onchange = () => this.show(select.value);

    const controls = document.createElement('div');
    controls.style.cssText = 'display:flex;flex-wrap:wrap;gap:.25rem .6rem;margin-top:.5rem';
    this.checks = {};
    for (const [id, [text]] of Object.entries(TAIHE_LAYERS)) {
      const label = document.createElement('label');
      const box = document.createElement('input');
      box.type = 'checkbox';
      box.checked = true;
      label.append(box, document.createTextNode(text));
      controls.append(label);
      this.checks[id] = box;
      box.onchange = () => this.filter();
    }
    p.append(controls);
    attachTourPanel(p, container);
    this.panel = p;
  }

  updateDetail() {
    if (!this.saved) return;
    const v = this.viewer;
    const c = v.camera.position;
    const close = this.select.value === 'roof'
      || (this.select.value !== 'section' && c.y > 16 && Math.abs(c.x) < 46 && Math.abs(c.z) < 38);
    this.wantsDetail = close;
    if (close && !this.detail && !this.detailRequest) {
      const epoch = this.epoch;
      this.detailRequest = v.loader.loadAsync(this.config.roofDetail).then((g) => {
        if (this.epoch !== epoch) { v._disposeObjectTree?.(g.scene); return; }
        this.detail = g.scene;
        this.detail.traverse((o) => { if (o.isMesh) { o.castShadow = true; o.receiveShadow = true; } });
        v.scene.add(this.detail);
        this.updateDetail();
      }).catch(() => { if (this.epoch === epoch) this.detailRequest = null; });
    }
    const near = Boolean(this.detail) && close;
    if (this.detail) {
      this.detail.visible = near;
      this.detail.traverse((o) => {
        for (const id of ['lower', 'upper']) {
          if (o.name === `zone-roof-${id}`) o.visible = this.checks[id].checked;
        }
      });
    }
    v._currentModel?.traverse((o) => {
      if (/^roof-(upper|lower)-(long|end)-geometry/.test(o.name)) o.visible = !near;
    });
  }

  mount(config) {
    this.config = config;
    this.onOrbit = () => this.updateDetail();
    this.viewer.controls.addEventListener('change', this.onOrbit);

    const v = this.viewer;
    this.saved = { fov: v.camera.fov, near: v.camera.near, min: v.controls.minDistance };
    const epoch = (this.epoch = (this.epoch || 0) + 1);
    new THREE.TextureLoader().load(config.sky, (texture) => {
      if (this.epoch !== epoch) { texture.dispose(); return; }
      texture.colorSpace = THREE.SRGBColorSpace;
      texture.mapping = THREE.EquirectangularReflectionMapping;
      this.sky = texture;
      v.scene.background = texture;
    });

    const ground = new THREE.Mesh(
      new THREE.PlaneGeometry(1500, 1500),
      new THREE.MeshStandardMaterial({ color: 0x958c80, roughness: 0.98 })
    );
    ground.rotation.x = -Math.PI / 2;
    ground.position.y = -0.34;
    ground.receiveShadow = true;
    v.scene.add(ground);
    this.ground = ground;

    this.photos?.remove();
    this.photos = document.createElement('details');
    const title = document.createElement('summary');
    title.textContent = '建筑摄影 · 九个机位';
    this.photos.append(title);
    const grid = document.createElement('div');
    grid.style.cssText = 'display:grid;grid-template-columns:1fr 1fr;gap:.35rem;margin-top:.4rem';
    this.photos.append(grid);
    this.photos.ontoggle = () => {
      if (!this.photos.open || grid.children.length) return;
      for (const [name, label] of [
        ['hero', '东南全景'], ['south', '南立面'], ['stone', '月台石作'],
        ['timber', '重檐木作'], ['axis', '殿内中轴'], ['interior', '金漆宝座'],
        ['caisson', '盘龙藻井'], ['roof', '垂脊与瓦陇'], ['section', '木架剖视'],
      ]) {
        const a = document.createElement('a');
        a.href = `${config.photos}/${name}.jpg`;
        a.target = '_blank';
        a.rel = 'noopener';
        const im = document.createElement('img');
        im.src = a.href;
        im.alt = label;
        im.loading = 'lazy';
        im.style.width = '100%';
        a.append(im, document.createTextNode(label));
        grid.append(a);
      }
    };
    const downloads = document.createElement('div');
    downloads.style.cssText = 'display:flex;gap:.6rem;flex-wrap:wrap;margin-top:.5rem';
    for (const [file, label] of [
      ['taihe-hall-complete.glb', '完整 GLB'],
      ['taihe-hall.blend', 'Blender'],
      ['taihe-authoring.zip', '生成源'],
      ['taihe-gallery.mp4', '操作录像'],
    ]) {
      const link = document.createElement('a');
      link.href = `${config.photos}/../downloads/${file}`;
      link.textContent = label;
      link.download = file;
      downloads.append(link);
    }
    this.photos.append(downloads);
    this.panel.append(this.photos);
    this.panel.hidden = false;

    this.lights = new THREE.Group();
    v.scene.add(this.lights);
    for (const [eye, power, tint] of [[[-3, -6, 15], 180, 0xffedd2], [[5, 4, 14], 90, 0xffead2], [[0, 4, 16], 60, 0xffecd2]]) {
      const lamp = new THREE.PointLight(tint, power, 25);
      lamp.position.copy(zUpToYUp(eye));
      this.lights.add(lamp);
    }
    if (v._gridHelper) v._gridHelper.visible = false;
    const preset = new URL(location.href).searchParams.get('hallview');
    this.show(Object.hasOwn(TAIHE_VIEWS, preset) ? preset : 'hero');
  }

  clear() {
    if (!this.saved) return;
    const v = this.viewer;
    v.camera.fov = this.saved.fov;
    v.camera.near = this.saved.near;
    v.controls.minDistance = this.saved.min;
    if (v._gridHelper) v._gridHelper.visible = true;
    this.viewer.controls.removeEventListener('change', this.onOrbit);
    this.epoch++;
    if (this.detail) {
      this.detail.removeFromParent();
      v._disposeObjectTree?.(this.detail);
    }
    this.detail = null;
    this.detailRequest = null;
    this.ground.removeFromParent();
    this.ground.geometry.dispose();
    this.ground.material.dispose();
    if (this.sky) {
      if (v.scene.background === this.sky) v.scene.background = new THREE.Color(0xb8c6d0);
      this.sky.dispose();
      this.sky = null;
    }
    v.camera.updateProjectionMatrix();
    this.lights.removeFromParent();
    this.saved = null;
    this.panel.hidden = true;
  }

  filter() {
    this.viewer._currentModel?.traverse((o) => {
      const matches = Object.entries(TAIHE_LAYERS).filter(([, rule]) => rule[1].test(o.name));
      if (matches.length) o.visible = matches.every(([id]) => this.checks[id].checked);
    });
    this.updateDetail();
  }

  show(id) {
    this.select.value = id;
    const [, eye, at, fov] = TAIHE_VIEWS[id];
    const v = this.viewer;
    for (const box of Object.values(this.checks)) box.checked = id !== 'section';
    this.filter();
    v.camera.position.copy(zUpToYUp(eye));
    v.controls.target.copy(zUpToYUp(at));
    v.camera.fov = fov;
    v.camera.near = 0.04;
    v.controls.minDistance = 0.07;
    v.camera.updateProjectionMatrix();
    v.controls.update();
    this.updateDetail();
  }

  dispose() {
    this.clear();
    this.panel.remove();
  }
}

// ============================================================================
// 4. CameraWaypointTour (Generic data-driven multi-viewpoint & layer walkthrough)
// ============================================================================

/**
 * Lightweight data-driven camera waypoint & layer visibility walkthrough controller
 * for future architectural or large-scale showcase assets.
 */
export class CameraWaypointTour {
  /**
   * @param {Object} viewer
   * @param {{
   *   title?: string,
   *   zUp?: boolean,
   *   views: Array<{ id: string, label: string, eye: [number, number, number], target: [number, number, number], fov?: number }>,
   *   layers?: Array<{ id: string, label: string, pattern: RegExp }>,
   *   container?: HTMLElement|null,
   * }} config
   */
  constructor(viewer, { title = '视角导览', zUp = false, views = [], layers = [], container = null } = {}) {
    this.viewer = viewer;
    this.zUp = zUp;
    this.views = new Map(views.map((v) => [v.id, v]));
    this.layers = layers;
    this.saved = null;

    const panel = document.createElement('section');
    panel.className = 'insp-section building-tour';
    panel.hidden = true;
    const h = document.createElement('h3');
    h.textContent = title;
    panel.append(h);

    this.select = document.createElement('select');
    for (const v of views) this.select.add(new Option(v.label, v.id));
    this.select.onchange = () => this.show(this.select.value);
    panel.append(this.select);

    this.checks = {};
    if (layers.length > 0) {
      const boxWrap = document.createElement('div');
      boxWrap.style.cssText = 'display:flex;flex-wrap:wrap;gap:.25rem .6rem;margin-top:.5rem';
      for (const layer of layers) {
        const lbl = document.createElement('label');
        const cb = document.createElement('input');
        cb.type = 'checkbox';
        cb.checked = true;
        cb.onchange = () => this.applyLayers();
        lbl.append(cb, document.createTextNode(layer.label));
        boxWrap.append(lbl);
        this.checks[layer.id] = cb;
      }
      panel.append(boxWrap);
    }

    attachTourPanel(panel, container);
    this.panel = panel;
  }

  mount(initialId = null) {
    const v = this.viewer;
    this.saved = {
      fov: v.camera.fov,
      near: v.camera.near,
      far: v.camera.far,
      min: v.controls.minDistance,
    };
    this.panel.hidden = false;
    const first = initialId && this.views.has(initialId) ? initialId : this.views.keys().next().value;
    if (first) this.show(first);
  }

  applyLayers() {
    this.viewer._currentModel?.traverse((o) => {
      const matches = this.layers.filter((l) => l.pattern.test(o.name));
      if (matches.length) o.visible = matches.every((l) => this.checks[l.id].checked);
    });
  }

  show(id) {
    const preset = this.views.get(id);
    if (!preset) return;
    this.select.value = id;
    const v = this.viewer;
    const toVec = (arr) => (this.zUp ? zUpToYUp(arr) : new THREE.Vector3(arr[0], arr[1], arr[2]));
    v.camera.position.copy(toVec(preset.eye));
    v.controls.target.copy(toVec(preset.target));
    if (typeof preset.fov === 'number') {
      v.camera.fov = preset.fov;
      v.camera.updateProjectionMatrix();
    }
    v.controls.update();
  }

  clear() {
    if (!this.saved) return;
    const v = this.viewer;
    v.camera.fov = this.saved.fov;
    v.camera.near = this.saved.near;
    v.camera.far = this.saved.far;
    v.controls.minDistance = this.saved.min;
    v.camera.updateProjectionMatrix();
    this.saved = null;
    this.panel.hidden = true;
  }

  dispose() {
    this.clear();
    this.panel.remove();
  }
}
