function element(tag, text) {
  const node = document.createElement(tag);
  if (text !== undefined) node.textContent = text;
  return node;
}

function selector(labels, description, onChange) {
  const select = element('select');
  select.setAttribute('aria-label', description);
  labels.forEach((text, i) => select.add(new Option(text, i)));
  select.addEventListener('change', () => onChange(select.selectedIndex));
  return select;
}

function drawChannel(canvas, image, channel) {
  if (!image?.width || !image?.height) return false;
  const scale = Math.min(128 / image.width, 128 / image.height, 1);
  canvas.width = Math.max(1, Math.round(image.width * scale));
  canvas.height = Math.max(1, Math.round(image.height * scale));
  const ctx = canvas.getContext('2d', { willReadFrequently: true });
  try {
    if (image.data) {
      // Uncompressed RGBA8 DataTexture. Sample only at thumbnail resolution.
      if (!(image.data instanceof Uint8Array) || image.data.length !== image.width * image.height * 4) return false;
      const pixels = ctx.createImageData(canvas.width, canvas.height);
      for (let y = 0; y < canvas.height; y++) {
        const row = Math.floor(y * image.height / canvas.height) * image.width;
        for (let x = 0; x < canvas.width; x++) {
          const offset = 4 * (row + Math.floor(x * image.width / canvas.width));
          pixels.data.set(image.data.subarray(offset, offset + 4), 4 * (y * canvas.width + x));
        }
      }
      ctx.putImageData(pixels, 0, 0);
    } else {
      ctx.drawImage(image, 0, 0, canvas.width, canvas.height);
    }
    if (channel.length === 1) {
      const frame = ctx.getImageData(0, 0, canvas.width, canvas.height);
      const component = 'RGBA'.indexOf(channel);
      for (let i = 0; i < frame.data.length; i += 4) {
        const value = frame.data[i + component];
        frame.data[i] = frame.data[i + 1] = frame.data[i + 2] = value;
        frame.data[i + 3] = 255;
      }
      ctx.putImageData(frame, 0, 0);
    }
    return true;
  } catch {
    return false;
  }
}

function textureView(maps) {
  const box = element('div');
  if (!maps.length) {
    box.textContent = '纯参数材质 · 无贴图';
    return box;
  }
  const detail = element('div');
  function show(index) {
    const { label, channel, texture, image } = maps[index];
    const source = texture.source.data;
    const canvas = element('canvas');
    const preview = drawChannel(canvas, source, channel) ? canvas : element('span', '此图像格式无法预览');
    const size = source?.width && source?.height ? `${source.width} × ${source.height}` : '尺寸未知';
    const space = texture.colorSpace || '非颜色数据';
    detail.replaceChildren(
      element('p', `图像 #${image.number} · ${size} · UV${texture.channel ?? 0} · ${space}`),
      preview, element('p', `图像用途　${image.uses.join('，')}`)
    );
    canvas.setAttribute('aria-label', label + '通道预览');
  }
  box.append(selector(maps.map(m => `${m.label} · ${m.channel}`), '贴图槽位', show), detail);
  show(0);
  return box;
}

export function setMaterialInspector(panel, audit, clearHighlight) {
  const body = panel.querySelector('.surface-body');
  panel.ontoggle = null;
  body.replaceChildren();
  panel.hidden = !audit?.surfaces?.materials.length;
  if (panel.hidden) return;
  const { materials } = audit.surfaces;
  let selected = 0;
  function show() {
    if (!panel.open) return;
    clearHighlight?.();
    const restoreFocus = body.firstChild && document.activeElement === body.firstChild;
    const { material, users, maps } = materials[selected];
    const parameters = [];
    if (material.color) parameters.push('基础色 #' + material.color.getHexString());
    for (const [key, label] of Object.entries({
      roughness: '粗糙度', metalness: '金属度', ior: '折射率', transmission: '透射',
      thickness: '厚度', clearcoat: '清漆', opacity: '不透明度',
    })) {
      if (Number.isFinite(material[key])) parameters.push(label + ' ' + Number(material[key].toFixed(3)));
    }
    const uses = element('details');
    uses.append(element('summary', `使用部件（${users.size}）`));
    const list = element('ul');
    uses.addEventListener('toggle', () => {
      if (uses.open && !list.childElementCount) {
        for (const obj of users) list.append(element('li', obj.userData?.name || obj.name || obj.type));
      }
    });
    uses.append(list);
    const info = element('div');
    info.className = 'surface-sample';
    const sample = element('canvas');
    if (audit.drawMaterialSample(material, sample)) info.append(sample);
    info.append(element('p', parameters.join(' · ')));
    body.replaceChildren(
      selector(materials.map(m => m.name), '检视材质', i => { selected = i; show(); }),
      info, textureView(maps), uses
    );
    body.firstChild.selectedIndex = selected;
    if (restoreFocus) body.firstChild.focus();
  }
  panel.ontoggle = show;
  show();
}
