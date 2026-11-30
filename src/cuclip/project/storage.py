"""Atomic project.json persistence, project-relative asset folders, and media relinking."""

from __future__ import annotations

import json
import os
import shutil
import tempfile
from pathlib import Path
from typing import Optional

from .models import Project


class ProjectStorage:
    """Manages a CuClip project folder with atomic JSON saves and project-relative audio/asset storage."""

    PROJECT_FILENAME = "project.json"

    def __init__(self, project_dir: Path) -> None:
        self.project_dir = Path(project_dir).resolve()
        self.ensure_dirs()

    @property
    def project_file(self) -> Path:
        return self.project_dir / self.PROJECT_FILENAME

    @property
    def backup_file(self) -> Path:
        return self.project_dir / f"{self.PROJECT_FILENAME}.bak"

    @property
    def tts_dir(self) -> Path:
        return self.project_dir / "audio" / "tts"

    @property
    def recorded_dir(self) -> Path:
        return self.project_dir / "audio" / "recorded"

    @property
    def imported_dir(self) -> Path:
        return self.project_dir / "audio" / "imported"

    @property
    def assets_dir(self) -> Path:
        return self.project_dir / "assets"

    def ensure_dirs(self) -> None:
        for d in [self.project_dir, self.tts_dir, self.recorded_dir, self.imported_dir, self.assets_dir]:
            d.mkdir(parents=True, exist_ok=True)

    def to_relative_path(self, path: Path) -> str:
        """Convert path inside project_dir to portable forward-slash relative path, otherwise absolute string."""
        resolved = Path(path).resolve()
        try:
            rel = resolved.relative_to(self.project_dir)
            return rel.as_posix()
        except ValueError:
            return str(resolved)

    def resolve_path(self, ref: str) -> Path:
        """Resolve a project-relative or absolute path string."""
        if not ref:
            return Path("")
        p = Path(ref)
        if p.is_absolute():
            return p
        return (self.project_dir / p).resolve()

    def copy_into_subdir(self, source: Path, category: str, target_name: Optional[str] = None) -> str:
        """Copy an audio/asset file into a project-relative folder and return its relative path."""
        src = Path(source).resolve()
        dest_dir = {
            "tts": self.tts_dir,
            "recorded": self.recorded_dir,
            "imported": self.imported_dir,
            "assets": self.assets_dir,
        }.get(category, self.assets_dir)
        dest_dir.mkdir(parents=True, exist_ok=True)
        name = target_name or src.name
        dest = dest_dir / name
        if dest.resolve() != src:
            counter = 1
            stem = dest.stem
            suffix = dest.suffix
            while dest.exists():
                dest = dest_dir / f"{stem}_{counter}{suffix}"
                counter += 1
            shutil.copy2(src, dest)
        return self.to_relative_path(dest)

    def save(self, project: Project) -> Path:
        """Atomically save project.json, preserving the previous valid file if writing fails."""
        self.ensure_dirs()
        payload = json.dumps(project.to_dict(), ensure_ascii=False, indent=2)
        target = self.project_file

        # Write to temporary file in same directory so os.replace is atomic on Windows/NTFS
        fd, tmp_name = tempfile.mkstemp(prefix=".project_", suffix=".tmp", dir=str(self.project_dir))
        tmp_path = Path(tmp_name)
        try:
            with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as fh:
                fh.write(payload)
                fh.flush()
                os.fsync(fh.fileno())
            # Keep a backup copy of the previous valid project before replacing
            if target.exists():
                try:
                    shutil.copy2(target, self.backup_file)
                except OSError:
                    pass
            os.replace(tmp_path, target)
        except Exception:
            if tmp_path.exists():
                try:
                    tmp_path.unlink()
                except OSError:
                    pass
            raise
        return target

    @classmethod
    def load(cls, path: Path) -> tuple["ProjectStorage", Project]:
        """Load project from either a project directory or a project.json file path."""
        p = Path(path).resolve()
        if p.is_dir():
            storage = cls(p)
            file_path = storage.project_file
        else:
            storage = cls(p.parent)
            file_path = p

        if not file_path.exists():
            raise FileNotFoundError(f"Project file not found: {file_path}")

        raw = file_path.read_text(encoding="utf-8")
        data = json.loads(raw)
        project = Project.from_dict(data)
        return storage, project

    def source_media_exists(self, project: Project) -> bool:
        if not project.sourceMedia:
            return False
        resolved = self.resolve_path(project.sourceMedia)
        return resolved.exists() and resolved.is_file()

    def relink_source_media(self, project: Project, new_media_path: Path) -> None:
        """Relink moved source media without touching the original file."""
        resolved = Path(new_media_path).resolve()
        if not resolved.exists():
            raise FileNotFoundError(f"Media file does not exist: {resolved}")
        project.sourceMedia = self.to_relative_path(resolved)
