"""密碼雜湊與 JWT。"""

from datetime import UTC, datetime, timedelta

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError

from app.core.config import get_settings

# Argon2id：目前 OWASP 推薦的密碼雜湊演算法。刻意設計成「很慢、很吃記憶體」，
# 讓攻擊者拿到資料庫後也無法快速暴力破解。
_hasher = PasswordHasher()


def hash_password(password: str) -> str:
    return _hasher.hash(password)  # 結果內含隨機 salt，同一個密碼每次雜湊結果都不同


def verify_password(password: str, password_hash: str) -> bool:
    try:
        return _hasher.verify(password_hash, password)
    except VerifyMismatchError:
        return False


def create_access_token(user_id: int, role: str) -> str:
    settings = get_settings()
    now = datetime.now(UTC)
    payload = {
        "sub": str(user_id),  # subject：這個 token 屬於誰
        "role": role,
        "iat": now,  # issued at
        "exp": now + timedelta(minutes=settings.jwt_expire_minutes),  # 過期時間
    }
    return jwt.encode(
        payload, settings.jwt_secret.get_secret_value(), algorithm=settings.jwt_algorithm
    )


def decode_access_token(token: str) -> dict:
    """驗證簽章與過期時間；失敗會丟 jwt.PyJWTError。"""
    settings = get_settings()
    return jwt.decode(
        token,
        settings.jwt_secret.get_secret_value(),
        algorithms=[settings.jwt_algorithm],  # 明確指定，防止 alg=none 攻擊
        options={"require": ["sub", "exp"]},
    )
