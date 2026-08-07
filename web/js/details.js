import { api, coverUrl, downloadUrl } from './api.js';
import { t } from './i18n.js';
import { can, loadContent, refreshLibraryData, state } from './state.js';
import { checkbox, closeModal, el, field, input, openModal, stars, toast } from './ui.js';
import { comicTitle } from './views.js';

const EDITABLE_FIELDS = [
  ['title', 'Título'], ['series', 'Serie'], ['number', 'Número'], ['issue_count', 'Total números'],
  ['volume', 'Volumen'], ['story_arc', 'Arco argumental'], ['publisher', 'Editorial'],
  ['imprint', 'Sello'], ['year', 'Año'], ['month', 'Mes'], ['writer', 'Guion'],
  ['penciller', 'Dibujo'], ['inker', 'Tinta'], ['colorist', 'Color'], ['letterer', 'Rotulación'],
  ['cover_artist', 'Portada'], ['editor', 'Editor'], ['genre', 'Género'], ['language', 'Idioma'],
  ['format', 'Formato'], ['age_rating', 'Edad'], ['characters', 'Personajes'], ['web', 'Web'],
];

export function renderDetails(comic) {
  const host = document.getElementById('details');
  if (!comic) { host.classList.add('hidden'); return; }
  host.classList.remove('hidden');
  host.innerHTML = '';

  const typeSelect = el('select', {
    onchange: (event) => save({ type: event.target.value }),
  }, ['comic', 'manga', 'webcomic', 'yonkoma', 'cartoon'].map((value) => el('option', {
    value, text: value, selected: comic.type === value,
  })));

  const save = async (values, writeFile = false) => {
    await api.metadata(state.library, [comic.id], values, writeFile);
    Object.assign(comic, values);
    toast('Metadatos guardados');
    loadContent();
    renderDetails(comic);
  };

  host.append(
    el('div', { class: 'button-row' }, [
      el('button', { class: 'button', text: t('openReader'), onclick: () => document.dispatchEvent(new CustomEvent('open-reader', { detail: comic })) }),
      el('button', { class: 'button secondary', text: '✕', onclick: () => host.classList.add('hidden') }),
    ]),
    el('img', { class: 'cover', src: coverUrl(state.library, comic.id), alt: comicTitle(comic) }),
    el('h2', { text: comicTitle(comic) }),
    el('div', { class: 'sub', text: comic.path }),
    el('div', { class: 'button-row' }, [
      stars(comic.rating, (value) => save({ rating: value })),
      checkbox(t('favorite'), comic.favorite, (checked) => save({ favorite: checked ? 1 : 0 })),
      checkbox(t('markRead'), comic.read, (checked) => save({ read: checked ? 1 : 0, current_page: checked ? comic.num_pages : 1 })),
    ]),
    can.edit() ? field('Tipo', typeSelect) : el('div', { class: 'sub', text: `Tipo: ${comic.type}` }),
    tagEditor(comic),
    el('div', { class: 'button-row' }, [
      can.edit() && el('button', { class: 'button secondary', text: 'Editar metadatos', onclick: () => openMetadataEditor([comic]) }),
      can.edit() && el('button', { class: 'button secondary', text: 'Comic Vine', onclick: () => openOnlineSearch(comic) }),
      can.edit() && el('button', { class: 'button secondary', text: 'Portada…', onclick: () => pickCover(comic) }),
      el('a', { class: 'button secondary', href: downloadUrl(state.library, comic.id), text: t('download') }),
    ]),
    el('div', { class: 'field' }, [
      el('label', { text: 'Sinopsis' }),
      el('textarea', { rows: 5, readonly: !can.edit(), onchange: (event) => save({ synopsis: event.target.value }), text: comic.synopsis || '' }),
    ]),
    el('div', { class: 'sub', html: infoTable(comic) }),
    comic.bookmarks && comic.bookmarks.length
      ? el('div', {}, [el('div', { class: 'section-title', text: t('bookmarks') }),
        ...comic.bookmarks.map((bookmark) => el('div', { class: 'chip' }, [
          el('span', { text: `p. ${bookmark.page}` }),
          el('button', { text: '✕', onclick: async () => { await api.removeBookmark(state.library, comic.id, bookmark.page); renderDetails(await api.comic(state.library, comic.id)); } }),
        ]))])
      : null,
  );
}

function infoTable(comic) {
  const rows = [
    ['Serie', comic.series], ['Número', comic.number], ['Editorial', comic.publisher],
    ['Año', comic.year], ['Guion', comic.writer], ['Dibujo', comic.penciller],
    ['Páginas', comic.num_pages], ['Progreso', `${comic.current_page}/${comic.num_pages}`],
    ['Tamaño', comic.size ? `${(comic.size / 1048576).toFixed(1)} MB` : ''],
  ].filter(([, value]) => value !== null && value !== undefined && value !== '');
  return `<table>${rows.map(([key, value]) => `<tr><td style="padding-right:10px;opacity:.7">${key}</td><td>${value}</td></tr>`).join('')}</table>`;
}

