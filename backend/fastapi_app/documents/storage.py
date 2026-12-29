"""Private non-public local file storage with path-traversal protection."""

from pathlib import Path
import uuid

from config import Config

from ..core.errors import ForbiddenError, NotFoundError


class PrivateStorage:
    """Stores campaign documents outside any public/static HTTP directory."""

    def __init__(self, base_dir: str | Path | None = None):
        self.base_dir = Path(base_dir or Config.PRIVATE_UPLOAD_DIR).resolve()
        self.base_dir.mkdir(parents=True, exist_ok=True)

    def resolve_safe_path(self, storage_key: str) -> Path:
        """Resolve a storage key strictly inside base_dir, rejecting path traversal."""
        cleaned = str(storage_key or "").lstrip("/\\")
        if not cleaned or ".." in Path(cleaned).parts:
            raise ForbiddenError("Invalid document storage path.")
        candidate = (self.base_dir / cleaned).resolve()
        if not candidate.is_relative_to(self.base_dir):
            raise ForbiddenError("Access outside private storage directory is forbidden.")
        return candidate

    def save_bytes(self, campaign_id: int, ext: str, data: bytes) -> str:
        safe_ext = ext if ext.startswith(".") else f".{ext}"
        rel_key = f"campaigns/{int(campaign_id)}/{uuid.uuid4().hex}{safe_ext.lower()}"
        target = self.resolve_safe_path(rel_key)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
        return rel_key

    def read_bytes(self, storage_key: str) -> bytes:
        target = self.resolve_safe_path(storage_key)
        if not target.is_file():
            raise NotFoundError("Stored document file is missing.")
        return target.read_bytes()

    def delete(self, storage_key: str) -> None:
        target = self.resolve_safe_path(storage_key)
        if target.is_file():
            target.unlink()
