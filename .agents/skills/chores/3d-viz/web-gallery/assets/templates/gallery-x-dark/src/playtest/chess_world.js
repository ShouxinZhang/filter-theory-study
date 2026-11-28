import * as THREE from 'three';

const GLB_PATHS = {
  board: './assets/chess/board/chessboard_arena.glb',
  pawn: './assets/chess/pieces/pawn.glb',
  rook: './assets/chess/pieces/rook.glb',
  knight: './assets/chess/pieces/knight.glb',
  bishop: './assets/chess/pieces/bishop.glb',
  queen: './assets/chess/pieces/queen.glb',
  king: './assets/chess/pieces/king.glb',
  ladder: './assets/chess/props/ladder.glb',
  jumpPad: './assets/chess/props/jump_pad.glb',
  clock: './assets/chess/props/chess_clock.glb',
};

const BACK_RANK = ['rook', 'knight', 'bishop', 'queen', 'king', 'bishop', 'knight', 'rook'];

// Multi-tier cylindrical standable ledges & tapering shaft radii for each piece type
const PIECE_PROFILES = {
  pawn: {
    maxR: 1.65,
    height: 4.20,
    tiers: [
      { y: 0.85, r: 1.65, shaftR: 1.50 },
      { y: 2.85, r: 1.18, shaftR: 0.96 },
      { y: 4.20, r: 0.96, shaftR: 0.78 },
    ],
  },
  rook: {
    maxR: 1.95,
    height: 5.80,
    tiers: [
      { y: 0.90, r: 1.95, shaftR: 1.80 },
      { y: 5.15, r: 1.65, shaftR: 1.38 },
      { y: 5.80, r: 1.65, shaftR: 1.48 },
    ],
  },
  knight: {
    maxR: 2.00,
    height: 6.60,
    tiers: [
      { y: 1.00, r: 2.00, shaftR: 1.82 },
      { y: 3.40, r: 1.50, shaftR: 1.28 },
      { y: 6.60, r: 1.15, shaftR: 0.98 },
    ],
  },
  bishop: {
    maxR: 2.00,
    height: 7.40,
    tiers: [
      { y: 1.10, r: 2.00, shaftR: 1.82 },
      { y: 3.20, r: 1.52, shaftR: 1.26 },
      { y: 5.05, r: 1.32, shaftR: 1.08 },
      { y: 7.40, r: 1.05, shaftR: 0.85 },
    ],
  },
  queen: {
    maxR: 2.35,
    height: 9.60,
    tiers: [
      { y: 1.30, r: 2.35, shaftR: 2.15 },
      { y: 4.20, r: 1.80, shaftR: 1.52 },
      { y: 6.90, r: 1.52, shaftR: 1.28 },
      { y: 7.95, r: 1.38, shaftR: 1.14 },
      { y: 9.60, r: 1.15, shaftR: 0.92 },
    ],
  },
  king: {
    maxR: 2.55,
    height: 11.40,
    tiers: [
      { y: 1.50, r: 2.55, shaftR: 2.35 },
      { y: 4.30, r: 1.95, shaftR: 1.66 },
      { y: 7.10, r: 1.68, shaftR: 1.42 },
      { y: 9.20, r: 1.48, shaftR: 1.22 },
      { y: 10.10, r: 1.32, shaftR: 1.08 },
      { y: 11.40, r: 0.72, shaftR: 0.52 },
    ],
  },
};

// Standard 8m square center helper: col 0..7 (a..h), rank 0..7 (1..8)
function squareCenter(col, rank) {
  return {
    x: -28 + col * 8,
    z: 28 - rank * 8,
  };
}

function createSkyDomeTexture() {
  const canvas = document.createElement('canvas');
  canvas.width = 64;
  canvas.height = 512;
  const ctx = canvas.getContext('2d');
  const grad = ctx.createLinearGradient(0, 0, 0, 512);
  grad.addColorStop(0.0, '#274b78');
  grad.addColorStop(0.28, '#5585b5');
  grad.addColorStop(0.47, '#c7d8e8');
  grad.addColorStop(0.51, '#f3e3c6');
  grad.addColorStop(0.56, '#c8b496');
  grad.addColorStop(0.72, '#3d332a');
  grad.addColorStop(1.0, '#181410');
  ctx.fillStyle = grad;
  ctx.fillRect(0, 0, 64, 512);
  const tex = new THREE.CanvasTexture(canvas);
  tex.colorSpace = THREE.SRGBColorSpace;
  return tex;
}

