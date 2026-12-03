"""Acceso a S3/MinIO con s3fs, configurado desde el perfil."""

from __future__ import annotations

from dataclasses import dataclass
from typing import BinaryIO

import s3fs

from ducto.config import StorageConfig


@dataclass(frozen=True)
class ObjectInfo:
    key: str  # relativa al bucket
    etag: str  # sin comillas
    size: int


class ObjectStore:
    def __init__(self, storage: StorageConfig):
        client_kwargs = {"region_name": storage.region}
        if storage.endpoint:
            client_kwargs["endpoint_url"] = storage.endpoint
        kwargs = {
            "client_kwargs": client_kwargs,
            # Sin caché de listados (un archivo republicado tiene que verse) ni instancia
            # compartida entre configuraciones.
            "use_listings_cache": False,
            "skip_instance_cache": True,
        }
        if storage.path_style:
            kwargs["config_kwargs"] = {"s3": {"addressing_style": "path"}}
        if storage.access_key and storage.secret_key:
            kwargs["key"] = storage.access_key
            kwargs["secret"] = storage.secret_key
        self._fs = s3fs.S3FileSystem(**kwargs)

    def list(self, bucket: str, pattern: str) -> list[ObjectInfo]:
        """Objetos de `bucket` que cumplen el glob `pattern` (relativo al bucket), por clave."""
        found = self._fs.glob(f"{bucket}/{pattern}", detail=True)
        infos = [
            ObjectInfo(
                key=path.split("/", 1)[1],
                etag=str(info.get("ETag", "")).strip('"'),
                size=int(info.get("size", 0)),
            )
            for path, info in found.items()
            if info.get("type") == "file"
        ]
        return sorted(infos, key=lambda o: o.key)

    def open(self, bucket: str, key: str) -> BinaryIO:
        return self._fs.open(f"{bucket}/{key}", "rb")

    def read(self, bucket: str, key: str) -> bytes:
        return self._fs.cat_file(f"{bucket}/{key}")

    def open_write(self, bucket: str, key: str) -> BinaryIO:
        """Escritura en streaming (multipart en S3: el objeto aparece al cerrar)."""
        return self._fs.open(f"{bucket}/{key}", "wb")

    def put(self, bucket: str, key: str, data: bytes) -> None:
        self._fs.pipe_file(f"{bucket}/{key}", data)

    def copy(self, src_bucket: str, src_key: str, dst_bucket: str, dst_key: str) -> None:
        """Copia del lado del servidor."""
        self._fs.copy(f"{src_bucket}/{src_key}", f"{dst_bucket}/{dst_key}")

    def delete_prefix(self, bucket: str, prefix: str) -> None:
        try:
            self._fs.rm(f"{bucket}/{prefix}", recursive=True)
        except FileNotFoundError:
            pass
