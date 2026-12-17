"""Векторный SVG-курсор macOS для записи (формы, hotspots, слой-оверлей)."""

from __future__ import annotations

import base64
import json

CURSOR_SVGS: dict[str, tuple[str, int, int, float, float]] = {
    "default": (
        '<svg xmlns="http://www.w3.org/2000/svg" width="20" height="28" viewBox="0 0 24 34">'
        '<defs><filter id="s" x="-20%" y="-20%" width="150%" height="150%">'
        '<feDropShadow dx="0" dy="1.2" stdDeviation="1.1" flood-color="#000" flood-opacity="0.38"/>'
        "</filter></defs>"
        '<path d="M3.5 2.5 L3.5 25.5 L9.2 20.0 L13.4 29.2 L16.7 27.7 L12.5 18.6 L19.8 18.6 Z" '
        'fill="#111111" stroke="#ffffff" stroke-width="1.9" stroke-linejoin="round" filter="url(#s)"/>'
        "</svg>",
        20,
        28,
        0.14,
        0.07,
    ),
    "pointer": (
        '<svg xmlns="http://www.w3.org/2000/svg" width="22" height="26" viewBox="0 0 28 32">'
        '<defs><filter id="s" x="-20%" y="-20%" width="150%" height="150%">'
        '<feDropShadow dx="0" dy="1.2" stdDeviation="1.1" flood-color="#000" flood-opacity="0.32"/>'
        "</filter></defs>"
        '<path d="M10.2 2.2 C8.8 2.2 7.8 3.2 7.8 4.6 L7.8 15.6 L5.6 13.3 C4.5 12.2 2.7 12.3 1.8 13.4 '
        "C1.0 14.3 1.1 15.7 2.0 16.6 L8.6 24.4 C9.6 25.6 11.1 26.3 12.7 26.3 L19.2 26.3 "
        "C22.4 26.3 24.8 23.8 24.8 20.5 L24.8 12.8 C24.8 11.4 23.8 10.4 22.5 10.4 "
        "C21.8 10.4 21.1 10.7 20.7 11.2 C20.5 10.0 19.5 9.1 18.2 9.1 "
        "C17.4 9.1 16.7 9.5 16.2 10.1 C15.9 8.9 14.9 8.1 13.6 8.1 "
        'C13.2 8.1 12.8 8.2 12.5 8.3 L12.5 4.6 C12.5 3.2 11.5 2.2 10.2 2.2 Z" '
        'fill="#ffffff" stroke="#111111" stroke-width="1.6" stroke-linejoin="round" filter="url(#s)"/>'
        '<path d="M12.5 10.5 L12.5 16.2 M16.2 10.5 L16.2 16.2 M20.5 11.5 L20.5 16.5" '
        'stroke="#111111" stroke-width="1.3" stroke-linecap="round"/>'
        "</svg>",
        22,
        26,
        0.36,
        0.07,
    ),
    "text": (
        '<svg xmlns="http://www.w3.org/2000/svg" width="14" height="26" viewBox="0 0 16 30">'
        '<path d="M4.5 4.5 C6.2 4.5 7.4 5.2 8 6.4 C8.6 5.2 9.8 4.5 11.5 4.5 '
        "M4.5 25.5 C6.2 25.5 7.4 24.8 8 23.6 C8.6 24.8 9.8 25.5 11.5 25.5 "
        'M8 6.4 L8 23.6 M5.6 15 L10.4 15" '
        'fill="none" stroke="#ffffff" stroke-width="3.6" stroke-linecap="round" stroke-linejoin="round"/>'
        '<path d="M4.5 4.5 C6.2 4.5 7.4 5.2 8 6.4 C8.6 5.2 9.8 4.5 11.5 4.5 '
        "M4.5 25.5 C6.2 25.5 7.4 24.8 8 23.6 C8.6 24.8 9.8 25.5 11.5 25.5 "
        'M8 6.4 L8 23.6 M5.6 15 L10.4 15" '
        'fill="none" stroke="#111111" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round"/>'
        "</svg>",
        14,
        26,
        0.50,
        0.50,
    ),
    "grabbing": (
        '<svg xmlns="http://www.w3.org/2000/svg" width="24" height="24" viewBox="0 0 28 28">'
        '<defs><filter id="s" x="-20%" y="-20%" width="150%" height="150%">'
        '<feDropShadow dx="0" dy="1.2" stdDeviation="1.1" flood-color="#000" flood-opacity="0.32"/>'
        "</filter></defs>"
        '<path d="M7.5 11.5 C6.3 11.5 5.4 12.4 5.4 13.6 L5.4 17.8 C5.4 21.8 8.6 24.8 12.6 24.8 L16.2 24.8 '
        "C20.0 24.8 22.8 21.9 22.8 18.0 L22.8 11.6 C22.8 10.3 21.8 9.3 20.5 9.3 "
        "C19.8 9.3 19.2 9.6 18.8 10.1 C18.5 8.8 17.5 8.0 16.2 8.0 C15.4 8.0 14.7 8.4 14.3 9.0 "
        "C14.0 7.9 13.0 7.2 11.8 7.2 C10.5 7.2 9.5 8.2 9.5 9.5 L9.5 11.8 "
        'C9.0 11.6 8.2 11.5 7.5 11.5 Z" '
        'fill="#ffffff" stroke="#111111" stroke-width="1.6" stroke-linejoin="round" filter="url(#s)"/>'
        "</svg>",
        24,
        24,
        0.50,
        0.50,
    ),
}