function createCourtyardFloorTexture() {
  const canvas = document.createElement('canvas');
  canvas.width = 512;
  canvas.height = 512;
  const ctx = canvas.getContext('2d');
  ctx.fillStyle = '#262320';
  ctx.fillRect(0, 0, 512, 512);
  ctx.strokeStyle = '#38322c';
  ctx.lineWidth = 4;
  for (let i = 0; i <= 512; i += 64) {
    ctx.beginPath();
    ctx.moveTo(i, 0);
    ctx.lineTo(i, 512);
    ctx.moveTo(0, i);
    ctx.lineTo(512, i);
    ctx.stroke();
  }
  ctx.strokeStyle = 'rgba(200, 155, 84, 0.16)';
  ctx.lineWidth = 2;
  ctx.strokeRect(4, 4, 504, 504);
  const tex = new THREE.CanvasTexture(canvas);
  tex.colorSpace = THREE.SRGBColorSpace;
  tex.wrapS = THREE.RepeatWrapping;
  tex.wrapT = THREE.RepeatWrapping;
  tex.repeat.set(24, 24);
  return tex;
}

function createChessTargetTexture(label, isMelee) {
  const canvas = document.createElement('canvas');
  canvas.width = 512;
  canvas.height = 704;
  const ctx = canvas.getContext('2d');

  ctx.fillStyle = '#181412';
  ctx.fillRect(0, 0, 512, 704);
  ctx.strokeStyle = isMelee ? '#ffd400' : '#1d9bf0';
  ctx.lineWidth = 14;
  ctx.strokeRect(14, 14, 484, 676);

  const cx = 256;
  const cy = 365;
  const rings = [
    { r: 185, fill: '#11161e', stroke: isMelee ? '#ffd400' : '#1d9bf0', lw: 10 },
    { r: 132, fill: '#1b1a14', stroke: '#c89b54', lw: 8 },
    { r: 82, fill: '#221c10', stroke: '#ffd400', lw: 8 },
    { r: 38, fill: '#ffd400', stroke: '#ffffff', lw: 4 },
  ];
  for (const ring of rings) {
    ctx.beginPath();
    ctx.arc(cx, cy, ring.r, 0, Math.PI * 2);
    ctx.fillStyle = ring.fill;
    ctx.fill();
    ctx.strokeStyle = ring.stroke;
    ctx.lineWidth = ring.lw;
    ctx.stroke();
  }

  ctx.fillStyle = '#f3e7d3';
  ctx.font = 'bold 46px ui-monospace, SFMono-Regular, Menlo, monospace';
  ctx.textAlign = 'center';
  ctx.textBaseline = 'middle';
  ctx.fillText(label, cx, 84);

  const tex = new THREE.CanvasTexture(canvas);
  tex.colorSpace = THREE.SRGBColorSpace;
  tex.anisotropy = 4;
  return tex;
}

function clonePieceMesh(template, isBlack, blackBodyMat, blackTrimMat) {
  const clone = template.clone(true);
  clone.traverse((obj) => {
    if (!obj.isMesh) return;
    obj.castShadow = true;
    obj.receiveShadow = true;
    if (isBlack && obj.material) {
      const replaceOne = (mat) => {
        const name = mat?.name || '';
        if (name.includes('Body') || name.includes('Marble')) {
          return blackBodyMat;
        }
        if (name.includes('Trim') || name.includes('Brass')) {
          return blackTrimMat;
        }
        return blackBodyMat;
      };
      obj.material = Array.isArray(obj.material)
        ? obj.material.map(replaceOne)
        : replaceOne(obj.material);
    }
  });
  return clone;
}

export class ChessWorld {
  constructor(scene) {
    this.scene = scene;
    this.root = new THREE.Group();
    this.root.name = '__Chess_World';
    this.root.visible = false;
    this.scene.add(this.root);

    this.loaded = false;
    this.pieces = [];
    this.ladders = [];
    this.jumpPads = [];
    this.targets = [];
    this.hitCount = 0;

    // Giant Chess Clock world footprint (placed at x=46.5, y=-1.80, z=0, rotY=-PI/2)
    this.clockBox = {
      minX: 43.9,
      maxX: 49.1,
      minZ: -7.0,
      maxZ: 7.0,
      deckY: 5.90,
      plungerY: 7.70,
    };

    // Pre-allocated scratch objects (ZERO per-frame GC)
    this._horizResult = { x: 0, z: 0, collided: false };
    this._climbResult = {
      canClimb: false,
      kind: 'ladder',
      normalX: 0,
      normalZ: 1,
      topY: 0,
      baseY: 0,
      attachX: 0,
      attachZ: 0,
    };
    this._jumpPadResult = { vy: 14.5, padX: 0, padZ: 0 };
    this._segDir = new THREE.Vector3();
    this._ray = new THREE.Ray();
    this._hitPt = new THREE.Vector3();
  }

