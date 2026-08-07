"""HTTP API consumed by the web UI and by remote (mobile) clients."""

from __future__ import annotations

import io
import json
import socket
import subprocess
import tempfile
from pathlib import Path

from fastapi import APIRouter, Body, Depends, File, HTTPException, Query, Request, UploadFile
from fastapi.responses import FileResponse, JSONResponse, Response

from . import imaging, metadata_sources
from .library import Library
from .pagecache import cache
from .registry import Registry
from .users import ANONYMOUS, User, UserManager

router = APIRouter(prefix="/api")


def get_registry(request: Request) -> Registry:
    return request.app.state.registry


def get_users(request: Request) -> UserManager:
    return request.app.state.users


def _token(request: Request) -> str:
    header = request.headers.get("authorization", "")
    if header.lower().startswith("bearer "):
        return header[7:].strip()
    return request.query_params.get("token") or request.cookies.get("cv_token") or ""


def current_user(request: Request) -> User:
    """Resolve the caller; falls back to a local admin while no account exists."""
    users = get_users(request)
    if not users.enabled:
        return ANONYMOUS
    user = users.resolve(_token(request))
    if user is None:
        raise HTTPException(status_code=401, detail="authentication required")
    return user


def require_editor(user: User = Depends(current_user)) -> User:
    if not user.can("editor"):
        raise HTTPException(status_code=403, detail="editor role required")
    return user


def require_admin(user: User = Depends(current_user)) -> User:
    if not user.can("admin"):
        raise HTTPException(status_code=403, detail="administrator role required")
    return user


def get_library(request: Request, name: str, user: User | None = None) -> Library:
    if user is not None and not user.sees_library(name):
        raise HTTPException(status_code=403, detail="library not available for this user")
    try:
        return get_registry(request).get(name)
    except KeyError as error:
        raise HTTPException(status_code=404, detail=str(error)) from error


# ----------------------------------------------------------------------- auth
@router.post("/auth/login")
def login(request: Request, payload: dict = Body(...)) -> JSONResponse:
    users = get_users(request)
    result = users.login(
        (payload.get("username") or "").strip(),
        payload.get("password") or "",
        payload.get("device", ""),
    )
    if result is None:
        raise HTTPException(status_code=401, detail="invalid credentials")
    user, token = result
    response = JSONResponse({"token": token, "user": user.as_dict()})
    response.set_cookie("cv_token", token, httponly=True, samesite="lax", max_age=30 * 24 * 3600)
    return response


@router.post("/auth/logout")
def logout(request: Request) -> JSONResponse:
    get_users(request).logout(_token(request))
    response = JSONResponse({"ok": True})
    response.delete_cookie("cv_token")
    return response


@router.get("/auth/me")
def whoami(request: Request) -> dict:
    users = get_users(request)
    if not users.enabled:
        return {"auth_enabled": False, "user": ANONYMOUS.as_dict()}
    user = users.resolve(_token(request))
    return {"auth_enabled": True, "user": user.as_dict() if user else None}


# ---------------------------------------------------------------------- users
@router.get("/users")
def list_users(request: Request, _: User = Depends(require_admin)) -> list[dict]:
    return get_users(request).list()


@router.post("/users")
def create_user(
    request: Request, payload: dict = Body(...), user: User = Depends(current_user)
) -> dict:
    users = get_users(request)
    # the very first account can be created without credentials to bootstrap the server
    if users.enabled and not user.can("admin"):
        raise HTTPException(status_code=403, detail="administrator role required")
    try:
        created = users.create(
            payload.get("username", ""),
            payload.get("password", ""),
            payload.get("role", "reader"),
            payload.get("display_name", ""),
            payload.get("libraries"),
        )
    except ValueError as error:
        raise HTTPException(status_code=400, detail=str(error)) from error
    return created.as_dict()


