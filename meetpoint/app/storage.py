"""Where recordings live. 'local' = a folder on the server; 's3' = any S3-compatible bucket
(Cloudflare R2, Backblaze B2, Hetzner Object Storage, Wasabi, MinIO, AWS S3)."""
import os
import shutil
from pathlib import Path

from .config import settings


class StorageError(RuntimeError):
    pass


def _s3():
    import boto3

    c = settings.s3
    if not (c["bucket"] and c["key"] and c["secret"]):
        raise StorageError("S3 не налаштовано (S3_BUCKET / S3_ACCESS_KEY / S3_SECRET_KEY)")
    return boto3.client("s3", endpoint_url=c["endpoint"] or None, aws_access_key_id=c["key"],
                        aws_secret_access_key=c["secret"], region_name=c["region"]), c["bucket"]


def local_path(key: str) -> Path:
    root = Path(settings.media_dir).resolve()
    p = (root / key).resolve()
    if root not in p.parents:
        raise StorageError("Недопустимий шлях")
    return p


def put(src: str, key: str, content_type: str) -> int:
    """Store a file under `key`; returns its size in bytes."""
    size = os.path.getsize(src)
    if settings.storage_backend == "s3":
        client, bucket = _s3()
        client.upload_file(src, bucket, key, ExtraArgs={"ContentType": content_type})
    else:
        dst = local_path(key)
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(src, dst)
    return size


def url(key: str) -> str:
    if settings.storage_backend == "s3":
        client, bucket = _s3()
        return client.generate_presigned_url("get_object", Params={"Bucket": bucket, "Key": key}, ExpiresIn=6 * 3600)
    return f"/media/{key}"


def delete(key: str) -> None:
    if not key:
        return
    if settings.storage_backend == "s3":
        client, bucket = _s3()
        client.delete_object(Bucket=bucket, Key=key)
    else:
        p = local_path(key)
        if p.exists():
            p.unlink()