  async load(gltfLoader, onStatus = () => {}) {
    if (this.loaded) return;
    onStatus('正在并行加载 10 份国际象棋高精度 GLB 资产…');

    const keys = Object.keys(GLB_PATHS);
    const gltfs = await Promise.all(
      keys.map((k) => gltfLoader.loadAsync(GLB_PATHS[k]))
    );
    const assets = {};
    keys.forEach((k, i) => {
      assets[k] = gltfs[i].scene;
    });

    this._buildSkyAndCourtyard();
    this._placeBoard(assets.board);
    this._place32Pieces(assets);
    this._placeLadders(assets.ladder);
    this._placeJumpPads(assets.jumpPad);
    this._placeChessClock(assets.clock);
    this._buildCombatTargets();

    this.loaded = true;
  }

  _buildSkyAndCourtyard() {
    // Classical sunlit grand courtyard sky dome
    const skyTex = createSkyDomeTexture();
    const skyMat = new THREE.MeshBasicMaterial({
      map: skyTex,
      side: THREE.BackSide,
      depthWrite: false,
      fog: false,
    });
    const skyDome = new THREE.Mesh(new THREE.SphereGeometry(420, 32, 20), skyMat);
    skyDome.name = 'CHESS_SkyDome';
    this.root.add(skyDome);

    // Monumental museum courtyard floor at Y = -1.80 m
    const floorTex = createCourtyardFloorTexture();
    const floorMat = new THREE.MeshStandardMaterial({
      map: floorTex,
      roughness: 0.84,
      metalness: 0.14,
    });
    const floor = new THREE.Mesh(new THREE.PlaneGeometry(340, 340), floorMat);
    floor.rotation.x = -Math.PI / 2;
    floor.position.set(0, -1.805, 0);
    floor.receiveShadow = true;
    floor.name = 'CHESS_CourtyardFloor';
    this.root.add(floor);
  }

  _placeBoard(boardScene) {
    boardScene.traverse((obj) => {
      if (obj.isMesh) {
        obj.castShadow = true;
        obj.receiveShadow = true;
      }
    });
    boardScene.position.set(0, 0, 0);
    this.root.add(boardScene);
  }

  _place32Pieces(assets) {
    const blackBodyMat = new THREE.MeshStandardMaterial({
      name: 'CHESS_Black_Obsidian',
      color: 0x1c2028,
      roughness: 0.24,
      metalness: 0.22,
    });
    const blackTrimMat = new THREE.MeshStandardMaterial({
      name: 'CHESS_Black_Bronze',
      color: 0xc89b54,
      roughness: 0.34,
      metalness: 0.86,
    });

    const addPiece = (type, side, col, rank) => {
      const { x, z } = squareCenter(col, rank);
      const isBlack = side === 'black';
      const mesh = clonePieceMesh(assets[type], isBlack, blackBodyMat, blackTrimMat);
      mesh.position.set(x, 0, z);
      if (type === 'knight') {
        // Knight GLB faces +X: +PI/2 turns +X -> -Z (White facing Black), -PI/2 turns +X -> +Z (Black facing White)
        mesh.rotation.y = isBlack ? -Math.PI / 2 : Math.PI / 2;
      }
      mesh.name = `CHESS_${side}_${type}_${col}_${rank}`;
      this.root.add(mesh);

      const profile = PIECE_PROFILES[type];
      this.pieces.push({
        type,
        side,
        x,
        z,
        maxR: profile.maxR,
        maxRSq: profile.maxR * profile.maxR,
        height: profile.height,
        tiers: profile.tiers,
      });
    };

    // White Side: Rank 1 (z=+28) back rank, Rank 2 (z=+20) pawns
    for (let col = 0; col < 8; col++) {
      addPiece(BACK_RANK[col], 'white', col, 0);
      addPiece('pawn', 'white', col, 1);
    }
    // Black Side: Rank 8 (z=-28) back rank, Rank 7 (z=-20) pawns
    for (let col = 0; col < 8; col++) {
      addPiece(BACK_RANK[col], 'black', col, 7);
      addPiece('pawn', 'black', col, 6);
    }
  }

