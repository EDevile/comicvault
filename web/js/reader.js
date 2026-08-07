import { api, pageUrl } from './api.js';
import { t } from './i18n.js';
import { loadContent, saveSettings, state } from './state.js';
import { closeModal, el, openModal, toast } from './ui.js';

const reader = {
  comic: null,
  page: 1,
  panels: [],
  panelIndex: 0,
  rotation: 0,
  magnifier: false,
  open: false,
};

function options() {
  return state.settings.reader;
}

function imageParams(extra = {}) {
  const settings = options();
  const params = {
    interpolation: settings.interpolation,
    brightness: settings.brightness || undefined,
    contrast: settings.contrast || undefined,
    gamma: settings.gamma !== 1 ? settings.gamma : undefined,
    grayscale: settings.grayscale || undefined,
    invert: settings.invert || undefined,
    sharpen: settings.sharpen || undefined,
    auto_filter: settings.auto_filter || undefined,
    crop: settings.auto_crop || undefined,
    ...extra,
  };
  return Object.fromEntries(Object.entries(params).filter(([, value]) => value !== undefined && value !== false));
}

function setOption(key, value) {
  saveSettings({ reader: { [key]: value } }).then(render);
}

export async function openReader(comic) {
  reader.comic = await api.comic(state.library, comic.id);
  reader.page = Math.max(1, reader.comic.current_page || 1);
  reader.panelIndex = 0;
  reader.open = true;
  await api.openComic(state.library, comic.id);
  document.getElementById('reader').classList.remove('hidden');
  render();
  if (options().continuous_scroll) {
    const { scroll } = await api.scroll(state.library, comic.id);
    if (scroll) {
      const stage = document.querySelector('.reader-stage');
      setTimeout(() => { stage.scrollTop = scroll * stage.scrollHeight; }, 250);
    }
  }
}

export function closeReader() {
  reader.open = false;
  document.getElementById('reader').classList.add('hidden');
  document.getElementById('reader').innerHTML = '';
  loadContent();
}

export function isReaderOpen() {
  return reader.open;
}

async function syncProgress(extra = {}) {
  if (!reader.comic) return;
  const updated = await api.progress(state.library, reader.comic.id, { page: reader.page, ...extra });
  reader.comic = updated;
}

export function nextPage() {
  const settings = options();
  if (settings.panel_mode && reader.panels.length) {
    if (reader.panelIndex < reader.panels.length - 1) {
      reader.panelIndex += 1;
      return render();
    }
    reader.panelIndex = 0;
  }
  const step = settings.double_page ? 2 : 1;
  if (reader.page + step > reader.comic.num_pages) {
    reader.page = reader.comic.num_pages;
    syncProgress({ read: true });
    toast('Fin del cómic');
    return render();
  }
  reader.page += step;
  syncProgress();
  return render();
}

export function previousPage() {
  const settings = options();
  if (settings.panel_mode && reader.panelIndex > 0) {
    reader.panelIndex -= 1;
    return render();
  }
  const step = settings.double_page ? 2 : 1;
  reader.page = Math.max(1, reader.page - step);
  reader.panelIndex = 0;
  syncProgress();
  return render();
}

export function goToPage(page) {
  reader.page = Math.min(Math.max(1, page), reader.comic.num_pages);
  reader.panelIndex = 0;
  syncProgress();
  render();
}

