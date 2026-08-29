"""Authentication endpoints: register, login, current user."""

from fastapi import APIRouter, Depends, Request, Response, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.dependencies.auth import get_current_user
from app.core.config import Settings, get_settings
from app.core.request_id import get_request_id
from app.db.models.user import User
from app.db.session import get_session
from app.schemas.auth import AuthSuccessEnvelope, LoginRequest, RegisterRequest
from app.schemas.common import SuccessEnvelope
from app.schemas.user import UserOut
from app.services.auth_service import AuthService

router = APIRouter(prefix="/api/v1/auth", tags=["auth"])


def _token_headers(response: Response) -> None:
    response.headers["Cache-Control"] = "no-store"
    response.headers["Pragma"] = "no-cache"


@router.post(
    "/register",
    response_model=AuthSuccessEnvelope,
    status_code=status.HTTP_201_CREATED,
)
async def register(
    body: RegisterRequest,
    response: Response,
    request: Request,
    session: AsyncSession = Depends(get_session),
    settings: Settings = Depends(get_settings),
) -> AuthSuccessEnvelope:
    service = AuthService(session, settings)
    token_user = await service.register(
        email=body.email, phone=body.phone, password=body.password
    )
    _token_headers(response)
    return AuthSuccessEnvelope(data=token_user, request_id=get_request_id(request))


@router.post("/login", response_model=AuthSuccessEnvelope)
async def login(
    body: LoginRequest,
    response: Response,
    request: Request,
    session: AsyncSession = Depends(get_session),
    settings: Settings = Depends(get_settings),
) -> AuthSuccessEnvelope:
    service = AuthService(session, settings)
    token_user = await service.login(body.account, body.password)
    _token_headers(response)
    return AuthSuccessEnvelope(data=token_user, request_id=get_request_id(request))


@router.get("/me", response_model=SuccessEnvelope[UserOut])
async def me(
    request: Request,
    user: User = Depends(get_current_user),
) -> SuccessEnvelope[UserOut]:
    return SuccessEnvelope(data=UserOut.from_user(user), request_id=get_request_id(request))