  _placeLadders(ladderTemplate) {
    // 8 Brass & Walnut Ladders leaned at ~10 deg against key Rooks, Queens, and Kings (lower + upper tiers up to 10.1m summit!)
    const LEAN_RAD = (10 * Math.PI) / 180;
    const specs = [
      // 1. White Rook a1 (0 -> 5.15 m roof)
      { x: -28, z: 28 - 2.32, baseY: 0, topY: 5.15, dirZ: -1, scaleY: 0.94 },
      // 2. Black Rook a8 (0 -> 5.15 m roof)
      { x: -28, z: -28 + 2.32, baseY: 0, topY: 5.15, dirZ: 1, scaleY: 0.94 },
      // 3. White Queen d1 lower (0 -> 4.20 m balcony)
      { x: -4, z: 28 - 2.55, baseY: 0, topY: 4.20, dirZ: -1, scaleY: 0.78 },
      // 4. White Queen d1 upper (4.20 -> 9.60 m crown, offset to west side of balcony)
      { x: -4 - 1.55, z: 28, baseY: 4.20, topY: 9.60, dirX: -1, scaleY: 0.98 },
      // 5. White King e1 lower (0 -> 4.30 m balcony)
      { x: 4, z: 28 - 2.72, baseY: 0, topY: 4.30, dirZ: -1, scaleY: 0.80 },
      // 6. White King e1 upper (4.30 -> 10.10 m summit!)
      { x: 4 + 1.72, z: 28, baseY: 4.30, topY: 10.10, dirX: 1, scaleY: 1.05 },
      // 7. Black King e8 lower (0 -> 4.30 m balcony)
      { x: 4, z: -28 + 2.72, baseY: 0, topY: 4.30, dirZ: 1, scaleY: 0.80 },
      // 8. Black King e8 upper (4.30 -> 10.10 m summit!)
      { x: 4 + 1.72, z: -28, baseY: 4.30, topY: 10.10, dirX: 1, scaleY: 1.05 },
    ];

    specs.forEach((s, idx) => {
      const mesh = ladderTemplate.clone(true);
      mesh.traverse((obj) => {
        if (obj.isMesh) {
          obj.castShadow = true;
          obj.receiveShadow = true;
        }
      });

      const group = new THREE.Group();
      group.name = `CHESS_Ladder_${idx + 1}`;
      group.position.set(s.x, s.baseY, s.z);

      let normalX = 0;
      let normalZ = 1;
      if (s.dirZ === -1) {
        // Climber approaches from -Z (facing +Z into piece)
        group.rotation.y = Math.PI;
        mesh.rotation.x = LEAN_RAD;
        normalX = 0;
        normalZ = -1;
      } else if (s.dirZ === 1) {
        // Climber approaches from +Z (facing -Z into piece)
        group.rotation.y = 0;
        mesh.rotation.x = LEAN_RAD;
        normalX = 0;
        normalZ = 1;
      } else if (s.dirX === -1) {
        // Climber approaches from -X (facing +X into piece)
        group.rotation.y = -Math.PI / 2;
        mesh.rotation.x = LEAN_RAD;
        normalX = -1;
        normalZ = 0;
      } else if (s.dirX === 1) {
        // Climber approaches from +X (facing -X into piece)
        group.rotation.y = Math.PI / 2;
        mesh.rotation.x = LEAN_RAD;
        normalX = 1;
        normalZ = 0;
      }

      mesh.scale.set(1, s.scaleY, 1);
      group.add(mesh);
      this.root.add(group);

      this.ladders.push({
        x: s.x,
        z: s.z,
        baseY: s.baseY,
        topY: s.topY,
        normalX,
        normalZ,
        attachX: s.x + normalX * 0.42,
        attachZ: s.z + normalZ * 0.42,
        topLandingX: s.x - normalX * 1.15,
        topLandingZ: s.z - normalZ * 1.15,
      });
    });
  }