@router.put("/users/{user_id}")
def update_user(
    request: Request, user_id: int, payload: dict = Body(...),
    user: User = Depends(current_user),
) -> dict:
    users = get_users(request)
    editing_self = user.id == user_id
    if not user.can("admin") and not editing_self:
        raise HTTPException(status_code=403, detail="administrator role required")
    if not user.can("admin"):
        payload = {key: payload[key] for key in ("password", "display_name") if key in payload}
    try:
        updated = users.update(
            user_id,
            password=payload.get("password"),
            role=payload.get("role"),
            display_name=payload.get("display_name"),
            libraries=payload.get("libraries"),
        )
    except ValueError as error:
        raise HTTPException(status_code=400, detail=str(error)) from error
    if updated is None:
        raise HTTPException(status_code=404, detail="user not found")
    return updated.as_dict()


@router.delete("/users/{user_id}")
def delete_user(request: Request, user_id: int, _: User = Depends(require_admin)) -> dict:
    try:
        get_users(request).delete(user_id)
    except ValueError as error:
        raise HTTPException(status_code=400, detail=str(error)) from error
    return {"deleted": user_id}


# --------------------------------------------------------------------- system
@router.get("/status")
def status(request: Request) -> dict:
    registry = get_registry(request)
    users = get_users(request)
    return {
        "app": "ComicVault",
        "version": request.app.state.version,
        "headless": request.app.state.headless,
        "auth_enabled": users.enabled,
        "libraries": [entry["name"] for entry in registry.entries()],
        "supported_formats": [
            "cbz", "cbr", "cb7", "cbt", "zip", "rar", "7z", "tar", "arj", "pdf",
            "jpg", "jpeg", "png", "gif", "bmp", "tif", "tiff", "webp",
        ],
    }


@router.get("/settings")
def read_settings(request: Request) -> dict:
    registry = get_registry(request)
    return {"settings": registry.settings, "themes": registry.custom_themes()}


@router.put("/settings")
def write_settings(
    request: Request, values: dict = Body(...), _: User = Depends(require_admin)
) -> dict:
    return get_registry(request).update_settings(values)


@router.post("/themes/{name}")
def save_theme(
    request: Request, name: str, variables: dict = Body(...), _: User = Depends(require_admin)
) -> dict:
    registry = get_registry(request)
    registry.save_theme(name, variables)
    return registry.custom_themes()


@router.delete("/themes/{name}")
def delete_theme(request: Request, name: str, _: User = Depends(require_admin)) -> dict:
    registry = get_registry(request)
    registry.delete_theme(name)
    return registry.custom_themes()


@router.get("/server/info")
def server_info(request: Request) -> dict:
    host = socket.gethostbyname(socket.gethostname())
    port = request.url.port or 8080
    return {
        "hostname": socket.gethostname(),
        "address": f"http://{host}:{port}",
        "webui": f"http://{host}:{port}/webui",
        "api": f"http://{host}:{port}/api",
    }


@router.get("/server/qr")
def server_qr(request: Request) -> Response:
    """QR code used by the mobile apps to pair with this server."""
    import qrcode

    info = server_info(request)
    image = qrcode.make(json.dumps({"url": info["address"], "name": info["hostname"]}))
    buffer = io.BytesIO()
    image.save(buffer, format="PNG")
    return Response(buffer.getvalue(), media_type="image/png")


# ------------------------------------------------------------------ libraries
@router.get("/libraries")
def list_libraries(request: Request, user: User = Depends(current_user)) -> list[dict]:
    registry = get_registry(request)
    result = []
    for entry in registry.entries():
        if not user.sees_library(entry["name"]):
            continue
        try:
            result.append(registry.get(entry["name"]).stats(user.id))
        except Exception as error:  # noqa: BLE001 - report broken libraries too
            result.append({"name": entry["name"], "path": entry["path"], "error": str(error)})
    return result


