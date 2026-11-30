# routers/admin.py — Администрирование пользователей.
# Список пользователей, поиск по логину (email), фильтр по роли,
# блокировка/разблокировка и смена роли. Доступно только администратору.
from urllib.parse import urlencode

from fastapi import APIRouter, Depends, Form, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.templating import Jinja2Templates
from sqlalchemy.orm import Session

from database import get_db
from models import Chat, User
from routers.chats import get_base_context
from services.auth_service import require_admin

router = APIRouter(prefix="/admin", tags=["admin"])
templates = Jinja2Templates(directory="templates")

ROLE_LABELS = {
    "employee": "Сотрудник",
    "teamlead": "Тимлид",
    "admin": "Администратор",
}
VALID_ROLES = tuple(ROLE_LABELS.keys())
ROLE_FILTERS = ("all",) + VALID_ROLES

USER_NOT_FOUND_MESSAGE = "Пользователь не найден"
STATUS_ERROR_MESSAGE = "Не удалось изменить статус пользователя, попробуйте ещё раз"
ROLE_ERROR_MESSAGE = "Не удалось изменить роль пользователя, попробуйте ещё раз"
LAST_ADMIN_MESSAGE = "Нельзя понизить роль последнего администратора"
SEARCH_LENGTH_MESSAGE = "Поиск должен содержать от 2 до 100 символов"


def _redirect_url(
    q: str = "",
    role_filter: str = "all",
    error: str | None = None,
    message: str | None = None,
) -> str:
    params: dict[str, str] = {}
    if q:
        params["q"] = q
    if role_filter and role_filter != "all":
        params["role"] = role_filter
    if error:
        params["error"] = error
    if message:
        params["message"] = message

    query = urlencode(params)
    return f"/admin/users?{query}" if query else "/admin/users"


@router.get("/users", response_class=HTMLResponse)
async def users_page(
    request: Request,
    q: str = "",
    role: str = "all",
    error: str | None = None,
    message: str | None = None,
    user: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    q = (q or "").strip()
    role_filter = role if role in ROLE_FILTERS else "all"
    error_text = error

    query = db.query(User)
    if q:
        if len(q) < 2 or len(q) > 100:
            error_text = error_text or SEARCH_LENGTH_MESSAGE
        else:
            query = query.filter(User.email.ilike(f"%{q}%"))
    if role_filter != "all":
        query = query.filter(User.role == role_filter)

    users = query.order_by(User.id.asc()).all()
    if q and 2 <= len(q) <= 100 and not users and not error_text:
        error_text = USER_NOT_FOUND_MESSAGE

    return templates.TemplateResponse("users.html", {
        "request": request,
        "user": user,
        "users": users,
        "q": q,
        "role_filter": role_filter,
        "role_labels": ROLE_LABELS,
        "error": error_text,
        "message": message,
        **get_base_context(db, user),
    })


@router.post("/users/{user_id}/block")
async def block_user(
    user_id: int,
    q: str = Form(""),
    role_filter: str = Form("all"),
    user: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    target = db.get(User, user_id)
    if not target:
        return RedirectResponse(
            url=_redirect_url(q, role_filter, error=USER_NOT_FOUND_MESSAGE),
            status_code=303,
        )

    # Идемпотентно: повторная блокировка возвращает актуальный статус без ошибки.
    if target.is_blocked:
        return RedirectResponse(
            url=_redirect_url(q, role_filter, message=f"Пользователь {target.email} уже заблокирован"),
            status_code=303,
        )

    try:
        target.is_blocked = True
        db.commit()
    except Exception:
        db.rollback()
        return RedirectResponse(
            url=_redirect_url(q, role_filter, error=STATUS_ERROR_MESSAGE),
            status_code=303,
        )

    return RedirectResponse(
        url=_redirect_url(q, role_filter, message=f"Пользователь {target.email} заблокирован"),
        status_code=303,
    )


@router.post("/users/{user_id}/unblock")
async def unblock_user(
    user_id: int,
    q: str = Form(""),
    role_filter: str = Form("all"),
    user: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    target = db.get(User, user_id)
    if not target:
        return RedirectResponse(
            url=_redirect_url(q, role_filter, error=USER_NOT_FOUND_MESSAGE),
            status_code=303,
        )

    if not target.is_blocked:
        return RedirectResponse(
            url=_redirect_url(q, role_filter, message=f"Пользователь {target.email} уже активен"),
            status_code=303,
        )

    try:
        target.is_blocked = False
        db.commit()
    except Exception:
        db.rollback()
        return RedirectResponse(
            url=_redirect_url(q, role_filter, error=STATUS_ERROR_MESSAGE),
            status_code=303,
        )

    return RedirectResponse(
        url=_redirect_url(q, role_filter, message=f"Пользователь {target.email} разблокирован"),
        status_code=303,
    )


@router.post("/users/{user_id}/role")
async def change_user_role(
    user_id: int,
    new_role: str = Form(...),
    q: str = Form(""),
    role_filter: str = Form("all"),
    user: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    target = db.get(User, user_id)
    if not target:
        return RedirectResponse(
            url=_redirect_url(q, role_filter, error=USER_NOT_FOUND_MESSAGE),
            status_code=303,
        )

    if new_role not in VALID_ROLES:
        return RedirectResponse(
            url=_redirect_url(q, role_filter, error=ROLE_ERROR_MESSAGE),
            status_code=303,
        )

    if target.role == new_role:
        return RedirectResponse(
            url=_redirect_url(
                q,
                role_filter,
                message=f"Роль пользователя {target.email} уже {ROLE_LABELS[new_role].lower()}",
            ),
            status_code=303,
        )

    # Нельзя оставить систему без администраторов.
    if target.role == "admin" and new_role != "admin":
        admin_count = db.query(User).filter(User.role == "admin").count()
        if admin_count <= 1:
            return RedirectResponse(
                url=_redirect_url(q, role_filter, error=LAST_ADMIN_MESSAGE),
                status_code=303,
            )

    try:
        old_role = target.role
        target.role = new_role

        # Тимлид-создатель при понижении до сотрудника теряет права создателя:
        # командные чаты остаются, но переходят действующему администратору.
        if old_role == "teamlead" and new_role == "employee":
            db.query(Chat).filter(
                Chat.created_by == target.id,
                Chat.type == "team",
            ).update({Chat.created_by: user.id}, synchronize_session=False)

        db.commit()
    except Exception:
        db.rollback()
        return RedirectResponse(
            url=_redirect_url(q, role_filter, error=ROLE_ERROR_MESSAGE),
            status_code=303,
        )

    return RedirectResponse(
        url=_redirect_url(
            q,
            role_filter,
            message=f"Роль пользователя {target.email} изменена на {ROLE_LABELS[new_role]}",
        ),
        status_code=303,
    )