  _placeJumpPads(padTemplate) {
    // 6 Glowing X Blue Jump Pads in strategic center squares: c4, f4, d5, e5, b3, g6
    const squares = [
      { label: 'c4', col: 2, rank: 3 },
      { label: 'f4', col: 5, rank: 3 },
      { label: 'd5', col: 3, rank: 4 },
      { label: 'e5', col: 4, rank: 4 },
      { label: 'b3', col: 1, rank: 2 },
      { label: 'g6', col: 6, rank: 5 },
    ];

    squares.forEach((sq) => {
      const { x, z } = squareCenter(sq.col, sq.rank);
      const pad = padTemplate.clone(true);
      const glowMats = [];

      pad.traverse((obj) => {
        if (!obj.isMesh) return;
        obj.castShadow = true;
        obj.receiveShadow = true;
        if (obj.material) {
          const matName = obj.material.name || '';
          if (matName.includes('XBlue') || matName.includes('Glow')) {
            const cloned = obj.material.clone();
            cloned.emissive = new THREE.Color(0x1d9bf0);
            cloned.emissiveIntensity = 1.4;
            obj.material = cloned;
            glowMats.push(cloned);
          }
        }
      });

      pad.position.set(x, 0, z);
      pad.name = `CHESS_JumpPad_${sq.label}`;
      this.root.add(pad);

      this.jumpPads.push({
        label: sq.label,
        x,
        z,
        glowMats,
        cooldown: 0,
        pulseTimer: 0,
      });
    });
  }

  _placeChessClock(clockScene) {
    clockScene.traverse((obj) => {
      if (obj.isMesh) {
        obj.castShadow = true;
        obj.receiveShadow = true;
      }
    });
    clockScene.position.set(46.5, -1.80, 0);
    clockScene.rotation.y = -Math.PI / 2;
    this.root.add(clockScene);
  }

  _buildCombatTargets() {
    // 6 Reactive Combat Targets across center battlefield & atop Rook battlements!
    const specs = [
      { label: 'd4 近战', x: -4, y: 0, z: 4, rotY: Math.PI / 2, melee: true },
      { label: 'e4 近战', x: 4, y: 0, z: 4, rotY: Math.PI / 2, melee: true },
      { label: 'c5 靶标', x: -12, y: 0, z: -4, rotY: Math.PI / 2, melee: false },
      { label: 'f5 靶标', x: 12, y: 0, z: -4, rotY: Math.PI / 2, melee: false },
      { label: 'a1 塔顶', x: -28, y: 5.15, z: 28, rotY: -Math.PI / 2, melee: false },
      { label: 'h8 塔顶', x: 28, y: 5.15, z: -28, rotY: Math.PI / 2, melee: false },
    ];

    const standMat = new THREE.MeshStandardMaterial({
      color: 0x26211c,
      roughness: 0.6,
      metalness: 0.72,
    });

    specs.forEach((spec, idx) => {
      const root = new THREE.Group();
      root.name = `ChessTarget_${idx + 1}`;
      root.position.set(spec.x, spec.y, spec.z);
      root.rotation.y = spec.rotY;

      const baseW = spec.melee ? 1.2 : 1.7;
      const baseBeam = new THREE.Mesh(new THREE.BoxGeometry(0.85, 0.12, baseW), standMat);
      baseBeam.position.set(0, 0.06, 0);
      baseBeam.castShadow = true;
      baseBeam.receiveShadow = true;
      root.add(baseBeam);

      const pivot = new THREE.Group();
      pivot.position.set(0, 0.14, 0);
      root.add(pivot);

      const post = new THREE.Mesh(new THREE.BoxGeometry(0.12, 0.42, 0.14), standMat);
      post.position.set(0, 0.21, 0);
      post.castShadow = true;
      pivot.add(post);

      const plateW = spec.melee ? 1.15 : 1.55;
      const plateH = spec.melee ? 1.75 : 2.15;
      const plateD = 0.12;
      const tex = createChessTargetTexture(spec.label, spec.melee);

      const frontMat = new THREE.MeshStandardMaterial({
        map: tex,
        roughness: 0.42,
        metalness: 0.45,
        emissive: new THREE.Color(0x000000),
        emissiveIntensity: 0,
      });
      const sideMat = new THREE.MeshStandardMaterial({
        color: 0x38322c,
        roughness: 0.5,
        metalness: 0.8,
        emissive: new THREE.Color(0x000000),
        emissiveIntensity: 0,
      });

      const plate = new THREE.Mesh(
        new THREE.BoxGeometry(plateD, plateH, plateW),
        [frontMat, frontMat, sideMat, sideMat, sideMat, sideMat]
      );
      plate.position.set(0, 0.36 + plateH * 0.5, 0);
      plate.castShadow = true;
      plate.receiveShadow = true;
      pivot.add(plate);

      const rimMat = new THREE.MeshBasicMaterial({ color: spec.melee ? 0xffd400 : 0x1d9bf0 });
      const topRim = new THREE.Mesh(new THREE.BoxGeometry(plateD + 0.03, 0.06, plateW + 0.04), rimMat);
      topRim.position.set(0, 0.36 + plateH + 0.03, 0);
      pivot.add(topRim);

      this.root.add(root);

      const hitBox = new THREE.Box3();
      root.updateMatrixWorld(true);
      hitBox.setFromObject(plate).expandByScalar(0.22);

      this.targets.push({
        index: idx,
        melee: spec.melee,
        root,
        pivot,
        plate,
        frontMat,
        sideMat,
        rimMat,
        hitBox,
        hit: false,
        fallProgress: 0,
        flashTimer: 0,
      });
    });
  }

