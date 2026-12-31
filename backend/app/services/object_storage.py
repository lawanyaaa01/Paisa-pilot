"""Private file storage on any S3-compatible service. Files are reached by signed links."""

from typing import TYPE_CHECKING

import boto3
from botocore.config import Config
from botocore.exceptions import BotoCoreError, ClientError
from fastapi.concurrency import run_in_threadpool

from app.config import Settings
from app.errors import ServiceUnavailableError

if TYPE_CHECKING:
    from types_boto3_s3.client import S3Client

LINK_SECONDS = 300
STORAGE_DOWN = "File storage is not available right now. Try again in a few minutes."


class ObjectStorage:
    def __init__(self, settings: Settings) -> None:
        self._bucket = settings.storage_bucket or ""
        self._client: S3Client | None = None
        if settings.is_storage_configured:
            key_id, secret = settings.storage_access_key_id, settings.storage_secret_access_key
            self._client = boto3.client(
                "s3",
                endpoint_url=settings.storage_endpoint_url,
                region_name=settings.storage_region,
                aws_access_key_id=key_id.get_secret_value() if key_id else None,
                aws_secret_access_key=secret.get_secret_value() if secret else None,
                config=Config(
                    connect_timeout=5,
                    read_timeout=15,
                    retries={"max_attempts": 3, "mode": "standard"},
                    signature_version="s3v4",
                ),
            )

    @property
    def is_configured(self) -> bool:
        return self._client is not None

    def _require_client(self) -> "S3Client":
        if self._client is None:
            raise ServiceUnavailableError("Receipt uploads are switched off on this server.")
        return self._client

    async def save(self, key: str, data: bytes, content_type: str) -> None:
        client = self._require_client()

        def upload() -> None:
            client.put_object(Bucket=self._bucket, Key=key, Body=data, ContentType=content_type)

        try:
            await run_in_threadpool(upload)
        except (BotoCoreError, ClientError) as error:
            raise ServiceUnavailableError(STORAGE_DOWN) from error

    async def signed_link(self, key: str) -> str:
        client = self._require_client()

        def sign() -> str:
            return client.generate_presigned_url(
                "get_object", Params={"Bucket": self._bucket, "Key": key}, ExpiresIn=LINK_SECONDS
            )

        return await run_in_threadpool(sign)

    async def delete(self, keys: list[str]) -> None:
        if not keys:
            return
        client = self._require_client()

        def remove() -> None:
            for key in keys:
                client.delete_object(Bucket=self._bucket, Key=key)

        try:
            await run_in_threadpool(remove)
        except (BotoCoreError, ClientError) as error:
            raise ServiceUnavailableError(STORAGE_DOWN) from error
