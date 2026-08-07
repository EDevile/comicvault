import { api, exportCoversUrl, qrUrl } from './api.js';
import { t } from './i18n.js';
import { loadContent, refreshLibraryData, saveSettings, state } from './state.js';
import { checkbox, closeModal, el, field, input, openModal, toast } from './ui.js';

const THEMES = ['midnight', 'paper', 'ink', 'krypton', 'gotham', 'sunset', 'manga', 'sepia', 'ocean', 'vintage', 'neon', 'daylight'];

export function openLibraryDialog() {
  const nameInput = input('', { placeholder: 'Mi colección' });
  const pathInput = input('', { placeholder: '/ruta/a/mis/comics' });
  openModal(t('newLibrary'), el('div', {}, [
    field('Nombre', nameInput),
    field('Carpeta raíz', pathInput),
    el('p', { class: 'sub', text: 'Se creará la carpeta oculta .comicvault con la base de datos y las carátulas. Si la carpeta ya contiene una biblioteca, se reutilizará.' }),
  ]), [
    el('button', {
      class: 'button',
      text: t('save'),
      onclick: async () => {
        try {
          await api.createLibrary(nameInput.value.trim(), pathInput.value.trim());
          closeModal();
          document.dispatchEvent(new CustomEvent('reload-libraries', { detail: nameInput.value.trim() }));
          toast('Biblioteca creada e indexada');
        } catch (error) {
          toast(error.message, true);
        }
      },
    }),
    el('button', { class: 'button secondary', text: t('cancel'), onclick: closeModal }),
  ]);
}

export function openSettings() {
  const settings = state.settings;
  const tabs = ['general', 'appearance', 'metadata', 'server', 'shortcuts'];
  const panelHost = el('div');
  const tabBar = el('div', { class: 'tabs' });
  const show = (tab) => {
    [...tabBar.children].forEach((child) => child.classList.toggle('active', child.dataset.tab === tab));
    panelHost.innerHTML = '';
    panelHost.appendChild(PANELS[tab](settings));
  };
  tabs.forEach((tab) => tabBar.appendChild(el('div', {
    class: 'tab', dataset: { tab }, text: t(tab), onclick: () => show(tab),
  })));
  openModal(t('settings'), el('div', {}, [tabBar, panelHost]), [
    el('button', { class: 'button', text: 'Cerrar', onclick: closeModal }),
  ]);
  show('general');
}