  setVisible(visible) {
    this.root.visible = Boolean(visible);
  }

  queryGroundY(x, z, currentY = 0) {
    const ax = Math.abs(x);
    const az = Math.abs(z);
    const maxCoord = ax > az ? ax : az;

    // 1. Base board / border / 3-tier perimeter grand stairs / courtyard floor
    let ground = -1.80;
    if (maxCoord <= 32.0) {
      ground = 0.0;
    } else if (maxCoord <= 38.0) {
      ground = 0.18;
    } else if (maxCoord <= 40.2) {
      ground = -0.60;
    } else if (maxCoord <= 42.4) {
      ground = -1.20;
    } else {
      ground = -1.80;
    }

    // 2. Jump pad tops (Y = 0.48 m)
    for (let i = 0; i < this.jumpPads.length; i++) {
      const pad = this.jumpPads[i];
      if (Math.abs(x - pad.x) <= 1.24 && Math.abs(z - pad.z) <= 1.24) {
        if (0.48 <= currentY + 0.65 && 0.48 > ground) {
          ground = 0.48;
        }
      }
    }

    // 3. Giant Chess Clock deck (Y = 5.90 m world / 7.70 m local) & plungers (Y = 7.70 m world / 9.50 m local)
    const cb = this.clockBox;
    if (x >= cb.minX && x <= cb.maxX && z >= cb.minZ && z <= cb.maxZ) {
      if (cb.deckY <= currentY + 0.65 && cb.deckY > ground) {
        ground = cb.deckY;
      }
      if ((Math.abs(z - 3.2) <= 1.6 || Math.abs(z + 3.2) <= 1.6) && cb.plungerY <= currentY + 0.65 && cb.plungerY > ground) {
        ground = cb.plungerY;
      }
    }

    // 4. Multi-tier cylindrical standable ledges on all 32 Chess Pieces
    for (let i = 0; i < this.pieces.length; i++) {
      const p = this.pieces[i];
      const dx = x - p.x;
      const dz = z - p.z;
      const distSq = dx * dx + dz * dz;
      if (distSq > p.maxRSq) continue;

      const tiers = p.tiers;
      for (let t = 0; t < tiers.length; t++) {
        const tier = tiers[t];
        if (distSq <= tier.r * tier.r && tier.y <= currentY + 0.58 && tier.y > ground) {
          ground = tier.y;
        }
      }
    }

    return ground;
  }

  resolveHorizontalCollision(x, z, y, radius = 0.45) {
    let outX = x;
    let outZ = z;
    let collided = false;

    // 1. Solid piece shafts (push outside shaft below player's current height, allowing standing on ledges above!)
    for (let i = 0; i < this.pieces.length; i++) {
      const p = this.pieces[i];
      if (y >= p.height - 0.12) continue;

      const dx = outX - p.x;
      const dz = outZ - p.z;
      const maxCheck = p.maxR + radius;
      const distSq = dx * dx + dz * dz;
      if (distSq >= maxCheck * maxCheck) continue;

      // Determine active solid shaft radius at waist height (y + 0.42)
      let shaftR = 0;
      const tiers = p.tiers;
      for (let t = 0; t < tiers.length; t++) {
        if (tiers[t].y > y + 0.42) {
          shaftR = tiers[t].shaftR;
          break;
        }
      }
      if (shaftR <= 0) continue;

      const minDist = shaftR + radius;
      if (distSq < minDist * minDist) {
        const dist = Math.sqrt(distSq);
        if (dist > 0.0001) {
          const push = (minDist - dist) / dist;
          outX += dx * push;
          outZ += dz * push;
        } else {
          outZ += minDist;
        }
        collided = true;
      }
    }

    // 2. Giant Chess Clock solid body
    const cb = this.clockBox;
    if (y < cb.deckY - 0.15) {
      const minX = cb.minX - radius;
      const maxX = cb.maxX + radius;
      const minZ = cb.minZ - radius;
      const maxZ = cb.maxZ + radius;
      if (outX > minX && outX < maxX && outZ > minZ && outZ < maxZ) {
        const dL = outX - minX;
        const dR = maxX - outX;
        const dB = outZ - minZ;
        const dF = maxZ - outZ;
        const m = Math.min(dL, dR, dB, dF);
        if (m === dL) outX = minX;
        else if (m === dR) outX = maxX;
        else if (m === dB) outZ = minZ;
        else outZ = maxZ;
        collided = true;
      }
    }

    this._horizResult.x = outX;
    this._horizResult.z = outZ;
    this._horizResult.collided = collided;
    return this._horizResult;
  }

