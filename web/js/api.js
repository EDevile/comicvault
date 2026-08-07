const BASE = '/api';

async function request(path, options = {}) {
  const response = await fetch(BASE + path, {
    headers: options.body instanceof FormData ? {} : { 'Content-Type': 'application/json' },
    ...options,
    body: options.body instanceof FormData ? options.body : options.body && JSON.stringify(options.body),
  });
  if (!response.ok) {
    let detail = response.statusText;
    try { detail = (await response.json()).detail || detail; } catch (_) { /* ignore */ }
    throw new Error(detail);
  }
  const type = response.headers.get('content-type') || '';
  return type.includes('application/json') ? response.json() : response;
}

const query = (params) => {
  const search = new URLSearchParams();
  Object.entries(params || {}).forEach(([key, value]) => {
    if (value !== undefined && value !== null && value !== '') search.append(key, value);
  });
  const text = search.toString();
  return text ? `?${text}` : '';
};

export const api = {
  status: () => request('/status'),
  settings: () => request('/settings'),
  saveSettings: (values) => request('/settings', { method: 'PUT', body: values }),
  saveTheme: (name, variables) => request(`/themes/${encodeURIComponent(name)}`, { method: 'POST', body: variables }),
  deleteTheme: (name) => request(`/themes/${encodeURIComponent(name)}`, { method: 'DELETE' }),
  serverInfo: () => request('/server/info'),

  libraries: () => request('/libraries'),
  createLibrary: (name, path) => request('/libraries', { method: 'POST', body: { name, path } }),
  renameLibrary: (name, newName) => request(`/libraries/${encodeURIComponent(name)}`, { method: 'PUT', body: { name: newName } }),
  deleteLibrary: (name, purge) => request(`/libraries/${encodeURIComponent(name)}${query({ purge })}`, { method: 'DELETE' }),
  updateLibrary: (name, folder = '') => request(`/libraries/${encodeURIComponent(name)}/update`, { method: 'POST', body: { folder } }),
  scanProgress: (name) => request(`/libraries/${encodeURIComponent(name)}/progress`),

  folders: (name) => request(`/libraries/${encodeURIComponent(name)}/folders`),
  folder: (name, path) => request(`/libraries/${encodeURIComponent(name)}/folder${query({ path })}`),
  comics: (name, params) => request(`/libraries/${encodeURIComponent(name)}/comics${query(params)}`),
  comic: (name, id) => request(`/libraries/${encodeURIComponent(name)}/comics/${id}`),
  openComic: (name, id, external = false) => request(`/libraries/${encodeURIComponent(name)}/comics/${id}/open${query({ external })}`, { method: 'POST' }),
  progress: (name, id, body) => request(`/libraries/${encodeURIComponent(name)}/comics/${id}/progress`, { method: 'POST', body }),
  scroll: (name, id) => request(`/libraries/${encodeURIComponent(name)}/comics/${id}/scroll`),
  panels: (name, id, page) => request(`/libraries/${encodeURIComponent(name)}/comics/${id}/panels/${page}`),
  addBookmark: (name, id, page, note = '') => request(`/libraries/${encodeURIComponent(name)}/comics/${id}/bookmarks`, { method: 'POST', body: { page, note } }),
  removeBookmark: (name, id, page) => request(`/libraries/${encodeURIComponent(name)}/comics/${id}/bookmarks/${page}`, { method: 'DELETE' }),
  metadata: (name, comicIds, values, writeFile) => request(`/libraries/${encodeURIComponent(name)}/metadata`, { method: 'PUT', body: { comic_ids: comicIds, values, write_comicinfo: writeFile } }),
  markRead: (name, body) => request(`/libraries/${encodeURIComponent(name)}/read`, { method: 'POST', body }),
  tags: (name) => request(`/libraries/${encodeURIComponent(name)}/tags`),
  addTags: (name, comicIds, tags) => request(`/libraries/${encodeURIComponent(name)}/tags`, { method: 'POST', body: { comic_ids: comicIds, tags } }),
  removeTag: (name, tag, comicIds) => request(`/libraries/${encodeURIComponent(name)}/tags/${encodeURIComponent(tag)}${query({ comic_ids: comicIds.join(',') })}`, { method: 'DELETE' }),
  readingLists: (name) => request(`/libraries/${encodeURIComponent(name)}/reading-lists`),
  createReadingList: (name, listName) => request(`/libraries/${encodeURIComponent(name)}/reading-lists`, { method: 'POST', body: { name: listName } }),
  deleteReadingList: (name, id) => request(`/libraries/${encodeURIComponent(name)}/reading-lists/${id}`, { method: 'DELETE' }),
  addToReadingList: (name, id, comicIds) => request(`/libraries/${encodeURIComponent(name)}/reading-lists/${id}/comics`, { method: 'POST', body: { comic_ids: comicIds } }),
  filters: (name) => request(`/libraries/${encodeURIComponent(name)}/filters`),
  saveFilter: (name, filterName, queryObject) => request(`/libraries/${encodeURIComponent(name)}/filters`, { method: 'POST', body: { name: filterName, query: queryObject } }),
  deleteFilter: (name, id) => request(`/libraries/${encodeURIComponent(name)}/filters/${id}`, { method: 'DELETE' }),
  duplicates: (name) => request(`/libraries/${encodeURIComponent(name)}/duplicates`),
  missing: (name) => request(`/libraries/${encodeURIComponent(name)}/missing`),
  metadataSearch: (queryText, source) => request(`/metadata/search${query({ query: queryText, source })}`),
  applyOnlineMetadata: (name, id, body) => request(`/libraries/${encodeURIComponent(name)}/comics/${id}/metadata/fetch`, { method: 'POST', body }),
  uploadCover: (name, id, file) => {
    const form = new FormData();
    form.append('file', file);
    return request(`/libraries/${encodeURIComponent(name)}/comics/${id}/cover`, { method: 'POST', body: form });
  },
  uploadComics: (name, folder, files) => {
    const form = new FormData();
    [...files].forEach((file) => form.append('files', file));
    return request(`/libraries/${encodeURIComponent(name)}/upload${query({ folder })}`, { method: 'POST', body: form });
  },
};

export const coverUrl = (library, id) => `${BASE}/libraries/${encodeURIComponent(library)}/comics/${id}/cover`;
export const pageUrl = (library, id, page, params = {}) =>
  `${BASE}/libraries/${encodeURIComponent(library)}/comics/${id}/page/${page}${query(params)}`;
export const exportCoversUrl = (library) => `${BASE}/libraries/${encodeURIComponent(library)}/covers/export`;
export const qrUrl = () => `${BASE}/server/qr`;
export const downloadUrl = (library, id) => `${BASE}/libraries/${encodeURIComponent(library)}/comics/${id}/download`;
