"""Copy existing local uploads to S3-compatible Cloud storage, verify each copy, and keep local files."""
import json
from pathlib import Path

from sqlalchemy import select

from app.core.config import settings
from app.core.security import decrypt_secret
from app.db.session import SessionLocal
from app.models import Connection
from app.services.storage import S3Storage


def main() -> None:
    with SessionLocal() as db:
        conn = db.scalar(select(Connection).where(Connection.name == "Cloud storage"))
        if not conn or conn.status != "Connected":
            raise RuntimeError("Cloud storage connection must be Connected before migrating.")
        cfg = json.loads(decrypt_secret(conn.config_encrypted))
    storage = S3Storage(cfg.get("bucket", ""), cfg.get("accessKeyId", ""), cfg.get("secretAccessKey", ""))
    s3 = storage._client()

    upload_dir = Path(settings.UPLOAD_DIR).resolve()
    copied = 0
    for path in upload_dir.iterdir():
        if not path.is_file() or path.name == ".gitkeep":
            continue
        data = path.read_bytes()
        storage.put_bytes(path.name, data)
        head = s3.head_object(Bucket=storage.bucket, Key=path.name)
        if head["ContentLength"] != len(data):
            raise RuntimeError(f"Size mismatch for {path.name}")
        copied += 1
    print(f"Verified and copied {copied} file(s) to {storage.bucket}. Local files kept.")


if __name__ == "__main__":
    main()