  queryClimbZone(x, y, z) {
    // 1. Check all 8 Brass & Walnut Ladders (within 1.25 m)
    for (let i = 0; i < this.ladders.length; i++) {
      const lad = this.ladders[i];
      if (y < lad.baseY - 0.5 || y > lad.topY + 0.4) continue;
      const dx = x - lad.attachX;
      const dz = z - lad.attachZ;
      if (dx * dx + dz * dz <= 1.25 * 1.25) {
        const r = this._climbResult;
        r.canClimb = true;
        r.kind = 'ladder';
        r.normalX = lad.normalX;
        r.normalZ = lad.normalZ;
        r.topY = lad.topY;
        r.baseY = lad.baseY;
        r.attachX = lad.attachX;
        r.attachZ = lad.attachZ;
        r.topLandingX = lad.topLandingX;
        r.topLandingZ = lad.topLandingZ;
        return r;
      }
    }

    // 2. Check all 32 Chess Piece Tier Ledges (within 0.85 m of rim, ledgeY - y in [0.35, 2.35] m)
    for (let i = 0; i < this.pieces.length; i++) {
      const p = this.pieces[i];
      const dx = x - p.x;
      const dz = z - p.z;
      const outer = p.maxR + 0.85;
      const distSq = dx * dx + dz * dz;
      if (distSq > outer * outer) continue;

      const dist = Math.sqrt(distSq);
      const tiers = p.tiers;
      for (let t = 0; t < tiers.length; t++) {
        const tier = tiers[t];
        const dy = tier.y - y;
        if (dy < 0.35 || dy > 2.35) continue;
        if (dist <= tier.r + 0.85 && dist >= Math.max(0.25, tier.r - 0.95)) {
          const nx = dist > 0.001 ? dx / dist : 0;
          const nz = dist > 0.001 ? dz / dist : 1;
          const landR = Math.max(0.15, tier.r * 0.72);
          const r = this._climbResult;
          r.canClimb = true;
          r.kind = 'ledge';
          r.normalX = nx;
          r.normalZ = nz;
          r.topY = tier.y;
          r.baseY = y;
          r.attachX = p.x + nx * landR;
          r.attachZ = p.z + nz * landR;
          r.topLandingX = r.attachX;
          r.topLandingZ = r.attachZ;
          return r;
        }
      }
    }

    return null;
  }

  queryJumpPad(x, y, z) {
    for (let i = 0; i < this.jumpPads.length; i++) {
      const pad = this.jumpPads[i];
      if (pad.cooldown > 0) continue;
      if (Math.abs(x - pad.x) <= 1.25 && Math.abs(z - pad.z) <= 1.25 && y >= -0.25 && y <= 1.15) {
        pad.cooldown = 0.45;
        pad.pulseTimer = 0.7;
        this._jumpPadResult.vy = 14.5;
        this._jumpPadResult.padX = pad.x;
        this._jumpPadResult.padZ = pad.z;
        return this._jumpPadResult;
      }
    }
    return null;
  }

  checkTargetHit(p0, p1) {
    this._segDir.subVectors(p1, p0);
    const segLen = this._segDir.length();
    if (segLen < 1e-5) return null;
    this._segDir.divideScalar(segLen);
    this._ray.set(p0, this._segDir);

    let closest = null;
    let closestDist = segLen;

    for (let i = 0; i < this.targets.length; i++) {
      const t = this.targets[i];
      if (t.hit) continue;
      const pt = this._ray.intersectBox(t.hitBox, this._hitPt);
      if (pt) {
        const d = p0.distanceTo(pt);
        if (d <= closestDist) {
          closestDist = d;
          closest = { target: t, hitPoint: pt.clone() };
        }
      }
    }

    if (closest) {
      this._markTargetHit(closest.target);
    }
    return closest;
  }

