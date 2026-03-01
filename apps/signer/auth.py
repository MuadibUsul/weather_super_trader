from __future__ import annotations

from fastapi import Header, HTTPException, status


def verify_bearer_token(authorization: str | None, expected_token: str) -> str:
    if not authorization:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="missing authorization header")
    prefix = "Bearer "
    if not authorization.startswith(prefix):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="invalid authorization scheme")
    token = authorization[len(prefix) :].strip()
    if token != expected_token:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="invalid token")
    return token


async def token_auth_dependency(
    authorization: str | None = Header(default=None),
) -> str:
    # This function is replaced with app-specific closure in create_app().
    if authorization is None:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="missing authorization header")
    return authorization

