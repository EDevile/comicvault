import { api } from './api.js';
import { t } from './i18n.js';
import { can, loadContent, refreshLibraryData, saveSettings, state } from './state.js';
import { el, toast } from './ui.js';

const DEFAULT_ORDER = ['smart', 'folders', 'tags', 'readingLists', 'filters'];

const SMART_LISTS = [
  { id: '', icon: '📚', label: () => t('all') },
  { id: 'favorites', icon: '★', label: () => t('favorites') },
  { id: 'reading', icon: '▶', label: () => t('reading') },
  { id: 'recent', icon: '🕘', label: () => t('recent') },
  { id: 'unread', icon: '○', label: () => t('unread') },
  { id: 'read', icon: '●', label: () => t('read') },
  { id: 'added', icon: '＋', label: () => t('added') },
];

function sidebarConfig() {
  const config = state.settings.sidebar || {};
  return {
    order: config.order && config.order.length ? config.order : DEFAULT_ORDER,
    hidden: config.hidden || [],
    collapsed: config.collapsed || {},
  };
}

function updateSidebar(changes) {
  saveSettings({ sidebar: { ...sidebarConfig(), ...changes } }).then(renderSidebar);
}

function sectionHeader(id, title, extraButtons = []) {
  const config = sidebarConfig();
  const index = config.order.indexOf(id);
  const move = (delta) => {
    const order = [...config.order];
    const target = index + delta;
    if (target < 0 || target >= order.length) return;
    [order[index], order[target]] = [order[target], order[index]];
    updateSidebar({ order });
  };
  return el('div', { class: 'side-title' }, [
    el('span', { text: title }),
    el('span', { class: 'spacer' }),
    ...extraButtons,
    el('button', { class: 'icon-button', title: 'Subir', text: '▲', onclick: () => move(-1) }),
    el('button', { class: 'icon-button', title: 'Bajar', text: '▼', onclick: () => move(1) }),
    el('button', {
      class: 'icon-button', title: 'Ocultar', text: '✕',
      onclick: () => updateSidebar({ hidden: [...config.hidden, id] }),
    }),
  ]);
}

function item(label, { icon = '', count = null, active = false, onclick, oncontextmenu } = {}) {
  return el('div', {
    class: `side-item${active ? ' active' : ''}`,
    onclick,
    oncontextmenu: oncontextmenu && ((event) => { event.preventDefault(); oncontextmenu(event); }),
  }, [
    icon ? el('span', { text: icon }) : null,
    el('span', { text: label }),
    count !== null ? el('span', { class: 'count', text: String(count) }) : null,
  ]);
}

function librariesSection() {
  const section = el('div', { class: 'side-section' }, [
    el('div', { class: 'side-title' }, [
      el('span', { text: t('libraries') }),
      el('span', { class: 'spacer' }),
      can.admin() && el('button', {
        class: 'icon-button', title: t('newLibrary'), text: '＋',
        onclick: () => document.dispatchEvent(new CustomEvent('open-library-dialog')),
      }),
    ]),
  ]);
  state.libraries.forEach((library) => {
    section.appendChild(item(library.name, {
      icon: '🗄',
      count: library.comics ?? 0,
      active: library.name === state.library,
      onclick: () => document.dispatchEvent(new CustomEvent('select-library', { detail: library.name })),
      oncontextmenu: can.admin() && (async () => {
        const action = prompt(`Biblioteca "${library.name}": escribe "renombrar", "borrar" o "actualizar"`);
        if (action === 'renombrar') {
          const newName = prompt('Nuevo nombre', library.name);
          if (newName) { await api.renameLibrary(library.name, newName); document.dispatchEvent(new CustomEvent('reload-libraries')); }
        } else if (action === 'borrar') {
          if (confirm(`¿Eliminar la biblioteca ${library.name}?`)) {
            await api.deleteLibrary(library.name, confirm('¿Borrar también la carpeta de control .comicvault?'));
            document.dispatchEvent(new CustomEvent('reload-libraries'));
          }
        } else if (action === 'actualizar') {
          document.dispatchEvent(new CustomEvent('update-library', { detail: { name: library.name } }));
        }
      }),
    }));
  });
  return section;
}

function smartSection() {
  const section = el('div', { class: 'side-section' }, [sectionHeader('smart', t('smartLists'))]);
  SMART_LISTS.forEach((entry) => {
    section.appendChild(item(entry.label(), {
      icon: entry.icon,
      active: state.view.type === 'smart' && state.view.smartList === entry.id,
      onclick: () => {
        state.view = { type: 'smart', smartList: entry.id, folder: '' };
        loadContent();
      },
    }));
  });
  return section;
}

