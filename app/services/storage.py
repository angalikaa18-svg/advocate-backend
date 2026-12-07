from pathlib import Path

from app.connectors.base import ConnectorError
from app.core.config import settings


class S3Storage:
    def __init__(self, bucket: str, access_key_id: str, secret_access_key: str, endpoint_url: str = "", region: str = "ap-south-1"):
        self.bucket = (bucket or "").strip()
        self.access_key_id = (access_key_id or "").strip()
        self.secret_access_key = (secret_access_key or "").strip()
        self.endpoint_url = (endpoint_url or "").strip() or None
        self.region = region

    def _client(self):
        if not self.bucket or not self.access_key_id or not self.secret_access_key:
            raise ConnectorError("error", "Cloud storage bucket, accessKeyId, and secretAccessKey are required.")
        try:
            import boto3
        except ImportError as exc:
            raise ConnectorError("error", "boto3 is not installed.") from exc
        return boto3.client(
            "s3",
            aws_access_key_id=self.access_key_id,
            aws_secret_access_key=self.secret_access_key,
            region_name=self.region,
            endpoint_url=self.endpoint_url,
        )

    def test(self) -> dict:
        client = self._client()
        key = "_lexmarx_healthcheck.txt"
        try:
            client.put_object(Bucket=self.bucket, Key=key, Body=b"ok", ContentType="text/plain")
            obj = client.get_object(Bucket=self.bucket, Key=key)
            _ = obj["Body"].read()
            client.delete_object(Bucket=self.bucket, Key=key)
            return {"ok": True, "message": "Cloud storage connected."}
        except Exception as exc:
            raise ConnectorError("error", f"Cloud storage test failed: {exc}") from exc

    def put_bytes(self, key: str, data: bytes, content_type: str = "application/octet-stream") -> None:
        self._client().put_object(Bucket=self.bucket, Key=key, Body=data, ContentType=content_type)

    def signed_url(self, key: str, expires_in: int = 300) -> str:
        return self._client().generate_presigned_url(
            "get_object", Params={"Bucket": self.bucket, "Key": key}, ExpiresIn=expires_in
        )

    def delete(self, key: str) -> None:
        self._client().delete_object(Bucket=self.bucket, Key=key)


def local_path(stored_name: str) -> Path:
    return Path(settings.UPLOAD_DIR).resolve() / stored_name
