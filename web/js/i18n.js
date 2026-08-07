const STRINGS = {
  es: {
    libraries: 'Bibliotecas', smartLists: 'Listas inteligentes', folders: 'Carpetas',
    tags: 'Etiquetas', readingLists: 'Listas de lectura', savedFilters: 'Filtros guardados',
    favorites: 'Favoritos', reading: 'En lectura', recent: 'Recientes', unread: 'No leídos',
    read: 'Leídos', added: 'Añadidos recientemente', all: 'Toda la biblioteca',
    continueReading: 'Continuar leyendo', noComics: 'No hay cómics en esta vista',
    newLibrary: 'Nueva biblioteca', openLibrary: 'Abrir biblioteca existente',
    updateFolder: 'Actualizar carpeta actual', updateLibrary: 'Actualizar biblioteca',
    settings: 'Ajustes', appearance: 'Apariencia', general: 'General', metadata: 'Metadatos',
    server: 'Servidor', shortcuts: 'Atajos de teclado', tools: 'Herramientas',
    duplicates: 'Duplicados', missing: 'Números faltantes', exportCovers: 'Empaquetar carátulas',
    importCovers: 'Desempaquetar carátulas', save: 'Guardar', cancel: 'Cancelar',
    markRead: 'Marcar como leído', markUnread: 'Marcar como no leído', favorite: 'Favorito',
    rating: 'Puntuación', batchEdit: 'Edición por lotes', openReader: 'Leer',
    openExternal: 'Abrir con lector externo', download: 'Descargar', page: 'Página',
    doublePage: 'Doble página', continuousScroll: 'Scroll continuo', mangaMode: 'Modo manga',
    panelMode: 'Viñeta a viñeta', autoCrop: 'Recortar márgenes', filters: 'Filtros de imagen',
    goTo: 'Ir a…', bookmarks: 'Marcadores', savePage: 'Guardar página', magnifier: 'Lupa',
    themeEditor: 'Editor de temas', highContrast: 'Alto contraste', fontScale: 'Tamaño de fuente',
    language: 'Idioma', comicVineKey: 'Clave API de Comic Vine', autoUpdate: 'Actualización automática (min)',
    thumbnailCache: 'Caché de miniaturas', externalReader: 'Lector externo',
    advancedFilters: 'Filtros avanzados', saveFilter: 'Guardar filtro', apply: 'Aplicar',
  },
  en: {
    libraries: 'Libraries', smartLists: 'Smart lists', folders: 'Folders',
    tags: 'Tags', readingLists: 'Reading lists', savedFilters: 'Saved filters',
    favorites: 'Favorites', reading: 'Reading', recent: 'Recent', unread: 'Unread',
    read: 'Read', added: 'Recently added', all: 'Whole library',
    continueReading: 'Continue reading', noComics: 'No comics in this view',
    newLibrary: 'New library', openLibrary: 'Open existing library',
    updateFolder: 'Update current folder', updateLibrary: 'Update library',
    settings: 'Settings', appearance: 'Appearance', general: 'General', metadata: 'Metadata',
    server: 'Server', shortcuts: 'Keyboard shortcuts', tools: 'Tools',
    duplicates: 'Duplicates', missing: 'Missing issues', exportCovers: 'Pack covers',
    importCovers: 'Unpack covers', save: 'Save', cancel: 'Cancel',
    markRead: 'Mark as read', markUnread: 'Mark as unread', favorite: 'Favorite',
    rating: 'Rating', batchEdit: 'Batch edit', openReader: 'Read',
    openExternal: 'Open with external reader', download: 'Download', page: 'Page',
    doublePage: 'Double page', continuousScroll: 'Continuous scroll', mangaMode: 'Manga mode',
    panelMode: 'Panel by panel', autoCrop: 'Crop margins', filters: 'Image filters',
    goTo: 'Go to…', bookmarks: 'Bookmarks', savePage: 'Save page', magnifier: 'Magnifier',
    themeEditor: 'Theme editor', highContrast: 'High contrast', fontScale: 'Font size',
    language: 'Language', comicVineKey: 'Comic Vine API key', autoUpdate: 'Automatic update (min)',
    thumbnailCache: 'Thumbnail cache', externalReader: 'External reader',
    advancedFilters: 'Advanced filters', saveFilter: 'Save filter', apply: 'Apply',
  },
};

export let language = 'es';

export function setLanguage(value) {
  language = STRINGS[value] ? value : (navigator.language || 'es').startsWith('es') ? 'es' : 'en';
}

export const t = (key) => (STRINGS[language] && STRINGS[language][key]) || STRINGS.es[key] || key;
