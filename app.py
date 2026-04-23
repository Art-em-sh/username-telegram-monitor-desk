from __future__ import annotations

import logging
import os
import tempfile
from pathlib import Path

from aiohttp import web

from database import Database


BASE_DIR = Path(__file__).resolve().parent
STATIC_DIR = BASE_DIR / "static"
DEFAULT_DB_PATH = BASE_DIR / "data" / "signal_desk.sqlite3"


class ApiError(Exception):
    def __init__(self, message: str, status: int = 400) -> None:
        super().__init__(message)
        self.message = message
        self.status = status


@web.middleware
async def error_middleware(request: web.Request, handler):
    try:
        return await handler(request)
    except ApiError as exc:
        return web.json_response({"ok": False, "error": exc.message}, status=exc.status)
    except web.HTTPException:
        raise
    except Exception:
        logging.exception("Unhandled request error for %s", request.path)
        return web.json_response({"ok": False, "error": "Internal server error"}, status=500)


def create_app() -> web.Application:
    database, db_path, fallback_used = create_database_with_fallback()

    app = web.Application(middlewares=[error_middleware])
    app["db"] = database
    app["db_path"] = db_path
    app["db_fallback_used"] = fallback_used

    app.router.add_get("/", handle_index)
    app.router.add_get("/api/health", handle_health)
    app.router.add_get("/api/bootstrap", handle_bootstrap)
    app.router.add_post("/api/accounts", handle_create_account)
    app.router.add_post("/api/sources", handle_create_source)
    app.router.add_post("/api/keyword-groups", handle_create_keyword_group)
    app.router.add_put("/api/context", handle_update_context)
    app.router.add_put("/api/settings", handle_update_settings)
    app.router.add_post("/api/messages/{message_id:\\d+}/approve", handle_approve_message)
    app.router.add_post("/api/messages/{message_id:\\d+}/reject", handle_reject_message)
    app.router.add_post("/api/messages/{message_id:\\d+}/irrelevant", handle_irrelevant_message)
    app.router.add_static("/static/", STATIC_DIR)
    return app


def get_db(request: web.Request) -> Database:
    return request.app["db"]


def resolve_database_path() -> Path:
    configured = os.getenv("SIGNAL_DESK_DB_PATH") or os.getenv("DB_PATH")
    return Path(configured) if configured else DEFAULT_DB_PATH


def create_database_with_fallback() -> tuple[Database, Path, bool]:
    primary_path = resolve_database_path()
    try:
        database = Database(primary_path)
        database.initialize()
        logging.info("Database initialized at %s", primary_path)
        return database, primary_path, False
    except Exception:
        fallback_path = Path(tempfile.gettempdir()) / "signal_desk.sqlite3"
        logging.exception("Primary database initialization failed at %s. Falling back to %s", primary_path, fallback_path)
        database = Database(fallback_path)
        database.initialize()
        logging.info("Fallback database initialized at %s", fallback_path)
        return database, fallback_path, True


async def read_json(request: web.Request) -> dict:
    try:
        payload = await request.json()
    except Exception as exc:
        raise ApiError("Некорректный JSON в запросе.") from exc
    if not isinstance(payload, dict):
        raise ApiError("Ожидался JSON-объект.")
    return payload


def ok(data) -> web.Response:
    return web.json_response({"ok": True, "data": data})


async def handle_index(_: web.Request) -> web.FileResponse:
    return web.FileResponse(STATIC_DIR / "index.html")


async def handle_health(request: web.Request) -> web.Response:
    static_index_exists = (STATIC_DIR / "index.html").exists()
    try:
        get_db(request).ping()
    except Exception:
        logging.exception("Healthcheck database ping failed.")
        raise web.HTTPServiceUnavailable(
            text='{"ok": false, "error": "database unavailable"}',
            content_type="application/json",
        )
    if not static_index_exists:
        raise web.HTTPServiceUnavailable(
            text='{"ok": false, "error": "static index missing"}',
            content_type="application/json",
        )
    return ok(
        {
            "status": "ok",
            "dbPath": str(request.app["db_path"]),
            "dbFallbackUsed": request.app["db_fallback_used"],
        }
    )


async def handle_bootstrap(request: web.Request) -> web.Response:
    return ok(get_db(request).get_bootstrap())