function toolbar() {
  const settings = options();
  const toggle = (key, label, title) => el('button', {
    class: `icon-button${settings[key] ? ' active' : ''}`,
    text: label,
    title,
    onclick: () => setOption(key, !settings[key]),
  });
  const fitSelect = el('select', {
    class: 'control',
    onchange: (event) => setOption('fit_mode', event.target.value),
  }, [
    ['width', 'Ajustar ancho'], ['height', 'Ajustar alto'], ['page', 'Página completa'], ['original', 'Tamaño original'],
  ].map(([value, label]) => el('option', { value, text: label, selected: settings.fit_mode === value })));

  return el('div', { class: 'reader-bar' }, [
    el('button', { class: 'icon-button', text: '←', title: 'Cerrar', onclick: closeReader }),
    el('strong', { text: reader.comic.title || reader.comic.file_name }),
    fitSelect,
    toggle('double_page', '⧉', t('doublePage')),
    toggle('continuous_scroll', '↕', t('continuousScroll')),
    toggle('manga_mode', '⇄', t('mangaMode')),
    toggle('panel_mode', '▣', t('panelMode')),
    toggle('auto_crop', '⤢', t('autoCrop')),
    el('button', { class: 'icon-button', text: '⟳', title: 'Rotar', onclick: () => { reader.rotation = (reader.rotation + 90) % 360; render(); } }),
    el('button', { class: 'icon-button', text: '🎚', title: t('filters'), onclick: openFilters }),
    el('button', { class: `icon-button${reader.magnifier ? ' active' : ''}`, text: '🔍', title: t('magnifier'), onclick: () => { reader.magnifier = !reader.magnifier; render(); } }),
    el('button', { class: 'icon-button', text: '⤓', title: t('savePage'), onclick: savePage }),
    el('button', { class: 'icon-button', text: '🔖', title: t('bookmarks'), onclick: toggleBookmark }),
    el('button', { class: 'icon-button', text: '📖', title: 'Diccionario', onclick: openDictionary }),
    el('button', { class: 'icon-button', text: '⋯', title: t('goTo'), onclick: openGoTo }),
    el('span', { class: 'spacer' }),
    el('span', { text: `${t('page')} ${reader.page}/${reader.comic.num_pages}` }),
    el('button', { class: 'icon-button', text: '⛶', title: 'Pantalla completa', onclick: () => (document.fullscreenElement ? document.exitFullscreen() : document.documentElement.requestFullscreen()) }),
  ]);
}

function pageImage(page, extra = {}) {
  const image = el('img', {
    src: pageUrl(state.library, reader.comic.id, page, imageParams(extra)),
    alt: `${t('page')} ${page}`,
    loading: 'lazy',
  });
  if (reader.rotation) image.style.transform = `rotate(${reader.rotation}deg)`;
  return image;
}

async function loadPanels() {
  try {
    const payload = await api.panels(state.library, reader.comic.id, reader.page);
    reader.panels = payload.panels;
  } catch (error) {
    reader.panels = [];
  }
  render();
}

function stageContent() {
  const settings = options();
  if (settings.continuous_scroll) {
    const pages = Array.from({ length: reader.comic.num_pages }, (_, index) => index + 1);
    return el('div', { class: 'continuous' }, pages.map((page) => pageImage(page, { width: 1400 })));
  }
  if (settings.panel_mode) {
    if (!reader.panels.length) { loadPanels(); return el('div', { class: 'empty', text: 'Detectando viñetas…' }); }
    return pageImage(reader.page, { panel: reader.panelIndex });
  }
  if (settings.double_page && reader.page < reader.comic.num_pages) {
    return el('div', { class: `spread${settings.manga_mode ? ' rtl' : ''}` }, [
      pageImage(reader.page), pageImage(reader.page + 1),
    ]);
  }
  return pageImage(reader.page);
}

function render() {
  if (!reader.open) return;
  const settings = options();
  const host = document.getElementById('reader');
  host.innerHTML = '';
  const stage = el('div', { class: `reader-stage fit-${settings.fit_mode}${settings.continuous_scroll ? '' : ' paged'}` }, [stageContent()]);

  stage.addEventListener('click', (event) => {
    if (settings.continuous_scroll) return;
    const goForward = event.clientX > stage.clientWidth / 2;
    const forward = settings.manga_mode ? !goForward : goForward;
    if (forward) nextPage(); else previousPage();
  });
  stage.addEventListener('scroll', debounceScroll(() => {
    if (!settings.continuous_scroll) return;
    const ratio = stage.scrollTop / Math.max(1, stage.scrollHeight);
    const page = Math.min(reader.comic.num_pages, Math.max(1, Math.round(ratio * reader.comic.num_pages) + 1));
    reader.page = page;
    api.progress(state.library, reader.comic.id, { page, scroll: ratio });
  }), { passive: true });

  host.append(toolbar(), stage);
  host.appendChild(el('div', {
    class: 'reader-hud',
    text: settings.panel_mode && reader.panels.length
      ? `Viñeta ${reader.panelIndex + 1}/${reader.panels.length} · ${t('page')} ${reader.page}`
      : `${reader.page} / ${reader.comic.num_pages}`,
  }));
  if (reader.magnifier) attachMagnifier(stage);
}

