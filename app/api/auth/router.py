"""Authentication and refresh-token session endpoints."""

from uuid import UUID

from fastapi import APIRouter, Depends, Request, Response, status
from fastapi.responses import JSONResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config.settings import settings
from app.core.database.session import get_db
from app.core.exceptions.http import (
    RateLimitException,
    RefreshTokenReuseException,
    UnauthorizedException,
)
from app.core.security.client_ip import resolve_client_ip
from app.core.security.cookies import clear_refresh_cookie, set_refresh_cookie
from app.core.security.dependencies import CurrentUser
from app.core.security.origin import enforce_trusted_origin
from app.schemas.auth import LoginRequest, RegisterRequest, TokenResponse
from app.schemas.refresh_token import RefreshTokenSessionResponse
from app.schemas.user import UserResponse
from app.services.auth_service import AuthService, TokenPair

router = APIRouter(prefix="/auth", tags=["Authentication"])


def _client_ip(request: Request) -> str | None:
    value = resolve_client_ip(request, settings.TRUSTED_PROXIES)
    return None if value == "unknown" else value


def _token_response(tokens: TokenPair) -> TokenResponse:
    return TokenResponse(
        access_token=tokens.access_token,
        token_type=tokens.token_type,
        expires_in=tokens.expires_in,
    )


def _auth_error_response(
    exc: UnauthorizedException | RateLimitException,
    *,
    clear_cookie: bool = True,
) -> JSONResponse:
    response = JSONResponse(
        status_code=exc.status_code,
        content={"error": exc.detail},
        headers=exc.headers,
    )
    response.headers["Cache-Control"] = "no-store"
    if clear_cookie:
        clear_refresh_cookie(response)
    return response


@router.post(
    "/register", response_model=UserResponse, status_code=status.HTTP_201_CREATED
)
async def register(payload: RegisterRequest, db: AsyncSession = Depends(get_db)):
    return await AuthService(db).register(payload)


@router.post("/login", response_model=TokenResponse)
async def login(
    payload: LoginRequest,
    request: Request,
    response: Response,
    db: AsyncSession = Depends(get_db),
):
    enforce_trusted_origin(request)
    try:
        tokens = await AuthService(db).login(
            payload,
            user_agent=request.headers.get("user-agent"),
            ip_address=_client_ip(request),
        )
    except (UnauthorizedException, RateLimitException) as exc:
        return _auth_error_response(exc, clear_cookie=False)
    set_refresh_cookie(response, tokens.refresh_token)
    response.headers["Cache-Control"] = "no-store"
    return _token_response(tokens)


@router.post("/refresh", response_model=TokenResponse)
async def refresh(
    request: Request,
    response: Response,
    db: AsyncSession = Depends(get_db),
):
    enforce_trusted_origin(request)
    refresh_token = request.cookies.get(settings.REFRESH_COOKIE_NAME)
    if not refresh_token:
        return _auth_error_response(UnauthorizedException("Refresh token is missing"))

    try:
        tokens = await AuthService(db).refresh(
            refresh_token,
            user_agent=request.headers.get("user-agent"),
            ip_address=_client_ip(request),
        )
    except RefreshTokenReuseException as exc:
        # get_db() rolls back on exceptions, so commit the family revocation
        # explicitly before returning the 401 response.
        await db.commit()
        return _auth_error_response(exc)
    except UnauthorizedException as exc:
        return _auth_error_response(exc)

    set_refresh_cookie(response, tokens.refresh_token)
    response.headers["Cache-Control"] = "no-store"
    return _token_response(tokens)


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
async def logout(
    request: Request,
    db: AsyncSession = Depends(get_db),
) -> Response:
    enforce_trusted_origin(request)
    refresh_token = request.cookies.get(settings.REFRESH_COOKIE_NAME)
    if refresh_token:
        await AuthService(db).logout(refresh_token)
    response = Response(status_code=status.HTTP_204_NO_CONTENT)
    clear_refresh_cookie(response)
    return response


@router.post("/logout-all", status_code=status.HTTP_204_NO_CONTENT)
async def logout_all(
    request: Request,
    current_user: CurrentUser,
    db: AsyncSession = Depends(get_db),
) -> Response:
    enforce_trusted_origin(request)
    await AuthService(db).logout_all_devices(current_user.id)
    response = Response(status_code=status.HTTP_204_NO_CONTENT)
    clear_refresh_cookie(response)
    return response


@router.get("/sessions", response_model=list[RefreshTokenSessionResponse])
async def list_sessions(current_user: CurrentUser, db: AsyncSession = Depends(get_db)):
    return await AuthService(db).list_active_sessions(current_user.id)


@router.delete("/sessions/{token_id}", status_code=status.HTTP_204_NO_CONTENT)
async def revoke_session(
    token_id: UUID, current_user: CurrentUser, db: AsyncSession = Depends(get_db)
) -> Response:
    await AuthService(db).revoke_session(current_user.id, token_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/me", response_model=UserResponse)
async def current_account(current_user: CurrentUser):
    return current_user