def cursor_assets() -> dict[str, dict[str, object]]:
    """Кодирует векторные SVG-формы курсора macOS в data URI."""
    assets: dict[str, dict[str, object]] = {}
    for name, (svg, width, height, hot_x, hot_y) in CURSOR_SVGS.items():
        data = base64.b64encode(svg.encode("utf-8")).decode("ascii")
        assets[name] = {
            "src": f"data:image/svg+xml;base64,{data}",
            "width": width,
            "height": height,
            "hotX": hot_x,
            "hotY": hot_y,
        }
    return assets


CURSOR_LAYER_JS = """
(assets) => {
  const layer = document.createElement('div');
  layer.id = '__demo_cursor';
  Object.assign(layer.style, {
    position: 'fixed',
    left: '0px',
    top: '0px',
    zIndex: '2147483647',
    pointerEvents: 'none',
    transform: 'translate(-1000px, -1000px)',
  });

  const images = {};
  for (const [name, info] of Object.entries(assets)) {
    const img = new Image();
    img.src = info.src;
    Object.assign(img.style, {
      position: 'absolute',
      display: 'none',
      width: info.width + 'px',
      height: info.height + 'px',
      left: -Math.round(info.width * info.hotX) + 'px',
      top: -Math.round(info.height * info.hotY) + 'px',
    });
    images[name] = img;
    layer.append(img);
  }

  const show = (name) => {
    for (const [key, img] of Object.entries(images)) {
      img.style.display = key === name ? 'block' : 'none';
    }
  };
  show('default');

  const mount = () => {
    const root = document.documentElement;
    if (!root) return;
    const z = parseFloat(getComputedStyle(root).zoom) || 1;
    layer.style.zoom = z !== 1 ? String(1 / z) : '1';
    if (!layer.isConnected) root.append(layer);
  };
  mount();
  document.addEventListener('DOMContentLoaded', mount);

  let lastX = -1000;
  let lastY = -1000;
  window.__demoCursor = {
    shape: 'default',
    move(x, y) {
      lastX = x;
      lastY = y;
      mount();
      layer.style.transform = `translate(${Math.round(x)}px, ${Math.round(y)}px)`;
      const el = document.elementFromPoint(x, y);
      let shape = 'default';
      if (el) {
        const css = getComputedStyle(el).cursor;
        if (css === 'pointer') shape = 'pointer';
        else if (css === 'text') shape = 'text';
        else if (css === 'grab' || css === 'grabbing') shape = 'grabbing';
      }
      this.shape = shape;
      show(shape);
    },
    refresh() {
      if (lastX >= 0 && lastY >= 0) this.move(lastX, lastY);
    },
  };

  document.addEventListener(
    'mousemove',
    (event) => window.__demoCursor.move(event.clientX, event.clientY),
    true,
  );
  document.addEventListener(
    'scroll',
    () => window.__demoCursor.refresh(),
    true,
  );
}
"""


def build_cursor_init_script() -> str:
    """Собирает init-script CDP для курсора: вшивает SVG-формы в JS-оверлей."""
    return f"({CURSOR_LAYER_JS})({json.dumps(cursor_assets())});"