const PANELS = {
  general: (settings) => el('div', { class: 'form-grid' }, [
    field(t('language'), el('select', { onchange: (event) => saveSettings({ language: event.target.value }) },
      [['es', 'Español'], ['en', 'English'], ['system', 'Sistema']].map(([value, label]) =>
        el('option', { value, text: label, selected: settings.language === value })))),
    field(t('autoUpdate'), input(settings.auto_update_minutes, { type: 'number', min: 0, onchange: (event) => saveSettings({ auto_update_minutes: Number(event.target.value) }) })),
    field(t('thumbnailCache'), input(settings.thumbnail_cache_path, { placeholder: 'ruta alternativa (SSD)', onchange: (event) => saveSettings({ thumbnail_cache_path: event.target.value }) })),
    field(t('externalReader'), input(settings.external_reader, { placeholder: '/usr/bin/mcomix', onchange: (event) => saveSettings({ external_reader: event.target.value }) })),
    el('div', {}, [
      checkbox('Banner "continuar leyendo"', settings.continue_reading_banner, (value) => saveSettings({ continue_reading_banner: value })),
      checkbox('Ordenación natural (carpetas primero)', settings.natural_sort, (value) => saveSettings({ natural_sort: value })),
    ]),
  ]),

  appearance: (settings) => el('div', {}, [
    el('div', { class: 'form-grid' }, [
      field('Tema', el('select', { onchange: (event) => saveSettings({ theme: event.target.value }) },
        [...THEMES, ...Object.keys(state.themes)].map((theme) => el('option', { value: theme, text: theme, selected: settings.theme === theme })))),
      field('Tamaño de portada', input(settings.grid_size, { type: 'range', min: 120, max: 320, onchange: (event) => saveSettings({ grid_size: Number(event.target.value) }) })),
      field(t('fontScale'), input(settings.font_scale, { type: 'range', min: 0.8, max: 1.6, step: 0.05, onchange: (event) => saveSettings({ font_scale: Number(event.target.value) }) })),
      field('Fondo de la cuadrícula', el('select', { onchange: (event) => saveSettings({ grid_background: event.target.value }) },
        [['solid', 'Sólido'], ['gradient', 'Degradado'], ['cover', 'Portada difuminada']].map(([value, label]) =>
          el('option', { value, text: label, selected: settings.grid_background === value })))),
    ]),
    el('div', { class: 'button-row' }, [
      checkbox('Seguir el tema del sistema', settings.follow_system_theme, (value) => saveSettings({ follow_system_theme: value })),
      checkbox(t('highContrast'), settings.high_contrast, (value) => saveSettings({ high_contrast: value })),
      el('button', { class: 'button secondary', text: t('themeEditor'), onclick: openThemeEditor }),
    ]),
  ]),

  metadata: (settings) => el('div', {}, [
    el('div', { class: 'form-grid' }, [
      field(t('comicVineKey'), input(settings.comicvine_api_key, { onchange: (event) => saveSettings({ comicvine_api_key: event.target.value }) })),
    ]),
    el('div', { class: 'button-row' }, [
      checkbox('Leer ComicInfo.xml al importar', settings.use_comicinfo, (value) => saveSettings({ use_comicinfo: value })),
      checkbox('Escribir ComicInfo.xml al editar (CBZ)', settings.write_comicinfo, (value) => saveSettings({ write_comicinfo: value })),
    ]),
    el('p', { class: 'sub', text: 'La clave de Comic Vine se obtiene gratis en comicvine.gamespot.com/api. MangaDex no requiere clave.' }),
  ]),

  server: () => {
    const box = el('div', {});
    api.serverInfo().then((info) => {
      box.innerHTML = '';
      box.append(
        el('p', { text: `Servidor: ${info.address}` }),
        el('p', { text: `Interfaz web: ${info.webui}` }),
        el('p', { text: `API: ${info.api}` }),
        el('p', { class: 'sub', text: 'Escanea el código QR desde la app móvil para vincular el dispositivo.' }),
        el('img', { src: qrUrl(), width: 220, alt: 'QR' }),
        el('p', { class: 'sub', text: 'Modo headless: comicvault serve --headless --host 0.0.0.0 --port 8080' }),
      );
    });
    return box;
  },

  shortcuts: (settings) => {
    const grid = el('div', { class: 'form-grid' });
    Object.entries(settings.shortcuts).forEach(([action, key]) => {
      grid.appendChild(field(action, input(key, {
        onkeydown: (event) => {
          event.preventDefault();
          event.target.value = event.key;
          saveSettings({ shortcuts: { [action]: event.key } });
        },
      })));
    });
    return el('div', {}, [el('p', { class: 'sub', text: 'Pulsa una tecla sobre cada campo para reasignarla.' }), grid]);
  },
};

export function openThemeEditor() {
  const base = { '--bg': '#14161c', '--bg-alt': '#1b1e26', '--panel': '#20242e', '--border': '#2c313d', '--text': '#e6e8ee', '--text-dim': '#9aa2b1', '--accent': '#4f8cff', '--accent-text': '#ffffff' };
  const nameInput = input('mi-tema');
  const variables = { ...base, ...(state.themes[state.settings.theme] || {}) };
  const grid = el('div', { class: 'form-grid' });
  Object.entries(variables).forEach(([key, value]) => {
    grid.appendChild(field(key, input(value, { type: 'color', oninput: (event) => { variables[key] = event.target.value; } })));
  });
  openModal(t('themeEditor'), el('div', {}, [field('Nombre', nameInput), grid]), [
    el('button', {
      class: 'button',
      text: t('save'),
      onclick: async () => {
        state.themes = await api.saveTheme(nameInput.value, variables);
        await saveSettings({ theme: nameInput.value });
        closeModal();
        toast('Tema guardado');
      },
    }),
    el('button', { class: 'button secondary', text: t('cancel'), onclick: closeModal }),
  ]);
}

