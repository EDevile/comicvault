# ComicVault

Gestor de biblioteca, lector y servidor de streaming para cómics, manga y webcómics.
Implementa el conjunto de funciones descrito en el análisis de YACReader / YACReader Library
sobre una arquitectura multiplataforma: backend Python (FastAPI + SQLite) y una interfaz web
sin proceso de build que funciona igual en escritorio, tableta y móvil.

## Instalación

```bash
pip install -e ".[dev]"

# extractores opcionales para CBR / CB7 / ARJ
sudo apt-get install -y p7zip-full unar
```

## Uso

```bash
comicvault add-library "Mi colección" ~/Comics   # crear e indexar
comicvault list-libraries
comicvault update "Mi colección"                  # escaneo incremental
comicvault serve                                  # http://127.0.0.1:8080/webui
comicvault serve --headless --host 0.0.0.0 --port 8080
comicvault export-covers "Mi colección" covers.cvpack
comicvault check                                  # formatos y herramientas disponibles
comicvault add-user ana --role reader              # pide la contraseña por consola
comicvault list-users
comicvault set-user ana --role editor
comicvault remove-user ana
```

La configuración global vive en `~/.config/comicvault/config.json`.
Cada biblioteca guarda su base de datos y sus carátulas en una carpeta oculta `.comicvault`
dentro de la raíz, por lo que la colección es portable: copiar la carpeta conserva metadatos,
progreso de lectura y carátulas personalizadas.

## Usuarios y permisos

Mientras no exista ninguna cuenta el servidor funciona en **modo abierto** (uso personal, sin
login). En cuanto se crea la primera cuenta la autenticación queda activada para todos los
clientes; créala con `comicvault add-user root --role admin` o desde la propia web la primera
vez que se abre.

| Rol | Puede |
| --- | --- |
| `admin` | gestionar usuarios, crear/renombrar/borrar bibliotecas, escanear, ajustes globales y todo lo del editor |
| `editor` | editar metadatos, portadas y `ComicInfo.xml`, además de todo lo del lector |
| `reader` | navegar y leer, con su propio progreso, favoritos, puntuaciones, etiquetas y marcadores |

Las cuentas se guardan en `~/.config/comicvault/users.db` (contraseñas con PBKDF2-SHA256 y sal
por usuario); el estado de lectura por usuario vive en la tabla `user_progress` de cada
biblioteca, así que la colección sigue siendo portable. Cada cuenta puede limitarse a ciertas
bibliotecas con `--library`.

Los clientes se autentican con `POST /api/auth/login` y envían `Authorization: Bearer <token>`
en cada petición; los tokens caducan a los 30 días y `POST /api/auth/logout` los revoca. La web
esconde las acciones no permitidas, pero la comprobación real ocurre siempre en el servidor.

## Funciones

**Bibliotecas** · múltiples bibliotecas independientes, escaneo completo e incremental (tamaño,
mtime y digest), actualización de una sola carpeta, actualización automática programable,
progreso granular con ETA, importación por arrastrar y soltar, exportación/importación de
paquetes de carátulas sin copiar los cómics.

**Navegación** · cuadrícula, información detallada, tabla ordenable, Cover Flow, tira, tira
superpuesta, árbol de carpetas, listas inteligentes (favoritos, en lectura, recientes, leídos,
no leídos, añadidos recientemente), banner de «continuar leyendo», pantalla completa,
previsualización al pasar el cursor o mantener pulsado, apertura en lector interno o externo.

**Metadatos** · editor individual y masivo (título, serie, número, volumen, arco, guion, dibujo,
color, entintado, rotulación, portada, editor, editorial, imprint, sinopsis, notas, año, mes,
día, género, personajes, equipos, localizaciones, idioma, clasificación por edad, formato),
lectura y escritura de `ComicInfo.xml`, carátulas personalizadas, etiquetas, favoritos,
puntuación, tipo de contenido y búsqueda en Comic Vine y MangaDex.

**Búsqueda** · búsqueda instantánea sobre archivo, título, serie, autores, editorial, sinopsis,
personajes y ruta; ordenación natural con carpetas primero; filtros combinables y guardables
como listas inteligentes; detección de duplicados y de números faltantes por serie.

**Lectura** · página simple, doble página, scroll vertical continuo, modo manga (derecha a
izquierda), lectura viñeta a viñeta con detección automática de paneles, recorte automático de
márgenes, brillo, contraste, gamma, escala de grises, inversión, nitidez, filtro automático,
interpolación Lanczos/bicúbica/bilineal/nearest, rotación, lupa, marcadores, «ir a» con
miniaturas, guardar página y diccionario.
El progreso (página y posición de scroll) se guarda en el servidor y se sincroniza entre
clientes.

**Personalización** · 12 temas integrados más editor de temas propio, modo claro/oscuro que
puede seguir al sistema, alto contraste, escala de fuente, tamaño y fondo de la cuadrícula,
idioma (español/inglés), atajos de teclado reasignables, lector externo y ruta alternativa
para la caché de miniaturas.

**Servidor** · modo headless, interfaz web de administración, API HTTP documentada en
`/docs`, código QR para emparejar clientes móviles, streaming de páginas con transformaciones
en el servidor, descarga del archivo original y subida remota de cómics.

## Formatos

CBZ, CBR, CB7, CBT, ZIP, RAR, 7Z, TAR, ARJ, PDF, y carpetas de imágenes JPEG, PNG, GIF, BMP,
TIFF y WebP. `comicvault check` indica qué extractores externos están presentes.

## API

Toda la funcionalidad está disponible bajo `/api` para clientes remotos o móviles:

```
GET  /api/status
POST /api/auth/login                             {"username": "ana", "password": "…"}
GET  /api/auth/me
GET  /api/users                                  (solo admin)
GET  /api/libraries/{lib}/comics?search=&smart_list=&filters=&sort=
GET  /api/libraries/{lib}/comics/{id}/page/{n}?width=1400&crop=1&brightness=10&interpolation=lanczos
POST /api/libraries/{lib}/comics/{id}/progress   {"page": 12, "scroll": 0.4}
PUT  /api/libraries/{lib}/metadata               {"comic_ids": [...], "values": {...}}
GET  /api/server/qr
```

## Comic Vine

Añade tu clave gratuita de `comicvine.gamespot.com/api` en Ajustes → Metadatos para completar
información desde la ficha del cómic. MangaDex está disponible sin clave para series manga.

## Desarrollo

```bash
pytest
ruff check .
```
