import { api, auth } from './api.js';
import { firstAdminSetup, initSession, openUsersDialog, requireLogin } from './auth.js';
import { openMetadataEditor, renderDetails } from './details.js';
import { openFiltersDialog, openLibraryDialog, openSettings, openTools } from './dialogs.js';
import { handleReaderKey, isReaderOpen, openReader } from './reader.js';
import { renderSidebar } from './sidebar.js';
import { can, loadContent, loadSettings, refreshLibraryData, saveSettings, state, subscribe } from './state.js';
import { debounce, el, toast } from './ui.js';
import { renderContent } from './views.js';

async function reloadLibraries(preferred) {
  state.libraries = await api.libraries();
  const select = document.getElementById('library-select');
  select.innerHTML = '';
  state.libraries.forEach((library) => select.appendChild(el('option', { value: library.name, text: library.name })));
  const name = preferred || state.library || (state.libraries[0] && state.libraries[0].name) || null;
  state.library = name;
  if (name) select.value = name;
  if (name) await refreshLibraryData();
  renderSidebar();
  await loadContent();
}

async function updateLibrary(name, folder = '') {
  const box = document.getElementById('scan-progress');
  box.classList.remove('hidden');
  box.innerHTML = '';
  const label = el('div', { text: folder ? `Actualizando carpeta ${folder}…` : 'Actualizando biblioteca…' });
  const fill = el('div', { class: 'fill' });
  box.append(label, el('div', { class: 'track' }, [fill]));
  const poll = setInterval(async () => {
    try {
      const progress = await api.scanProgress(name);
      if (progress.total) {
        fill.style.width = `${(progress.done / progress.total) * 100}%`;
        label.textContent = `${progress.done}/${progress.total} · ${progress.current || ''}${progress.eta !== null ? ` · faltan ~${progress.eta}s` : ''}`;
      }
    } catch (error) { /* keep polling */ }
  }, 400);
  try {
    const result = await api.updateLibrary(name, folder);
    toast(`Indexados ${result.done} elementos en ${result.elapsed}s`);
  } catch (error) {
    toast(error.message, true);
  } finally {
    clearInterval(poll);
    box.classList.add('hidden');
    await reloadLibraries(name);
  }
}

function bindTopbar() {
  document.getElementById('toggle-sidebar').onclick = () =>
    document.getElementById('sidebar').classList.toggle('collapsed');
  document.getElementById('library-select').onchange = async (event) => {
    state.library = event.target.value;
    state.view = { type: 'folder', folder: '', smartList: '' };
    await refreshLibraryData();
    renderSidebar();
    loadContent();
  };
  document.getElementById('search').oninput = debounce((event) => {
    state.search = event.target.value.trim();
    loadContent();
  }, 220);
  document.getElementById('sort-select').onchange = (event) => {
    state.sort = event.target.value;
    loadContent();
  };
  document.getElementById('view-modes').onclick = (event) => {
    const button = event.target.closest('button[data-view]');
    if (!button) return;
    saveSettings({ view_mode: button.dataset.view }).then(renderContent);
  };
  document.getElementById('filters-button').onclick = openFiltersDialog;
  document.getElementById('tools-button').onclick = openTools;
  document.getElementById('settings-button').onclick = openSettings;
  document.getElementById('update-button').onclick = () =>
    updateLibrary(state.library, state.view.type === 'folder' ? state.view.folder : '');
  document.getElementById('fullscreen-button').onclick = () =>
    (document.fullscreenElement ? document.exitFullscreen() : document.documentElement.requestFullscreen());
  document.getElementById('users-button').onclick = openUsersDialog;
  document.getElementById('logout-button').onclick = async () => {
    await api.logout();
    window.location.reload();
  };
}

/** Hide the actions the current role is not allowed to perform. */
function applyPermissions() {
  const session = document.getElementById('session');
  session.textContent = state.authEnabled ? `${state.user.display_name} · ${state.user.role}` : '';
  session.classList.toggle('hidden', !state.authEnabled);
  document.getElementById('logout-button').classList.toggle('hidden', !state.authEnabled);
  document.getElementById('users-button').classList.toggle('hidden', !can.admin());
  document.getElementById('update-button').classList.toggle('hidden', !can.admin());
  document.getElementById('settings-button').classList.toggle('hidden', !can.admin());
  document.body.classList.toggle('read-only', !can.edit());
}

function bindShortcuts() {
  document.addEventListener('keydown', (event) => {
    const shortcuts = state.settings.shortcuts || {};
    const typing = ['INPUT', 'TEXTAREA', 'SELECT'].includes(document.activeElement.tagName);
    if (isReaderOpen() && !typing) {
      if (handleReaderKey(event, shortcuts)) event.preventDefault();
      return;
    }
    if (typing) return;
    if (event.key === shortcuts.search) {
      event.preventDefault();
      document.getElementById('search').focus();
    } else if (event.key === 'Enter' && state.current) {
      openReader(state.current);
    } else if (event.key === 'e' && state.selection.size) {
      openMetadataEditor(state.comics.filter((comic) => state.selection.has(comic.id)));
    } else if (event.key === 'Escape') {
      document.getElementById('details').classList.add('hidden');
    }
  });
}

function bindDragAndDrop() {
  const main = document.getElementById('main');
  main.addEventListener('dragover', (event) => { event.preventDefault(); main.style.outline = '2px dashed var(--accent)'; });
  main.addEventListener('dragleave', () => { main.style.outline = 'none'; });
  main.addEventListener('drop', async (event) => {
    event.preventDefault();
    main.style.outline = 'none';
    if (!state.library || !event.dataTransfer.files.length) return;
    await api.uploadComics(state.library, state.view.folder || '', event.dataTransfer.files);
    toast('Contenido copiado a la biblioteca');
    await reloadLibraries(state.library);
  });
}

function bindEvents() {
  document.addEventListener('open-reader', (event) => openReader(event.detail));
  document.addEventListener('show-details', (event) => renderDetails(event.detail));
  document.addEventListener('open-library-dialog', openLibraryDialog);
  document.addEventListener('reload-libraries', (event) => reloadLibraries(event.detail));
  document.addEventListener('select-library', async (event) => {
    state.library = event.detail;
    document.getElementById('library-select').value = event.detail;
    state.view = { type: 'folder', folder: '', smartList: '' };
    await refreshLibraryData();
    renderSidebar();
    loadContent();
  });
  document.addEventListener('update-library', (event) => updateLibrary(event.detail.name, event.detail.folder || ''));
  document.addEventListener('sidebar-refresh', renderSidebar);
}

async function start() {
  await loadSettings();
  applyPermissions();
  await reloadLibraries();
  if (!state.libraries.length && can.admin()) openLibraryDialog();
}

async function main() {
  auth.onUnauthorized(() => requireLogin(start));
  const session = await initSession();
  bindTopbar();
  bindShortcuts();
  bindDragAndDrop();
  bindEvents();
  subscribe(() => {
    renderContent();
    [...document.querySelectorAll('#view-modes button')].forEach((button) =>
      button.classList.toggle('active', button.dataset.view === state.settings.view_mode));
    document.getElementById('sort-select').value = state.sort;
  });
  if (!session.auth_enabled) {
    // no accounts yet: offer to secure the server before exposing the library
    firstAdminSetup(start);
    await start();
    return;
  }
  if (!session.user) {
    requireLogin(start);
    return;
  }
  await start();
}

main().catch((error) => toast(error.message, true));