async def handle_create_account(request: web.Request) -> web.Response:
    payload = await read_json(request)
    label = (payload.get("label") or "").strip()
    phone_number = (payload.get("phoneNumber") or "").strip()
    if not label or not phone_number:
        raise ApiError("Для аккаунта нужны label и phoneNumber.")
    get_db(request).create_account(label, phone_number)
    return ok(get_db(request).get_bootstrap())


async def handle_create_source(request: web.Request) -> web.Response:
    payload = await read_json(request)
    title = (payload.get("title") or "").strip()
    url = (payload.get("url") or "").strip()
    source_type = (payload.get("type") or "").strip()
    notes = (payload.get("notes") or "").strip()
    keyword_group_ids = payload.get("keywordGroupIds") or []
    if not title or not url or source_type not in {"chat", "channel", "comments"}:
        raise ApiError("Для источника нужны title, url и корректный type.")
    get_db(request).create_source(title, url, source_type, [int(value) for value in keyword_group_ids], notes)
    return ok(get_db(request).get_bootstrap())


async def handle_create_keyword_group(request: web.Request) -> web.Response:
    payload = await read_json(request)
    name = (payload.get("name") or "").strip()
    description = (payload.get("description") or "").strip()
    if not name:
        raise ApiError("Название группы ключей обязательно.")
    get_db(request).create_keyword_group(
        name,
        description,
        payload.get("keywords") or [],
        payload.get("exactKeywords") or [],
        payload.get("negativeKeywords") or [],
        bool(payload.get("morphologyEnabled", True)),
    )
    return ok(get_db(request).get_bootstrap())


async def handle_update_context(request: web.Request) -> web.Response:
    payload = await read_json(request)
    required = ["productDescription", "toneOfVoice", "rules", "goodExamples", "badExamples"]
    if any(not str(payload.get(key, "")).strip() for key in required):
        raise ApiError("Все поля AI-контекста обязательны.")
    get_db(request).update_ai_context(payload)
    return ok(get_db(request).get_bootstrap())


async def handle_update_settings(request: web.Request) -> web.Response:
    payload = await read_json(request)
    required = ["workspaceName", "monitorOnly", "allowDirectMessages", "minDispatchDelaySeconds", "maxMessagesPerHour", "maxMessagesPerDay"]
    if any(key not in payload for key in required):
        raise ApiError("Не хватает полей для обновления настроек.")
    get_db(request).update_settings(payload)
    return ok(get_db(request).get_bootstrap())


async def handle_approve_message(request: web.Request) -> web.Response:
    payload = await read_json(request)
    account_id = payload.get("accountId")
    final_text = payload.get("finalText") or ""
    draft_variant = payload.get("draftVariant") or "neutral"
    if account_id is None:
        raise ApiError("Нужно выбрать аккаунт для отправки.")
    try:
        get_db(request).approve_message(int(request.match_info["message_id"]), int(account_id), str(draft_variant), str(final_text))
    except ValueError as exc:
        raise ApiError(str(exc))
    return ok(get_db(request).get_bootstrap())


async def handle_reject_message(request: web.Request) -> web.Response:
    payload = await read_json(request)
    try:
        get_db(request).reject_message(int(request.match_info["message_id"]), payload.get("reason"))
    except ValueError as exc:
        raise ApiError(str(exc))
    return ok(get_db(request).get_bootstrap())


async def handle_irrelevant_message(request: web.Request) -> web.Response:
    payload = await read_json(request)
    try:
        get_db(request).mark_irrelevant(int(request.match_info["message_id"]), payload.get("note"))
    except ValueError as exc:
        raise ApiError(str(exc))
    return ok(get_db(request).get_bootstrap())


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s | %(levelname)s | %(message)s")
    # Railway and similar platforms provide PORT dynamically and expect binding on 0.0.0.0.
    host = os.getenv("SIGNAL_DESK_HOST") or os.getenv("HOST") or "0.0.0.0"
    port = int(os.getenv("PORT") or os.getenv("SIGNAL_DESK_PORT") or "8091")
    logging.info("Starting Signal Desk on %s:%s using requested db=%s", host, port, resolve_database_path())
    web.run_app(
        create_app(),
        host=host,
        port=port,
    )