export function openFiltersDialog() {
  const current = { ...state.filters };
  const fields = [
    ['publisher', 'Editorial', 'contains'], ['series', 'Serie', 'contains'], ['writer', 'Guion', 'contains'],
    ['genre', 'Género', 'contains'], ['year', 'Año (>=)', 'gte'], ['rating', 'Puntuación (>=)', 'gte'],
    ['type', 'Tipo', 'eq'], ['language', 'Idioma', 'eq'], ['age_rating', 'Edad', 'eq'],
  ];
  const grid = el('div', { class: 'form-grid' });
  fields.forEach(([key, label, op]) => {
    const existing = current[key];
    grid.appendChild(field(label, input(existing ? (existing.value ?? existing) : '', {
      oninput: (event) => {
        if (event.target.value === '') delete current[key];
        else current[key] = { op, value: event.target.value };
      },
    })));
  });
  const readSelect = el('select', {
    onchange: (event) => {
      if (event.target.value === '') delete current.read;
      else current.read = Number(event.target.value);
    },
  }, [['', 'Cualquiera'], ['1', 'Leídos'], ['0', 'No leídos']].map(([value, label]) => el('option', { value, text: label })));

  openModal(t('advancedFilters'), el('div', {}, [grid, field('Estado de lectura', readSelect)]), [
    el('button', {
      class: 'button',
      text: t('apply'),
      onclick: () => { state.filters = current; closeModal(); loadContent(); },
    }),
    el('button', {
      class: 'button secondary',
      text: t('saveFilter'),
      onclick: async () => {
        const name = prompt('Nombre de la lista inteligente');
        if (!name) return;
        await api.saveFilter(state.library, name, current);
        state.filters = current;
        await refreshLibraryData();
        document.dispatchEvent(new CustomEvent('sidebar-refresh'));
        closeModal();
        loadContent();
      },
    }),
    el('button', {
      class: 'button secondary',
      text: 'Limpiar',
      onclick: () => { state.filters = {}; closeModal(); loadContent(); },
    }),
  ]);
}

export function openTools() {
  const output = el('div', { class: 'sub' });
  const importInput = el('input', { type: 'file', accept: '.cvpack,.zip' });
  const uploadInput = el('input', { type: 'file', multiple: true });
  openModal(t('tools'), el('div', {}, [
    el('div', { class: 'button-row' }, [
      el('button', {
        class: 'button secondary',
        text: t('duplicates'),
        onclick: async () => {
          const groups = await api.duplicates(state.library);
          output.innerHTML = groups.length
            ? groups.map((group) => `<p><strong>${group.key}</strong>: ${group.comics.map((comic) => comic.path).join('<br>')}</p>`).join('')
            : 'No se han detectado duplicados.';
        },
      }),
      el('button', {
        class: 'button secondary',
        text: t('missing'),
        onclick: async () => {
          const report = await api.missing(state.library);
          output.innerHTML = report.length
            ? report.map((entry) => `<p><strong>${entry.series}</strong> (${entry.have} de ${entry.first}–${entry.last}): faltan ${entry.missing.join(', ')}</p>`).join('')
            : 'No faltan números en las series detectadas.';
        },
      }),
      el('a', { class: 'button secondary', href: exportCoversUrl(state.library), text: t('exportCovers') }),
      el('button', { class: 'button secondary', text: t('importCovers'), onclick: () => importInput.click() }),
      el('button', { class: 'button secondary', text: 'Importar cómics…', onclick: () => uploadInput.click() }),
    ]),
    output,
  ]), [el('button', { class: 'button', text: 'Cerrar', onclick: closeModal })]);

  importInput.onchange = async () => {
    const form = new FormData();
    form.append('file', importInput.files[0]);
    const response = await fetch(`/api/libraries/${encodeURIComponent(state.library)}/covers/import`, { method: 'POST', body: form });
    const payload = await response.json();
    toast(`${payload.imported} carátulas importadas`);
    loadContent();
  };
  uploadInput.onchange = async () => {
    await api.uploadComics(state.library, state.view.folder || '', uploadInput.files);
    toast('Cómics importados en la biblioteca');
    await refreshLibraryData();
    document.dispatchEvent(new CustomEvent('sidebar-refresh'));
    loadContent();
  };
}
