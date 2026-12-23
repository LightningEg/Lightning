"""Make a separate editable PC ledger from the last locally available phone records."""
from __future__ import annotations

from contextlib import nullcontext
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4

from lightning.database.connection import Database
from lightning.database.migrator import inspect_schema
from lightning.database.snapshot import snapshot
from lightning.sync.copies import fsync_directory, fsync_file, profile_id_of, sha256_file
from lightning.sync.state import BorrowerState

from .instance import InstanceLock
from .paths import create_profile
from .profile_file import _free_name
from .restore import EncryptedBackupRestorer, _durable_move
from .session import ProfileError, publish_keys


def _local_source(node, root, key):
    model, paths = node.model, node.paths
    if model.state in (BorrowerState.RETURNING, BorrowerState.HANDED_BACK) and model.returning:
        path = paths.sealed_dir / f"{model.returning.return_id}.db"
        digest = model.returning.candidate_sha256
    elif model.state in (BorrowerState.BORROWING, BorrowerState.SEALED, BorrowerState.NEEDS_REPAIR):
        return paths.working_path
    elif model.checkpoint_id:
        path = paths.prefetch_dir / f"{model.checkpoint_id}.db"
        digest = model.checkpoint_sha256
    else:
        # Moving a PC profile to a phone keeps the original here before the first borrow.
        matches = []
        for path in root.glob("*/*.moved-to-phone.db"):
            if path.parent.is_symlink() or path.is_symlink() or path.name != path.parent.name + ".moved-to-phone.db":
                continue
            probe = Database(path, key=key, read_only=True)
            try:
                if profile_id_of(probe) == model.profile_id:
                    matches.append(path)
            except probe.driver.DatabaseError:
                continue  # other profiles use other keys
            finally:
                probe.close()
        if matches:  # it may have moved away and come back before: the last one left has the newest records (BT-4O)
            return max(matches, key=lambda path: path.stat().st_mtime)
        raise ProfileError("No complete local copy is available. Connect to the phone to borrow it first.")
    if not path.is_file() or sha256_file(path) != digest:
        raise ProfileError("The saved copy is missing or damaged.")
    return path


def duplicate(node, name, root: Path, key, document, *, already_locked=False, as_home=None):
    """A new profile here from the last records this device has of a borrowed one: a separate copy with its own identity,
    or, with `as_home` (called with the checked, still hidden profile just before it appears), the profile itself."""
    root.mkdir(parents=True, exist_ok=True)
    node.paths.validate()
    lock = nullcontext() if already_locked else InstanceLock(node.paths.lock_path)
    with lock, TemporaryDirectory(prefix=".pc-copy-", dir=root) as folder:
        source = Database(_local_source(node, root, key), key=key, read_only=True)
        try:
            if source.has_table("journal_meta") or profile_id_of(source) != node.model.profile_id:
                raise ProfileError("The saved copy does not match this phone profile.")
            inspect_schema(source)
            # Leave room for the PC suffix even with a long source name.
            target = create_profile(name if as_home else _free_name(name[:36] + " PC", root), root=root)
            stage_dir = Path(folder) / target.data_dir.name
            stage_dir.mkdir(mode=0o700)
            candidate = stage_dir / target.db_path.name
            staged = replace(target, data_dir=stage_dir, db_path=candidate, keys_path=stage_dir / "keys.json",
                             backups_dir=stage_dir / "backups", lock_path=stage_dir / "instance.lock")
            snapshot(source, candidate)
        finally:
            source.close()
        EncryptedBackupRestorer._migrate_candidate(candidate, key)
        if as_home is None:
            db = Database(candidate, key=key)
            try:
                with db.transaction():
                    db.execute("UPDATE profile_identity SET profile_id=? WHERE singleton=1", (str(uuid4()),))
            finally:
                db.close()
        EncryptedBackupRestorer._verify_file(candidate, key)
        publish_keys(staged, document, replace=False)
        fsync_file(candidate)
        fsync_directory(staged.backups_dir)
        fsync_directory(staged.data_dir)
        if as_home is not None:
            as_home(target, staged)
        _durable_move(staged.data_dir, target.data_dir)
        return target
