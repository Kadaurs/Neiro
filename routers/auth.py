# routers/auth.py — Вход и выход из системы.
# Отвечает за страницу /login (форма входа), проверку пароля, выдачу cookie с токеном
# и выход (/logout, стирает cookie).
from fastapi import APIRouter, Depends, Form, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.templating import Jinja2Templates
from sqlalchemy.orm import Session
from datetime import datetime

from database import get_db
from models import User
from services.auth_service import (
    BLOCKED_MESSAGE,
    clear_auth_cookie,
    create_access_token,
    set_auth_cookie,
    verify_password,
)

router = APIRouter()
templates = Jinja2Templates(directory="templates")


@router.get("/login", response_class=HTMLResponse)
async def login_page(request: Request):
    blocked = request.query_params.get("blocked") == "1"
    return templates.TemplateResponse(
        "login.html",
        {"request": request, "error": BLOCKED_MESSAGE if blocked else None},
    )


@router.post("/login", response_class=HTMLResponse)
async def login_submit(
    request: Request,
    email: str = Form(...),
    password: str = Form(...),
    db: Session = Depends(get_db),
):
    user = db.query(User).filter(User.email == email).first()
    if not user or not verify_password(password, user.hashed_password):
        return templates.TemplateResponse(
            "login.html",
            {"request": request, "error": "Неверный логин или пароль"},
            status_code=400,
        )

    if getattr(user, "is_blocked", False):
        return templates.TemplateResponse(
            "login.html",
            {"request": request, "error": BLOCKED_MESSAGE},
            status_code=403,
        )

    now = datetime.utcnow()
    user.last_activity_at = now
    user.last_login_at = now
    db.commit()

    token = create_access_token(user.id)
    response = RedirectResponse(url="/", status_code=303)
    set_auth_cookie(response, token)
    return response


@router.get("/logout")
async def logout():
    response = RedirectResponse(url="/login", status_code=303)
    clear_auth_cookie(response)
    return response