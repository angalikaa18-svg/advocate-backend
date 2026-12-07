"""Re-encrypt Connection.config_encrypted values from an old key to settings.ENCRYPTION_KEY.

Usage:
  python -m app.rekey --old-key <old_fernet_key>
  python -m app.rekey --legacy-secret <old_secret_key>
"""
import argparse
import base64
import hashlib

from cryptography.fernet import Fernet
from sqlalchemy import select

from app.core.security import encrypt_secret
from app.db.session import SessionLocal
from app.models import Connection


def main() -> None:
    parser = argparse.ArgumentParser(description="Re-encrypt Connection.config_encrypted values.")
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--old-key", help="Previous Fernet ENCRYPTION_KEY")
    group.add_argument("--legacy-secret", help="Legacy SECRET_KEY used to derive the previous Fernet key")
    args = parser.parse_args()

    if args.old_key:
        old_fernet = Fernet(args.old_key.encode("utf-8"))
    else:
        derived = base64.urlsafe_b64encode(hashlib.sha256(args.legacy_secret.encode("utf-8")).digest())
        old_fernet = Fernet(derived)

    updated = 0
    with SessionLocal() as db:
        for conn in db.scalars(select(Connection)).all():
            if not conn.config_encrypted:
                continue
            plaintext = old_fernet.decrypt(conn.config_encrypted.encode("utf-8")).decode("utf-8")
            conn.config_encrypted = encrypt_secret(plaintext)
            updated += 1
        db.commit()
    print(f"Re-encrypted {updated} connection(s).")


if __name__ == "__main__":
    main()
