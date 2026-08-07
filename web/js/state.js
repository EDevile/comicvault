import { api } from './api.js';
import { setLanguage } from './i18n.js';

export const state = {
  settings: {},
  themes: {},
  libraries: [],
  library: null,
  folders: [],
  view: { type: 'folder', folder: '', smartList: '', tag: null, readingList: null },
  comics: [],
  folderChildren: [],
  continueReading: [],
  selection: new Set(),
  search: '',
  sort: 'natural',
  descending: false,
  filters: {},
  savedFilters: [],
  tags: [],
  readingLists: [],
  current: null,
  authEnabled: false,
  user: null,
  listeners: new Set(),
};

export const can = {
  edit: () => !state.authEnabled || ['admin', 'editor'].includes(state.user?.role),
  admin: () => !state.authEnabled || state.user?.role === 'admin',
};

export function subscribe(listener) {
  state.listeners.add(listener);
  return () => state.listeners.delete(listener);
}

export function notify() {
  state.listeners.forEach((listener) => listener(state));
}

export function applyTheme() {
  const settings = state.settings;
  const theme = settings.theme || 'midnight';
  document.body.dataset.theme = theme;
  document.body.classList.toggle('high-contrast', !!settings.high_contrast);
  document.documentElement.style.setProperty('--font-scale', settings.font_scale || 1);
  document.documentElement.style.setProperty('--grid-size', `${settings.grid_size || 180}px`);
  const custom = state.themes[theme];
  const style = document.getElementById('custom-theme') || Object.assign(document.createElement('style'), { id: 'custom-theme' });
  style.textContent = custom
    ? `body[data-theme="${theme}"]{${Object.entries(custom).map(([key, value]) => `${key}:${value}`).join(';')}}`
    : '';
  document.head.appendChild(style);
  if (settings.follow_system_theme && !custom && !['paper', 'daylight', 'sepia', 'manga'].includes(theme)) {
    const prefersLight = window.matchMedia('(prefers-color-scheme: light)').matches;
    if (prefersLight) document.body.dataset.theme = 'daylight';
  }
}

export async function loadSettings() {
  const payload = await api.settings();
  state.settings = payload.settings;
  state.themes = payload.themes || {};
  setLanguage(state.settings.language);
  applyTheme();
}

export async function saveSettings(values) {
  state.settings = await api.saveSettings(values);
  setLanguage(state.settings.language);
  applyTheme();
  notify();
}

export async function refreshLibraryData() {
  if (!state.library) return;
  const [folders, tags, lists, filters] = await Promise.all([
    api.folders(state.library),
    api.tags(state.library),
    api.readingLists(state.library),
    api.filters(state.library),
  ]);
  state.folders = folders;
  state.tags = tags;
  state.readingLists = lists;
  state.savedFilters = filters;
}

export async function loadContent() {
  if (!state.library) {
    state.comics = [];
    state.folderChildren = [];
    state.continueReading = [];
    notify();
    return;
  }
  const { view } = state;
  const hasFilters = Object.keys(state.filters).length > 0;
  if (view.type === 'folder' && !state.search && !hasFilters) {
    const payload = await api.folder(state.library, view.folder);
    state.folderChildren = payload.folders;
    state.comics = sortComics(payload.comics);
    state.continueReading = state.settings.continue_reading_banner ? payload.continue_reading : [];
  } else {
    state.folderChildren = [];
    state.continueReading = [];
    state.comics = await api.comics(state.library, {
      folder: view.type === 'folder' ? view.folder : undefined,
      recursive: view.type === 'folder' ? true : undefined,
      search: state.search,
      smart_list: view.type === 'smart' ? view.smartList : '',
      tag: view.type === 'tag' ? view.tag : undefined,
      reading_list: view.type === 'readingList' ? view.readingList : undefined,
      filters: hasFilters ? JSON.stringify(state.filters) : '',
      sort: state.sort,
      descending: state.descending,
    });
  }
  notify();
}

function sortComics(comics) {
  if (state.sort === 'natural' && !state.descending) return comics;
  const key = (comic) => {
    switch (state.sort) {
      case 'title': return (comic.title || comic.file_name || '').toLowerCase();
      case 'series': return `${(comic.series || '').toLowerCase()}|${String(comic.number || '').padStart(6, '0')}`;
      case 'rating': return -(comic.rating || 0);
      case 'date': return `${comic.year || 0}-${comic.month || 0}`;
      default: return comic.file_name;
    }
  };
  const sorted = [...comics].sort((a, b) => (key(a) > key(b) ? 1 : key(a) < key(b) ? -1 : 0));
  return state.descending ? sorted.reverse() : sorted;
}