  checkMeleeTargetHit(origin, forwardDir, maxRange = 3.4) {
    let closest = null;
    let closestDist = maxRange;

    for (let i = 0; i < this.targets.length; i++) {
      const t = this.targets[i];
      if (t.hit) continue;
      this._hitPt.copy(origin);
      t.hitBox.clampPoint(this._hitPt, this._hitPt);
      const dx = this._hitPt.x - origin.x;
      const dy = this._hitPt.y - origin.y;
      const dz = this._hitPt.z - origin.z;
      if (Math.abs(dy) > 2.2) continue;
      const horizDist = Math.hypot(dx, dz);
      if (horizDist > closestDist) continue;
      if (horizDist > 0.05) {
        const dot = (dx * forwardDir.x + dz * forwardDir.z) / horizDist;
        if (dot < 0.2) continue;
      }
      closestDist = horizDist;
      closest = {
        target: t,
        hitPoint: new THREE.Vector3(this._hitPt.x, Math.max(origin.y, this._hitPt.y), this._hitPt.z),
      };
    }

    if (closest) {
      this._markTargetHit(closest.target);
    }
    return closest;
  }

  _markTargetHit(target) {
    if (!target || target.hit) return false;
    target.hit = true;
    target.flashTimer = 0.42;
    target.frontMat.emissive.setHex(0xffd400);
    target.frontMat.emissiveIntensity = 1.65;
    target.sideMat.emissive.setHex(0xf4212e);
    target.sideMat.emissiveIntensity = 1.25;
    target.rimMat.color.setHex(0xf4212e);
    this.hitCount += 1;
    return true;
  }

  getTargetStats() {
    return { hits: this.hitCount, total: this.targets.length };
  }

  resetTargets() {
    this.hitCount = 0;
    for (let i = 0; i < this.targets.length; i++) {
      const t = this.targets[i];
      t.hit = false;
      t.fallProgress = 0;
      t.flashTimer = 0;
      t.pivot.rotation.z = 0;
      t.frontMat.emissive.setHex(0x000000);
      t.frontMat.emissiveIntensity = 0;
      t.sideMat.emissive.setHex(0x000000);
      t.sideMat.emissiveIntensity = 0;
      t.rimMat.color.setHex(t.melee ? 0xffd400 : 0x1d9bf0);
      t.root.updateMatrixWorld(true);
      t.hitBox.setFromObject(t.plate).expandByScalar(0.22);
    }
  }

  update(dt, elapsedSec) {
    // Pulse Jump Pads & tick cooldowns
    const idlePulse = 1.15 + 0.45 * Math.sin(elapsedSec * 3.8);
    for (let i = 0; i < this.jumpPads.length; i++) {
      const pad = this.jumpPads[i];
      if (pad.cooldown > 0) pad.cooldown = Math.max(0, pad.cooldown - dt);
      if (pad.pulseTimer > 0) pad.pulseTimer = Math.max(0, pad.pulseTimer - dt);
      const boost = pad.pulseTimer > 0 ? 3.2 * (pad.pulseTimer / 0.7) : 0;
      const intensity = idlePulse + boost;
      for (let m = 0; m < pad.glowMats.length; m++) {
        pad.glowMats[m].emissiveIntensity = intensity;
      }
    }

    // Animate knockdown targets
    for (let i = 0; i < this.targets.length; i++) {
      const t = this.targets[i];
      if (t.hit && t.fallProgress < 1) {
        t.fallProgress = Math.min(1, t.fallProgress + dt * 3.4);
        const eased = 1 - Math.pow(1 - t.fallProgress, 3);
        t.pivot.rotation.z = -eased * (Math.PI * 0.49);
      }
      if (t.flashTimer > 0) {
        t.flashTimer = Math.max(0, t.flashTimer - dt);
        const k = t.flashTimer / 0.42;
        t.frontMat.emissiveIntensity = k * 1.65;
        t.sideMat.emissiveIntensity = k * 1.25;
        if (k < 0.45) {
          t.frontMat.emissive.setHex(0xf4212e);
        }
      }
    }
  }

  dispose() {
    if (this.root.parent) {
      this.root.parent.remove(this.root);
    }
    const geometries = new Set();
    const materials = new Set();
    const textures = new Set();
    this.root.traverse((obj) => {
      if (obj.geometry) geometries.add(obj.geometry);
      if (obj.material) {
        const mats = Array.isArray(obj.material) ? obj.material : [obj.material];
        for (const m of mats) {
          if (!m) continue;
          materials.add(m);
          if (m.map && m.map.isTexture) textures.add(m.map);
        }
      }
    });
    for (const t of textures) t.dispose();
    for (const m of materials) m.dispose();
    for (const g of geometries) g.dispose();
  }
}
