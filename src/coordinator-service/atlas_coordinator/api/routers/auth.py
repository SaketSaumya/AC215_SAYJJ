"""Owner: Saumya. Development sign-in for MS2 (one seeded user); Google sign-in and sessions come later."""

from fastapi import APIRouter, Depends

from atlas_coordinator.api.deps import User, current_user
from atlas_coordinator.api.schemas import DevLogin

router = APIRouter(prefix="/api/v1", tags=["auth"])


@router.post("/auth/dev-login")
async def dev_login(_: DevLogin, user: User = Depends(current_user)) -> User:
    return user


@router.get("/me")
async def me(user: User = Depends(current_user)) -> User:
    return user
