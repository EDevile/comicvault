import { coverUrl, pageUrl } from './api.js';
import { t } from './i18n.js';
import { loadContent, notify, state } from './state.js';
import { el } from './ui.js';

let previewTimer = null;
let longPressTimer = null;

function comicTitle(comic) {
  if (comic.title && comic.title !== comic.file_name.replace(/\.[^.]+$/, '')) return comic.title;
  if (comic.series) return `${comic.series}${comic.number ? ` #${comic.number}` : ''}`;
  return comic.file_name;
}

function selectComic(comic, event) {
  if (event && (event.ctrlKey || event.metaKey)) {
    if (state.selection.has(comic.id)) state.selection.delete(comic.id);
    else state.selection.add(comic.id);
  } else if (event && event.shiftKey && state.current) {
    const ids = state.comics.map((item) => item.id);
    const from = ids.indexOf(state.current.id);
    const to = ids.indexOf(comic.id);
    ids.slice(Math.min(from, to), Math.max(from, to) + 1).forEach((id) => state.selection.add(id));
  } else {
    state.selection = new Set([comic.id]);
  }
  state.current = comic;
  document.dispatchEvent(new CustomEvent('show-details', { detail: comic }));
  notify();
}

function openReader(comic) {
  document.dispatchEvent(new CustomEvent('open-reader', { detail: comic }));
}

function attachPreview(node, comic) {
  const show = (event) => {
    const host = document.getElementById('preview');
    host.innerHTML = '';
    host.appendChild(el('div', {}, [
      el('strong', { text: comicTitle(comic) }),
      el('div', { class: 'sub', text: `${comic.num_pages} ${t('page')}s · ${comic.publisher || ''}` }),
      el('div', { class: 'pages' }, [1, 2, 3]
        .filter((page) => page <= comic.num_pages)
        .map((page) => el('img', { src: pageUrl(state.library, comic.id, page, { width: 180 }), loading: 'lazy' }))),
      comic.synopsis ? el('p', { class: 'sub', text: comic.synopsis.slice(0, 220) }) : null,
    ]));
    host.style.left = `${Math.min(event.clientX + 16, window.innerWidth - 340)}px`;
    host.style.top = `${Math.min(event.clientY + 16, window.innerHeight - 320)}px`;
    host.classList.remove('hidden');
  };
  node.addEventListener('mouseenter', (event) => {
    clearTimeout(previewTimer);
    previewTimer = setTimeout(() => show(event), 700);
  });
  node.addEventListener('mouseleave', () => {
    clearTimeout(previewTimer);
    document.getElementById('preview').classList.add('hidden');
  });
  node.addEventListener('touchstart', (event) => {
    longPressTimer = setTimeout(() => show(event.touches[0]), 600);
  }, { passive: true });
  node.addEventListener('touchend', () => {
    clearTimeout(longPressTimer);
    document.getElementById('preview').classList.add('hidden');
  });
}

function card(comic) {
  const progress = comic.num_pages ? Math.min(100, (comic.current_page / comic.num_pages) * 100) : 0;
  const node = el('div', {
    class: `card${state.selection.has(comic.id) ? ' selected' : ''}`,
    onclick: (event) => selectComic(comic, event),
    ondblclick: () => openReader(comic),
  }, [
    el('div', { class: 'cover-wrap' }, [
      el('img', { src: coverUrl(state.library, comic.id), loading: 'lazy', alt: comicTitle(comic) }),
      comic.read ? el('span', { class: 'badge read', text: '✓' }) : null,
      comic.favorite ? el('span', { class: 'badge fav', text: '★' }) : null,
      comic.opened && !comic.read ? el('span', { class: 'progress-bar', style: `width:${progress}%` }) : null,
    ]),
    el('div', { class: 'title', text: comicTitle(comic) }),
    el('div', { class: 'sub', text: comic.publisher || comic.series || '' }),
  ]);
  attachPreview(node, comic);
  return node;
}

function gridView(comics) {
  return el('div', { class: 'grid' }, comics.map(card));
}

function detailView(comics) {
  return el('div', { class: 'detail-list' }, comics.map((comic) => el('div', {
    class: `row${state.selection.has(comic.id) ? ' selected' : ''}`,
    onclick: (event) => selectComic(comic, event),
    ondblclick: () => openReader(comic),
  }, [
    el('img', { src: coverUrl(state.library, comic.id), loading: 'lazy' }),
    el('div', {}, [
      el('strong', { text: comicTitle(comic) }),
      el('div', { class: 'sub', text: [comic.publisher, comic.year, comic.writer].filter(Boolean).join(' · ') }),
      el('div', { class: 'sub', text: `${comic.num_pages} páginas · ${comic.read ? 'leído' : comic.opened ? `pág. ${comic.current_page}` : 'no leído'}` }),
      el('p', { class: 'sub', text: (comic.synopsis || '').slice(0, 260) }),
    ]),
  ])));
}