@router.post("/libraries")
def create_library(
    request: Request, payload: dict = Body(...), _: User = Depends(require_admin)
) -> dict:
    registry = get_registry(request)
    name = (payload.get("name") or "").strip()
    path = (payload.get("path") or "").strip()
    if not name or not path:
        raise HTTPException(status_code=400, detail="name and path are required")
    try:
        library = registry.add(name, path, scan=payload.get("scan", True))
    except ValueError as error:
        raise HTTPException(status_code=400, detail=str(error)) from error
    return library.stats()


@router.put("/libraries/{name}")
def rename_library(
    request: Request, name: str, payload: dict = Body(...), _: User = Depends(require_admin)
) -> dict:
    registry = get_registry(request)
    new_name = (payload.get("name") or "").strip()
    if not new_name:
        raise HTTPException(status_code=400, detail="name is required")
    registry.rename(name, new_name)
    return registry.get(new_name).stats()


@router.delete("/libraries/{name}")
def delete_library(
    request: Request, name: str, purge: bool = False, _: User = Depends(require_admin)
) -> dict:
    get_registry(request).remove(name, delete_control_dir=purge)
    return {"removed": name, "purged": purge}


@router.post("/libraries/{name}/update")
def update_library(
    request: Request, name: str, folder: str = Body("", embed=True),
    user: User = Depends(require_admin),
) -> dict:
    library = get_library(request, name, user)
    settings = get_registry(request).settings
    return library.update(folder, use_comicinfo=settings["use_comicinfo"])


@router.get("/libraries/{name}/progress")
def update_progress(request: Request, name: str, user: User = Depends(current_user)) -> dict:
    return get_library(request, name, user).progress.as_dict()


@router.get("/libraries/{name}/folders")
def folder_tree(request: Request, name: str, user: User = Depends(current_user)) -> list[dict]:
    return get_library(request, name, user).folder_tree()


@router.get("/libraries/{name}/folder")
def folder_contents(
    request: Request, name: str, path: str = "", user: User = Depends(current_user)
) -> dict:
    library = get_library(request, name, user)
    return {
        "path": path,
        "folders": library.folder_children(path),
        "comics": library.query_comics(folder=path, user_id=user.id),
        "continue_reading": library.continue_reading(path or None, user_id=user.id),
    }


@router.get("/libraries/{name}/comics")
def list_comics(
    request: Request,
    name: str,
    folder: str | None = None,
    recursive: bool = False,
    search: str = "",
    smart_list: str = "",
    tag: str | None = None,
    reading_list: int | None = None,
    filters: str = "",
    sort: str = "natural",
    descending: bool = False,
    limit: int | None = Query(None, ge=1, le=5000),
    offset: int = 0,
    user: User = Depends(current_user),
) -> list[dict]:
    library = get_library(request, name, user)
    parsed_filters = json.loads(filters) if filters else {}
    return library.query_comics(
        folder=folder,
        recursive=recursive,
        search=search,
        smart_list=smart_list,
        tag=tag,
        reading_list=reading_list,
        filters=parsed_filters,
        sort=sort,
        descending=descending,
        limit=limit,
        offset=offset,
        user_id=user.id,
    )


@router.get("/libraries/{name}/comics/{comic_id}")
def read_comic(
    request: Request, name: str, comic_id: int, user: User = Depends(current_user)
) -> dict:
    comic = get_library(request, name, user).comic_row(comic_id, user.id)
    if comic is None:
        raise HTTPException(status_code=404, detail="comic not found")
    return comic


@router.get("/libraries/{name}/comics/{comic_id}/cover")
def comic_cover(
    request: Request, name: str, comic_id: int, user: User = Depends(current_user)
) -> Response:
    library = get_library(request, name, user)
    cover = library.cover_file(comic_id)
    if not cover.exists():
        raise HTTPException(status_code=404, detail="cover not available")
    return FileResponse(cover, media_type="image/jpeg")


@router.post("/libraries/{name}/comics/{comic_id}/cover")
async def set_cover(
    request: Request, name: str, comic_id: int, file: UploadFile = File(...),
    user: User = Depends(require_editor),
):
    library = get_library(request, name, user)
    library.set_custom_cover(comic_id, await file.read())
    return {"ok": True}


