"""Share identical report resources within one paper using replaceable hard links."""
from hashlib import file_digest, sha256
import os
from pathlib import Path
import re
import secrets
import stat


MAX_ORPHAN_BYTES = 128 * 1024 * 1024


def prune_resources(directory):
    """Bound unreferenced copies. Never unlink a live report or an unverified file."""
    root = next((p for p in directory.absolute().parents if p.name == '.latex-review'), None)
    if root is None:
        return
    cache = root / 'resource-cache'
    if not cache.is_dir() or any(p.is_symlink() for p in (cache, *cache.parents)):
        return
    try:
        orphans = []
        for entry in cache.iterdir():
            if not re.fullmatch('[a-f0-9]{64}', entry.name):
                continue
            info = entry.lstat()
            if info.st_nlink == 1 and stat.S_ISREG(info.st_mode):
                orphans.append((info.st_mtime_ns, entry, info))
        size = sum(info.st_size for _, _, info in orphans)
        for _, entry, info in sorted(orphans):
            if size <= MAX_ORPHAN_BYTES:
                break
            with os.fdopen(os.open(entry, os.O_RDONLY | os.O_NOFOLLOW), 'rb') as stream:
                if file_digest(stream, 'sha256').hexdigest() != entry.name:
                    continue
            current = entry.lstat()
            if current.st_nlink == 1 and current.st_ino == info.st_ino and current.st_ctime_ns == info.st_ctime_ns:
                entry.unlink()
                size -= info.st_size
    except OSError:
        pass  # Concurrent maintenance and read-only projects must not block a build.


def link_cached(path, parent_fd, *, source, content):
    """Link a verified cache hit directly into the private staging directory."""
    root = next((p for p in path.absolute().parents if p.name == '.latex-review'), None)
    if root is None or (content is None and source is None):
        return False
    cache = root / 'resource-cache'
    if not cache.is_dir() or any(p.is_symlink() for p in (cache, *cache.parents)):
        return False
    try:
        if content is not None:
            key = sha256(content).hexdigest()
        else:
            with source.open('rb') as stream:
                key = file_digest(stream, 'sha256').hexdigest()
        entry = cache / key
        if not stat.S_ISREG(entry.lstat().st_mode):
            return False
        os.link(entry, path.name, dst_dir_fd=parent_fd, follow_symlinks=False)
    except OSError:
        return False
    try:
        with os.fdopen(os.open(path.name, os.O_RDONLY | os.O_NOFOLLOW, dir_fd=parent_fd), 'rb') as stream:
            if file_digest(stream, 'sha256').hexdigest() == key:
                return True
    except OSError:
        pass
    os.unlink(path.name, dir_fd=parent_fd)
    return False


def deduplicate_resource(path: Path) -> bool:
    """Keep report URLs unchanged; unsupported filesystems retain the original copy."""
    path = path.absolute()
    root = next((p for p in path.parents if p.name == '.latex-review'), None)
    if root is None:
        return False
    cache = root / 'resource-cache'
    temporary = path.with_name('.resource-link-' + secrets.token_hex(12))
    try:
        if any(p.is_symlink() for p in (path, *path.parents)):
            return False
        cache.mkdir(exist_ok=True)
        if cache.is_symlink() or not cache.is_dir():
            return False
        digest = sha256()
        with path.open('rb') as stream:
            for block in iter(lambda: stream.read(1024 * 1024), b''):
                digest.update(block)
        entry = cache / digest.hexdigest()
        try:
            os.link(path, entry)
        except FileExistsError:
            info = entry.lstat()
            if not stat.S_ISREG(info.st_mode):
                return False
            # Detect externally edited cache entries before sharing their contents.
            cached = sha256()
            with entry.open('rb') as stream:
                for block in iter(lambda: stream.read(1024 * 1024), b''):
                    cached.update(block)
            if cached.digest() != digest.digest():
                # Heal only the cache entry. Old reports keep their own inode.
                os.link(path, temporary)
                os.replace(temporary, entry)
                return True
        os.link(entry, temporary)
        os.replace(temporary, path)
        return True
    except OSError:
        return False
    finally:
        temporary.unlink(missing_ok=True)