let scrollTimer = null;
function debounceScroll(callback) {
  return () => { clearTimeout(scrollTimer); scrollTimer = setTimeout(callback, 300); };
}

function attachMagnifier(stage) {
  const lens = el('div', { class: 'magnifier hidden' });
  document.body.appendChild(lens);
  const move = (event) => {
    const image = stage.querySelector('img');
    if (!image) return;
    const rect = image.getBoundingClientRect();
    if (event.clientX < rect.left || event.clientX > rect.right || event.clientY < rect.top || event.clientY > rect.bottom) {
      lens.classList.add('hidden');
      return;
    }
    const zoom = 2.5;
    lens.classList.remove('hidden');
    lens.style.left = `${event.clientX - 130}px`;
    lens.style.top = `${event.clientY - 130}px`;
    lens.style.backgroundImage = `url(${image.src})`;
    lens.style.backgroundSize = `${rect.width * zoom}px ${rect.height * zoom}px`;
    lens.style.backgroundPosition = `${-((event.clientX - rect.left) * zoom - 130)}px ${-((event.clientY - rect.top) * zoom - 130)}px`;
  };
  stage.addEventListener('mousemove', move);
  const cleanup = () => { lens.remove(); stage.removeEventListener('mousemove', move); };
  stage.addEventListener('mouseleave', () => lens.classList.add('hidden'));
  document.getElementById('reader').addEventListener('reader-close', cleanup, { once: true });
}

async function savePage() {
  const url = pageUrl(state.library, reader.comic.id, reader.page, imageParams());
  const response = await fetch(url);
  const blob = await response.blob();
  const link = el('a', {
    href: URL.createObjectURL(blob),
    download: `${(reader.comic.file_name || 'comic').replace(/\.[^.]+$/, '')}-p${String(reader.page).padStart(3, '0')}.jpg`,
  });
  document.body.appendChild(link);
  link.click();
  link.remove();
  toast('Página guardada');
}

async function toggleBookmark() {
  const existing = (reader.comic.bookmarks || []).some((bookmark) => bookmark.page === reader.page);
  if (existing) {
    reader.comic = await api.removeBookmark(state.library, reader.comic.id, reader.page);
    toast('Marcador eliminado');
  } else {
    reader.comic = await api.addBookmark(state.library, reader.comic.id, reader.page);
    toast('Marcador añadido');
  }
  render();
}

function openGoTo() {
  const grid = el('div', { class: 'goto-grid' });
  for (let page = 1; page <= reader.comic.num_pages; page += 1) {
    grid.appendChild(el('figure', { onclick: () => { closeModal(); goToPage(page); } }, [
      el('img', { src: pageUrl(state.library, reader.comic.id, page, { width: 160 }), loading: 'lazy' }),
      el('figcaption', { text: String(page) }),
    ]));
  }
  const bookmarks = (reader.comic.bookmarks || []).map((bookmark) => el('button', {
    class: 'button secondary',
    text: `🔖 ${bookmark.page}`,
    onclick: () => { closeModal(); goToPage(bookmark.page); },
  }));
  openModal(t('goTo'), el('div', {}, [
    bookmarks.length ? el('div', { class: 'button-row' }, bookmarks) : null,
    grid,
  ]), [el('button', { class: 'button secondary', text: t('cancel'), onclick: closeModal })]);
}