@router.get("/libraries/{name}/comics/{comic_id}/page/{page}")
def comic_page(
    request: Request,
    name: str,
    comic_id: int,
    page: int,
    width: int | None = None,
    interpolation: str = "lanczos",
    brightness: float = 0,
    contrast: float = 0,
    gamma: float = 1.0,
    grayscale: bool = False,
    invert: bool = False,
    sharpen: float = 0,
    auto_filter: bool = False,
    crop: bool = False,
    panel: int | None = None,
    user: User = Depends(current_user),
) -> Response:
    """Stream a single page, decoded on demand and optionally post-processed."""
    library = get_library(request, name, user)
    comic = library.comic_row(comic_id)
    if comic is None:
        raise HTTPException(status_code=404, detail="comic not found")
    if page < 1 or (comic["num_pages"] and page > comic["num_pages"]):
        raise HTTPException(status_code=404, detail="page out of range")
    path = library.absolute(comic["path"])
    try:
        data = cache.page(path, page - 1)
    except Exception as error:  # noqa: BLE001
        raise HTTPException(status_code=500, detail=f"cannot read page: {error}") from error

    untouched = not any(
        [width, crop, panel is not None, auto_filter, brightness, contrast, grayscale, invert,
         sharpen, abs(gamma - 1.0) > 1e-3]
    )
    if untouched:
        return Response(data, media_type=_media_type(path, page), headers=_cache_headers())

    image = imaging.load(data)
    if crop:
        image = imaging.auto_crop(image)
    if panel is not None:
        panels = imaging.detect_panels(image)
        if 0 <= panel < len(panels):
            box = panels[panel]
            image = imaging.crop_region(image, box["x"], box["y"], box["w"], box["h"])
    if auto_filter:
        image = imaging.auto_filter(image)
    image = imaging.apply_filters(
        image,
        brightness=brightness,
        contrast=contrast,
        gamma=gamma,
        grayscale=grayscale,
        invert=invert,
        sharpen=sharpen,
    )
    image = imaging.resize(image, width, interpolation)
    return Response(imaging.encode(image), media_type="image/jpeg", headers=_cache_headers())


@router.get("/libraries/{name}/comics/{comic_id}/panels/{page}")
def comic_panels(
    request: Request, name: str, comic_id: int, page: int, user: User = Depends(current_user)
) -> dict:
    """Panel boxes for the panel-by-panel reading mode."""
    library = get_library(request, name, user)
    comic = library.comic_row(comic_id)
    if comic is None:
        raise HTTPException(status_code=404, detail="comic not found")
    data = cache.page(library.absolute(comic["path"]), page - 1)
    return {"page": page, "panels": imaging.detect_panels(imaging.load(data))}


@router.get("/libraries/{name}/comics/{comic_id}/download")
def download_comic(
    request: Request, name: str, comic_id: int, user: User = Depends(current_user)
) -> FileResponse:
    library = get_library(request, name, user)
    comic = library.comic_row(comic_id)
    if comic is None:
        raise HTTPException(status_code=404, detail="comic not found")
    path = library.absolute(comic["path"])
    if not path.is_file():
        raise HTTPException(status_code=400, detail="only single file comics can be downloaded")
    return FileResponse(path, filename=path.name)