function folderNode(node, depth = 0) {
  const config = sidebarConfig();
  const isOpen = config.collapsed[node.path] !== true;
  const wrapper = el('div');
  const row = item(node.name, {
    icon: node.children.length ? (isOpen ? '▾' : '▸') : '📁',
    count: node.comic_count,
    active: state.view.type === 'folder' && state.view.folder === node.path,
    onclick: () => {
      state.view = { type: 'folder', folder: node.path, smartList: '' };
      loadContent();
    },
    oncontextmenu: async () => {
      const action = prompt('Carpeta: "actualizar", "leido", "no-leido"');
      if (action === 'actualizar') document.dispatchEvent(new CustomEvent('update-library', { detail: { name: state.library, folder: node.path } }));
      else if (action === 'leido' || action === 'no-leido') {
        await api.markRead(state.library, { folder: node.path, read: action === 'leido' });
        toast('Estado de lectura actualizado');
        loadContent();
      }
    },
  });
  if (node.children.length) {
    row.firstChild.addEventListener('click', (event) => {
      event.stopPropagation();
      updateSidebar({ collapsed: { ...config.collapsed, [node.path]: isOpen } });
    });
  }
  wrapper.appendChild(row);
  if (isOpen && node.children.length) {
    const children = el('div', { class: 'tree-children' });
    node.children.forEach((child) => children.appendChild(folderNode(child, depth + 1)));
    wrapper.appendChild(children);
  }
  return wrapper;
}

function foldersSection() {
  const section = el('div', { class: 'side-section' }, [sectionHeader('folders', t('folders'))]);
  state.folders.forEach((root) => {
    (root.children || []).forEach((child) => section.appendChild(folderNode(child)));
    section.insertBefore(item(root.name, {
      icon: '🏠',
      count: root.comic_count,
      active: state.view.type === 'folder' && state.view.folder === '',
      onclick: () => { state.view = { type: 'folder', folder: '', smartList: '' }; loadContent(); },
    }), section.children[1] || null);
  });
  return section;
}

function tagsSection() {
  const section = el('div', { class: 'side-section' }, [sectionHeader('tags', t('tags'))]);
  state.tags.forEach((tag) => {
    section.appendChild(item(tag.name, {
      icon: '🏷',
      count: tag.count,
      active: state.view.type === 'tag' && state.view.tag === tag.name,
      onclick: () => { state.view = { type: 'tag', tag: tag.name }; loadContent(); },
    }));
  });
  return section;
}

function readingListsSection() {
  const add = el('button', {
    class: 'icon-button', text: '＋', title: t('readingLists'),
    onclick: async () => {
      const name = prompt('Nombre de la lista de lectura');
      if (!name) return;
      await api.createReadingList(state.library, name);
      await refreshLibraryData();
      renderSidebar();
    },
  });
  const section = el('div', { class: 'side-section' }, [sectionHeader('readingLists', t('readingLists'), [add])]);
  state.readingLists.forEach((list) => {
    section.appendChild(item(list.name, {
      icon: '📖',
      count: list.count,
      active: state.view.type === 'readingList' && state.view.readingList === list.id,
      onclick: () => { state.view = { type: 'readingList', readingList: list.id }; loadContent(); },
      oncontextmenu: async () => {
        if (confirm(`¿Eliminar la lista "${list.name}"?`)) {
          await api.deleteReadingList(state.library, list.id);
          await refreshLibraryData();
          renderSidebar();
        }
      },
    }));
  });
  return section;
}

function filtersSection() {
  const section = el('div', { class: 'side-section' }, [sectionHeader('filters', t('savedFilters'))]);
  state.savedFilters.forEach((filter) => {
    section.appendChild(item(filter.name, {
      icon: '⛃',
      onclick: () => { state.filters = filter.query; loadContent(); },
      oncontextmenu: async () => {
        if (confirm(`¿Eliminar el filtro "${filter.name}"?`)) {
          await api.deleteFilter(state.library, filter.id);
          await refreshLibraryData();
          renderSidebar();
        }
      },
    }));
  });
  return section;
}

const BUILDERS = {
  smart: smartSection,
  folders: foldersSection,
  tags: tagsSection,
  readingLists: readingListsSection,
  filters: filtersSection,
};

export function renderSidebar() {
  const host = document.getElementById('sidebar');
  const config = sidebarConfig();
  host.innerHTML = '';
  host.appendChild(librariesSection());
  config.order.forEach((id) => {
    if (config.hidden.includes(id) || !BUILDERS[id]) return;
    host.appendChild(BUILDERS[id]());
  });
  if (config.hidden.length) {
    host.appendChild(el('div', { class: 'side-section' }, [
      el('div', { class: 'side-title', text: 'Secciones ocultas' }),
      ...config.hidden.map((id) => item(id, {
        icon: '👁',
        onclick: () => updateSidebar({ hidden: config.hidden.filter((entry) => entry !== id) }),
      })),
    ]));
  }
}
