"""Gestion des utilisateurs.

- admin      : gère les comptes « user »
- superadmin : gère tous les comptes
"""

from fastapi import APIRouter, HTTPException, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from app.api.deps import AdminUser, DbSession
from app.core.security import hash_password
from app.models.user import User, UserRole
from app.schemas.user import UserCreate, UserOut, UserUpdate

router = APIRouter(prefix="/admin/users", tags=["admin: utilisateurs"])


def _can_manage(actor: User, role: UserRole) -> bool:
    return actor.role == UserRole.SUPERADMIN or role == UserRole.USER


@router.get("", response_model=list[UserOut])
async def list_users(db: DbSession, _: AdminUser) -> list[User]:
    return list((await db.scalars(select(User).order_by(User.id))).all())


@router.post("", response_model=UserOut, status_code=status.HTTP_201_CREATED)
async def create_user(payload: UserCreate, db: DbSession, actor: AdminUser) -> User:
    if not _can_manage(actor, payload.role):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Tu ne peux pas créer un compte avec ce rôle.")
    user = User(
        email=payload.email.strip().lower(),
        full_name=payload.full_name,
        hashed_password=hash_password(payload.password),
        role=payload.role,
    )
    db.add(user)
    try:
        await db.commit()
    except IntegrityError as exc:
        await db.rollback()
        raise HTTPException(status.HTTP_409_CONFLICT, "Cet email est déjà utilisé.") from exc
    await db.refresh(user)
    return user


@router.patch("/{user_id}", response_model=UserOut)
async def update_user(user_id: int, payload: UserUpdate, db: DbSession, actor: AdminUser) -> User:
    user = await db.get(User, user_id)
    if user is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Utilisateur introuvable.")
    if not _can_manage(actor, user.role) or (payload.role and not _can_manage(actor, payload.role)):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Droits insuffisants pour ce compte.")
    if user.id == actor.id and (
        (payload.role and payload.role != user.role) or payload.is_active is False
    ):
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST, "Tu ne peux pas changer ton propre rôle ni te désactiver."
        )

    if payload.full_name is not None:
        user.full_name = payload.full_name
    if payload.role is not None:
        user.role = payload.role
    if payload.is_active is not None:
        user.is_active = payload.is_active
    if payload.password:
        user.hashed_password = hash_password(payload.password)
    await db.commit()
    await db.refresh(user)
    return user