const TABLE_COLUMNS = [
  { key: 'title', label: 'Título', value: comicTitle },
  { key: 'series', label: 'Serie', value: (comic) => comic.series || '' },
  { key: 'number', label: 'Nº', value: (comic) => comic.number || '' },
  { key: 'publisher', label: 'Editorial', value: (comic) => comic.publisher || '' },
  { key: 'year', label: 'Año', value: (comic) => comic.year || '' },
  { key: 'num_pages', label: 'Págs.', value: (comic) => comic.num_pages },
  { key: 'rating', label: 'Puntuación', value: (comic) => '★'.repeat(comic.rating || 0) },
  { key: 'read', label: 'Estado', value: (comic) => (comic.read ? 'Leído' : comic.opened ? `Pág. ${comic.current_page}` : 'No leído') },
  { key: 'tags', label: 'Etiquetas', value: (comic) => (comic.tags || []).join(', ') },
];

let tableSort = { key: 'title', descending: false };

function tableView(comics) {
  const sorted = [...comics].sort((a, b) => {
    const column = TABLE_COLUMNS.find((item) => item.key === tableSort.key);
    const left = column.value(a);
    const right = column.value(b);
    const result = typeof left === 'number' && typeof right === 'number'
      ? left - right
      : String(left).localeCompare(String(right), undefined, { numeric: true });
    return tableSort.descending ? -result : result;
  });
  return el('table', { class: 'table' }, [
    el('thead', {}, el('tr', {}, TABLE_COLUMNS.map((column) => el('th', {
      text: `${column.label}${tableSort.key === column.key ? (tableSort.descending ? ' ▼' : ' ▲') : ''}`,
      onclick: () => {
        tableSort = { key: column.key, descending: tableSort.key === column.key ? !tableSort.descending : false };
        renderContent();
      },
    })))),
    el('tbody', {}, sorted.map((comic) => el('tr', {
      class: state.selection.has(comic.id) ? 'selected' : '',
      onclick: (event) => selectComic(comic, event),
      ondblclick: () => openReader(comic),
    }, TABLE_COLUMNS.map((column) => el('td', { text: String(column.value(comic)) }))))),
  ]);
}

function flowView(comics, mode) {
  const flow = el('div', { class: `flow ${mode}` });
  const caption = el('div', { class: 'flow-caption' });
  comics.forEach((comic, index) => {
    const item = el('div', {
      class: 'flow-item',
      onclick: (event) => { center(index); selectComic(comic, event); },
      ondblclick: () => openReader(comic),
    }, [el('img', { src: coverUrl(state.library, comic.id), loading: 'lazy', alt: comicTitle(comic) })]);
    flow.appendChild(item);
  });
  const center = (index) => {
    [...flow.children].forEach((child, position) => child.classList.toggle('center', position === index));
    const target = flow.children[index];
    if (target) target.scrollIntoView({ behavior: 'smooth', inline: 'center', block: 'nearest' });
    caption.textContent = comics[index] ? comicTitle(comics[index]) : '';
  };
  setTimeout(() => center(0), 30);
  flow.addEventListener('scroll', () => {
    const middle = flow.scrollLeft + flow.clientWidth / 2;
    let best = 0;
    let distance = Infinity;
    [...flow.children].forEach((child, index) => {
      const delta = Math.abs(child.offsetLeft + child.offsetWidth / 2 - middle);
      if (delta < distance) { distance = delta; best = index; }
    });
    [...flow.children].forEach((child, index) => child.classList.toggle('center', index === best));
    caption.textContent = comics[best] ? comicTitle(comics[best]) : '';
  }, { passive: true });
  return el('div', {}, [flow, caption]);
}

function foldersRow() {
  const host = document.getElementById('folders');
  host.innerHTML = '';
  if (!state.folderChildren.length) return;
  host.appendChild(el('div', { class: 'section-title', text: t('folders') }));
  const row = el('div', { class: 'folder-strip' }, state.folderChildren.map((folder) => el('div', {
    class: 'folder-card',
    onclick: () => { state.view = { type: 'folder', folder: folder.path, smartList: '' }; loadContent(); },
  }, [
    folder.cover_comic_id
      ? el('img', { src: coverUrl(state.library, folder.cover_comic_id), style: 'width:100%;border-radius:6px' })
      : el('div', { class: 'folder-icon', text: '📁' }),
    el('div', { text: folder.name }),
    el('div', { class: 'sub', text: `${folder.comic_count} cómics` }),
  ])));
  host.appendChild(row);
}

function continueReadingBanner() {
  const host = document.getElementById('continue-reading');
  host.innerHTML = '';
  if (!state.continueReading.length) { host.classList.add('hidden'); return; }
  host.classList.remove('hidden');
  host.appendChild(el('h2', { text: t('continueReading') }));
  host.appendChild(el('div', { class: 'banner-row' }, state.continueReading.map((comic) => {
    const node = card(comic);
    node.style.minWidth = '140px';
    node.style.maxWidth = '140px';
    node.addEventListener('click', () => openReader(comic));
    return node;
  })));
}

export function renderContent() {
  continueReadingBanner();
  foldersRow();
  const host = document.getElementById('content');
  host.innerHTML = '';
  const comics = state.comics;
  if (!comics.length) {
    host.appendChild(el('div', { class: 'empty', text: t('noComics') }));
    return;
  }
  const mode = state.settings.view_mode || 'grid';
  if (mode === 'detail') host.appendChild(detailView(comics));
  else if (mode === 'table') host.appendChild(tableView(comics));
  else if (['coverflow', 'strip', 'overlapped'].includes(mode)) host.appendChild(flowView(comics, mode));
  else host.appendChild(gridView(comics));
}

export { comicTitle };