@router.post("/libraries/{name}/comics/{comic_id}/open")
def open_comic(
    request: Request, name: str, comic_id: int, external: bool = False,
    user: User = Depends(current_user),
) -> dict:
    """Register an open event and optionally launch a third party reader."""
    library = get_library(request, name, user)
    comic = library.comic_row(comic_id, user.id)
    if comic is None:
        raise HTTPException(status_code=404, detail="comic not found")
    library.open_comic_record(comic_id, user.id)
    launched = False
    reader = get_registry(request).settings.get("external_reader")
    if external and reader:
        subprocess.Popen(  # noqa: S603 - user configured reader
            [reader, str(library.absolute(comic["path"]))],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        launched = True
    return {
        "ok": True,
        "external_launched": launched,
        "comic": library.comic_row(comic_id, user.id),
    }


@router.post("/libraries/{name}/comics/{comic_id}/progress")
def set_progress(
    request: Request, name: str, comic_id: int, payload: dict = Body(...),
    user: User = Depends(current_user),
) -> dict:
    library = get_library(request, name, user)
    comic = library.set_progress(
        comic_id, int(payload.get("page", 1)), payload.get("read"), user_id=user.id
    )
    if comic is None:
        raise HTTPException(status_code=404, detail="comic not found")
    if "scroll" in payload:
        library.set_scroll(comic_id, float(payload["scroll"]), user.id)
    comic["scroll"] = library.get_scroll(comic_id, user.id)
    return comic


@router.get("/libraries/{name}/comics/{comic_id}/scroll")
def get_scroll(
    request: Request, name: str, comic_id: int, user: User = Depends(current_user)
) -> dict:
    return {"scroll": get_library(request, name, user).get_scroll(comic_id, user.id)}


@router.post("/libraries/{name}/comics/{comic_id}/bookmarks")
def add_bookmark(
    request: Request, name: str, comic_id: int, payload: dict = Body(...),
    user: User = Depends(current_user),
) -> dict:
    library = get_library(request, name, user)
    library.add_bookmark(comic_id, int(payload["page"]), payload.get("note", ""), user.id)
    return library.comic_row(comic_id, user.id)


@router.delete("/libraries/{name}/comics/{comic_id}/bookmarks/{page}")
def delete_bookmark(
    request: Request, name: str, comic_id: int, page: int, user: User = Depends(current_user)
) -> dict:
    library = get_library(request, name, user)
    library.remove_bookmark(comic_id, page, user.id)
    return library.comic_row(comic_id, user.id)


# ------------------------------------------------------------------ metadata
PERSONAL_FIELDS = {"favorite", "rating", "read", "current_page"}


@router.put("/libraries/{name}/metadata")
def update_metadata(
    request: Request, name: str, payload: dict = Body(...),
    user: User = Depends(current_user),
) -> dict:
    """Single and batch metadata editing (only provided fields are written).

    Readers may only touch their own reading state; shared metadata needs the editor role.
    """
    library = get_library(request, name, user)
    comic_ids = [int(value) for value in payload.get("comic_ids", [])]
    values = payload.get("values", {})
    if not user.can("editor") and not set(values) <= PERSONAL_FIELDS:
        raise HTTPException(status_code=403, detail="editor role required to edit metadata")
    write_file = payload.get(
        "write_comicinfo", get_registry(request).settings.get("write_comicinfo", False)
    )
    updated = library.update_metadata(
        comic_ids, values, write_file=write_file and user.can("editor"), user_id=user.id
    )
    return {"updated": updated}


@router.post("/libraries/{name}/read")
def mark_read(
    request: Request, name: str, payload: dict = Body(...),
    user: User = Depends(current_user),
) -> dict:
    library = get_library(request, name, user)
    read = bool(payload.get("read", True))
    if payload.get("folder") is not None:
        library.set_folder_read(payload["folder"], read, user.id)
    else:
        library.set_read([int(value) for value in payload.get("comic_ids", [])], read, user.id)
    return {"ok": True}


@router.get("/libraries/{name}/tags")
def list_tags(request: Request, name: str, user: User = Depends(current_user)) -> list[dict]:
    return get_library(request, name, user).all_tags(user.id)


@router.post("/libraries/{name}/tags")
def add_tags(
    request: Request, name: str, payload: dict = Body(...),
    user: User = Depends(current_user),
) -> dict:
    library = get_library(request, name, user)
    library.add_tags(
        [int(v) for v in payload.get("comic_ids", [])], payload.get("tags", []), user.id
    )
    return {"tags": library.all_tags(user.id)}


@router.delete("/libraries/{name}/tags/{tag}")
def remove_tag(
    request: Request, name: str, tag: str, comic_ids: str = "",
    user: User = Depends(current_user),
) -> dict:
    library = get_library(request, name, user)
    ids = [int(value) for value in comic_ids.split(",") if value]
    library.remove_tag(ids, tag, user.id)
    return {"tags": library.all_tags(user.id)}


@router.get("/libraries/{name}/reading-lists")
def reading_lists(request: Request, name: str, user: User = Depends(current_user)) -> list[dict]:
    return get_library(request, name, user).reading_lists()


@router.post("/libraries/{name}/reading-lists")
def create_reading_list(
    request: Request, name: str, payload: dict = Body(...),
    user: User = Depends(require_editor),
) -> dict:
    library = get_library(request, name, user)
    list_id = library.create_reading_list(payload["name"], payload.get("parent_id"))
    return {"id": list_id, "lists": library.reading_lists()}


@router.delete("/libraries/{name}/reading-lists/{list_id}")
def delete_reading_list(
    request: Request, name: str, list_id: int, user: User = Depends(require_editor)
) -> dict:
    library = get_library(request, name, user)
    library.delete_reading_list(list_id)
    return {"lists": library.reading_lists()}


@router.post("/libraries/{name}/reading-lists/{list_id}/comics")
def add_to_reading_list(
    request: Request, name: str, list_id: int, payload: dict = Body(...),
    user: User = Depends(require_editor),
) -> dict:
    library = get_library(request, name, user)
    library.add_to_reading_list(list_id, [int(v) for v in payload.get("comic_ids", [])])
    return {"lists": library.reading_lists()}


@router.delete("/libraries/{name}/reading-lists/{list_id}/comics")
def remove_from_reading_list(
    request: Request, name: str, list_id: int, comic_ids: str = "",
    user: User = Depends(require_editor),
) -> dict:
    library = get_library(request, name, user)
    library.remove_from_reading_list(list_id, [int(v) for v in comic_ids.split(",") if v])
    return {"lists": library.reading_lists()}


@router.get("/libraries/{name}/filters")
def saved_filters(request: Request, name: str, user: User = Depends(current_user)) -> list[dict]:
    return get_library(request, name, user).saved_filters()


@router.post("/libraries/{name}/filters")
def save_filter(
    request: Request, name: str, payload: dict = Body(...),
    user: User = Depends(require_editor),
) -> dict:
    library = get_library(request, name, user)
    library.save_filter(payload["name"], payload.get("query", {}))
    return {"filters": library.saved_filters()}


@router.delete("/libraries/{name}/filters/{filter_id}")
def delete_filter(
    request: Request, name: str, filter_id: int, user: User = Depends(require_editor)
) -> dict:
    library = get_library(request, name, user)
    library.delete_filter(filter_id)
    return {"filters": library.saved_filters()}


# --------------------------------------------------------------- maintenance
@router.get("/libraries/{name}/duplicates")
def duplicates(request: Request, name: str, user: User = Depends(current_user)) -> list[dict]:
    return get_library(request, name, user).duplicates()


@router.get("/libraries/{name}/missing")
def missing_issues(request: Request, name: str, user: User = Depends(current_user)) -> list[dict]:
    return get_library(request, name, user).missing_issues()


@router.get("/libraries/{name}/covers/export")
def export_covers(
    request: Request, name: str, user: User = Depends(current_user)
) -> FileResponse:
    library = get_library(request, name, user)
    destination = Path(tempfile.gettempdir()) / f"{name}-covers.cvpack"
    library.export_covers(destination)
    return FileResponse(destination, filename=destination.name)


@router.post("/libraries/{name}/covers/import")
async def import_covers(
    request: Request, name: str, file: UploadFile = File(...),
    user: User = Depends(require_editor),
) -> dict:
    library = get_library(request, name, user)
    temporary = Path(tempfile.gettempdir()) / f"import-{name}.cvpack"
    temporary.write_bytes(await file.read())
    return {"imported": library.import_covers(temporary)}


@router.post("/libraries/{name}/import")
def import_content(
    request: Request, name: str, payload: dict = Body(...),
    user: User = Depends(require_admin),
) -> dict:
    """Drag & drop import: copy external files/folders into the collection."""
    library = get_library(request, name, user)
    sources = [Path(item) for item in payload.get("paths", [])]
    missing = [str(item) for item in sources if not item.exists()]
    if missing:
        raise HTTPException(status_code=400, detail=f"not found: {', '.join(missing)}")
    return {"imported": library.import_content(sources, payload.get("folder", ""))}


@router.post("/libraries/{name}/upload")
async def upload_comics(
    request: Request, name: str, folder: str = "", files: list[UploadFile] = File(...),
    user: User = Depends(require_admin),
) -> dict:
    library = get_library(request, name, user)
    target = library.absolute(folder) if folder else library.path
    target.mkdir(parents=True, exist_ok=True)
    stored = []
    for upload in files:
        destination = target / Path(upload.filename or "comic.cbz").name
        destination.write_bytes(await upload.read())
        stored.append(destination.name)
    library.update(folder)
    return {"uploaded": stored}


# --------------------------------------------------- online metadata sources
@router.get("/metadata/search")
def metadata_search(request: Request, query: str, source: str = "comicvine") -> list[dict]:
    api_key = get_registry(request).settings.get("comicvine_api_key", "")
    try:
        provider = metadata_sources.get_source(source, api_key)
        return provider.search(query)
    except metadata_sources.MetadataError as error:
        raise HTTPException(status_code=400, detail=str(error)) from error
    except Exception as error:  # noqa: BLE001 - network failures
        raise HTTPException(status_code=502, detail=str(error)) from error


@router.get("/metadata/issue/{issue_id}")
def metadata_issue(request: Request, issue_id: str, source: str = "comicvine") -> dict:
    api_key = get_registry(request).settings.get("comicvine_api_key", "")
    try:
        provider = metadata_sources.get_source(source, api_key)
        return provider.issue(issue_id)
    except metadata_sources.MetadataError as error:
        raise HTTPException(status_code=400, detail=str(error)) from error
    except Exception as error:  # noqa: BLE001
        raise HTTPException(status_code=502, detail=str(error)) from error


@router.post("/libraries/{name}/comics/{comic_id}/metadata/fetch")
def apply_online_metadata(
    request: Request, name: str, comic_id: int, payload: dict = Body(...)
) -> dict:
    """Download an issue from a provider and store it on the comic."""
    library = get_library(request, name)
    source = payload.get("source", "comicvine")
    api_key = get_registry(request).settings.get("comicvine_api_key", "")
    try:
        provider = metadata_sources.get_source(source, api_key)
        data = provider.issue(str(payload["issue_id"]))
    except metadata_sources.MetadataError as error:
        raise HTTPException(status_code=400, detail=str(error)) from error
    image_url = data.pop("image", None)
    library.update_metadata([comic_id], data)
    if image_url and payload.get("download_cover", True):
        try:
            import httpx

            response = httpx.get(image_url, timeout=20.0)
            if response.status_code == 200:
                library.set_custom_cover(comic_id, response.content)
        except Exception:  # noqa: BLE001 - cover download is optional
            pass
    return library.comic_row(comic_id)


def _media_type(path: Path, page: int) -> str:
    if path.suffix.lower() == ".pdf":
        return "image/png"
    return "image/jpeg"


def _cache_headers() -> dict:
    return {"Cache-Control": "public, max-age=86400"}


def not_found_handler(request: Request, exc: HTTPException) -> JSONResponse:
    return JSONResponse({"detail": exc.detail}, status_code=exc.status_code)