function tagEditor(comic) {
  const container = el('div', {});
  (comic.tags || []).forEach((tag) => container.appendChild(el('div', { class: 'chip' }, [
    el('span', { text: tag }),
    el('button', {
      text: '✕',
      onclick: async () => {
        await api.removeTag(state.library, tag, [comic.id]);
        comic.tags = comic.tags.filter((item) => item !== tag);
        await refreshLibraryData();
        document.dispatchEvent(new CustomEvent('sidebar-refresh'));
        renderDetails(comic);
      },
    }),
  ])));
  container.appendChild(el('input', {
    placeholder: '+ etiqueta',
    onkeydown: async (event) => {
      if (event.key !== 'Enter' || !event.target.value.trim()) return;
      const value = event.target.value.trim();
      await api.addTags(state.library, [...(state.selection.size ? state.selection : [comic.id])], [value]);
      comic.tags = [...(comic.tags || []), value];
      event.target.value = '';
      await refreshLibraryData();
      document.dispatchEvent(new CustomEvent('sidebar-refresh'));
      renderDetails(comic);
    },
  }));
  return field(t('tags'), container);
}

function pickCover(comic) {
  const picker = el('input', { type: 'file', accept: 'image/*' });
  picker.onchange = async () => {
    if (!picker.files.length) return;
    await api.uploadCover(state.library, comic.id, picker.files[0]);
    toast('Carátula personalizada guardada');
    loadContent();
  };
  picker.click();
}

export function openMetadataEditor(comics) {
  const isBatch = comics.length > 1;
  const values = {};
  const grid = el('div', { class: 'form-grid' });
  EDITABLE_FIELDS.forEach(([key, label]) => {
    const shared = comics.every((comic) => comic[key] === comics[0][key]) ? comics[0][key] : '';
    const control = input(isBatch ? (shared ?? '') : (comics[0][key] ?? ''), {
      placeholder: isBatch && !shared ? '(valores distintos)' : '',
      oninput: (event) => { values[key] = event.target.value; },
    });
    grid.appendChild(field(label, control));
  });
  const writeFile = { value: !!state.settings.write_comicinfo };
  openModal(isBatch ? `${t('batchEdit')} (${comics.length})` : t('metadata'), el('div', {}, [
    grid,
    checkbox('Escribir ComicInfo.xml dentro del archivo (CBZ)', writeFile.value, (checked) => { writeFile.value = checked; }),
  ]), [
    el('button', {
      class: 'button',
      text: t('save'),
      onclick: async () => {
        const payload = Object.fromEntries(Object.entries(values).filter(([, value]) => value !== ''));
        await api.metadata(state.library, comics.map((comic) => comic.id), payload, writeFile.value);
        closeModal();
        toast('Metadatos actualizados');
        loadContent();
      },
    }),
    el('button', { class: 'button secondary', text: t('cancel'), onclick: closeModal }),
  ]);
}

export function openOnlineSearch(comic) {
  const results = el('div', { class: 'detail-list' });
  const sourceSelect = el('select', { class: 'control' }, [
    el('option', { value: 'comicvine', text: 'Comic Vine' }),
    el('option', { value: 'mangadex', text: 'MangaDex (manga)' }),
  ]);
  const queryInput = input(comic.series || comic.title || comic.file_name, { class: 'control', style: 'flex:1' });
  const search = async () => {
    results.innerHTML = 'Buscando…';
    try {
      const found = await api.metadataSearch(queryInput.value, sourceSelect.value);
      results.innerHTML = '';
      found.forEach((item) => results.appendChild(el('div', { class: 'row' }, [
        item.image ? el('img', { src: item.image, loading: 'lazy' }) : el('div', { style: 'width:78px' }),
        el('div', {}, [
          el('strong', { text: `${item.name || ''} ${item.issue_number ? `#${item.issue_number}` : ''}` }),
          el('div', { class: 'sub', text: [item.volume, item.publisher, item.cover_date].filter(Boolean).join(' · ') }),
          el('p', { class: 'sub', text: (item.description || '').slice(0, 200) }),
          el('button', {
            class: 'button',
            text: 'Aplicar a este cómic',
            onclick: async () => {
              const updated = await api.applyOnlineMetadata(state.library, comic.id, { source: item.source, issue_id: item.id });
              closeModal();
              toast('Metadatos descargados');
              renderDetails(updated);
              loadContent();
            },
          }),
        ]),
      ])));
      if (!found.length) results.textContent = 'Sin resultados';
    } catch (error) {
      results.innerHTML = '';
      results.appendChild(el('div', { class: 'empty', text: error.message }));
    }
  };
  openModal('Buscar metadatos en línea', el('div', {}, [
    el('div', { class: 'button-row' }, [sourceSelect, queryInput, el('button', { class: 'button', text: 'Buscar', onclick: search })]),
    results,
  ]), [el('button', { class: 'button secondary', text: t('cancel'), onclick: closeModal })]);
  search();
}