function openFilters() {
  const settings = options();
  const slider = (key, label, min, max, step) => {
    const value = el('span', { text: String(settings[key] ?? 0) });
    return el('div', { class: 'field' }, [
      el('label', {}, [document.createTextNode(label), value]),
      el('input', {
        type: 'range', min, max, step, value: settings[key] ?? 0,
        oninput: (event) => { value.textContent = event.target.value; },
        onchange: (event) => setOption(key, parseFloat(event.target.value)),
      }),
    ]);
  };
  const check = (key, label) => {
    const box = el('input', { type: 'checkbox', onchange: (event) => setOption(key, event.target.checked) });
    box.checked = !!settings[key];
    return el('label', { class: 'chip' }, [box, label]);
  };
  openModal(t('filters'), el('div', {}, [
    slider('brightness', 'Brillo', -100, 100, 1),
    slider('contrast', 'Contraste', -100, 100, 1),
    slider('gamma', 'Gamma', 0.3, 3, 0.05),
    slider('sharpen', 'Nitidez', 0, 3, 0.1),
    el('div', { class: 'button-row' }, [
      check('grayscale', 'Escala de grises'),
      check('invert', 'Invertir'),
      check('auto_filter', 'Auto filtro'),
    ]),
    el('div', { class: 'field' }, [
      el('label', { text: 'Interpolación' }),
      el('select', { onchange: (event) => setOption('interpolation', event.target.value) },
        ['lanczos', 'bicubic', 'bilinear', 'nearest'].map((value) => el('option', { value, text: value, selected: settings.interpolation === value }))),
    ]),
  ]), [
    el('button', { class: 'button secondary', text: 'Restablecer', onclick: () => { saveSettings({ reader: { brightness: 0, contrast: 0, gamma: 1, sharpen: 0, grayscale: false, invert: false, auto_filter: false } }).then(render); closeModal(); } }),
    el('button', { class: 'button', text: 'Cerrar', onclick: () => { closeModal(); render(); } }),
  ]);
}

function openDictionary() {
  const result = el('div', { class: 'sub' });
  const word = el('input', { class: 'control', placeholder: 'Palabra a traducir/definir' });
  const from = el('select', { class: 'control' }, ['en', 'es', 'fr', 'it', 'de', 'ja'].map((code) => el('option', { value: code, text: code })));
  const lookup = async () => {
    result.textContent = 'Buscando…';
    try {
      const response = await fetch(`https://api.dictionaryapi.dev/api/v2/entries/${from.value}/${encodeURIComponent(word.value)}`);
      const payload = await response.json();
      result.innerHTML = Array.isArray(payload)
        ? payload[0].meanings.map((meaning) => `<p><strong>${meaning.partOfSpeech}</strong>: ${meaning.definitions[0].definition}</p>`).join('')
        : 'Sin resultados (comprueba la conexión)';
    } catch (error) {
      result.textContent = `Sin conexión al diccionario: ${error.message}`;
    }
  };
  openModal('Diccionario', el('div', {}, [
    el('div', { class: 'button-row' }, [from, word, el('button', { class: 'button', text: 'Buscar', onclick: lookup })]),
    result,
  ]), [el('button', { class: 'button secondary', text: 'Cerrar', onclick: closeModal })]);
}

export function handleReaderKey(event, shortcuts) {
  const key = event.key;
  const matches = (name) => shortcuts[name] === key || shortcuts[name] === key.toLowerCase();
  if (matches('closeReader')) { closeReader(); return true; }
  if (matches('nextPage') || key === ' ') { nextPage(); return true; }
  if (matches('previousPage')) { previousPage(); return true; }
  if (matches('firstPage')) { goToPage(1); return true; }
  if (matches('lastPage')) { goToPage(reader.comic.num_pages); return true; }
  if (matches('toggleDoublePage')) { setOption('double_page', !options().double_page); return true; }
  if (matches('toggleContinuousScroll')) { setOption('continuous_scroll', !options().continuous_scroll); return true; }
  if (matches('toggleMangaMode')) { setOption('manga_mode', !options().manga_mode); return true; }
  if (matches('toggleAutoCrop')) { setOption('auto_crop', !options().auto_crop); return true; }
  if (matches('togglePanelMode')) { reader.panels = []; setOption('panel_mode', !options().panel_mode); return true; }
  if (matches('openGoTo')) { openGoTo(); return true; }
  if (matches('addBookmark')) { toggleBookmark(); return true; }
  if (matches('savePage')) { savePage(); return true; }
  if (matches('toggleMagnifier')) { reader.magnifier = !reader.magnifier; render(); return true; }
  if (matches('toggleFullscreen')) {
    if (document.fullscreenElement) document.exitFullscreen(); else document.documentElement.requestFullscreen();
    return true;
  }
  return false;
}
