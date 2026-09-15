"""Durable, single-worker queue for Isaac simulation jobs.

The queue deliberately contains no Isaac-specific imports.  Agent controllers
submit immutable job descriptions and one long-lived simulation worker leases
jobs in FIFO order.  All paths are checked against explicit roots and every
input is content-addressed before a job can run.
"""

from __future__ import annotations

from contextlib import contextmanager
from dataclasses import dataclass, field
import hashlib
import json
import math
import os
from pathlib import Path
import random
import re
import secrets
import sqlite3
import stat
import tempfile
import time
from typing import Any, Iterable, Iterator, Mapping
from uuid import uuid4


STATUSES = frozenset({"queued", "leased", "running", "succeeded", "failed", "timed_out"})
ACTIVE_STATUSES = ("leased", "running")
QUEUE_SCHEMA_VERSION = 2
_SQLITE_BUSY_TIMEOUT_MS = 5_000
_SQLITE_WRITE_RETRY_SECONDS = 60.0
_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.:-]{0,199}$")
_SECRET_KEY_RE = re.compile(
    r"(?:^|[_\-.])(api[_\-.]?key|access[_\-.]?key|secret|password|passwd|token|credential|authorization|cookie|private[_\-.]?key)(?:$|[_\-.])",
    re.IGNORECASE,
)
_ENV_VALUE_RE = re.compile(r"(?:\$\{[A-Za-z_][A-Za-z0-9_]*\}|\$[A-Za-z_][A-Za-z0-9_]*)")
_PATH_KEY_RE = re.compile(r"(?:^|[_\-.])(path|file|dir|directory|root)(?:$|[_\-.])", re.IGNORECASE)


class SimulationQueueError(RuntimeError):
    """Base error raised by :class:`SimulationQueue`."""


class PathPolicyError(SimulationQueueError, ValueError):
    """A job path is absent, unsafe, or outside its configured roots."""


class JobConflictError(SimulationQueueError, ValueError):
    """An idempotency key identifies a different job."""


class LeaseError(SimulationQueueError):
    """A lease owner/token is invalid or a state transition is not allowed."""


class IntegrityError(SimulationQueueError):
    """A content-addressed input or output changed unexpectedly."""


class NamespaceError(SimulationQueueError, ValueError):
    """A job belongs to a different queue namespace than this worker."""


class QueueCapacityError(SimulationQueueError):
    """The configured queue depth limit has been reached."""


@dataclass(frozen=True)
class SimulationJob:
    """Description of one isolated simulation invocation.

    ``scene_usd``, ``service_config``, and ``tool_schema`` are optional because
    some unit-test/fake executors do not need all native runtime inputs.  Any
    supplied path still requires an explicit allow root.
    """

    task_id: str
    phase: str
    instance_id: int
    task_file: Path
    scene_usd: Path | None
    code_path: Path
    output_dir: Path
    candidate_id: str | None = None
    service_config: Path | None = None
    tool_schema: Path | None = None
    job_key: str | None = None
    job_id: str = field(default_factory=lambda: uuid4().hex)
    timeout_seconds: float = 1800.0
    payload: Mapping[str, Any] = field(default_factory=dict)
    # Namespace/ownership metadata is optional on the input object for
    # backwards compatibility. The queue fills omitted values from its
    # configured namespace before persisting the job.
    campaign_id: str | None = None
    queue_namespace: str | None = None
    namespace: str | None = None
    wave_id: str | None = None
    controller_id: str | None = None
    worker_pool_id: str | None = None


@dataclass(frozen=True)
class LeasedJob:
    """A job returned from :meth:`SimulationQueue.lease_next`."""

    job: SimulationJob
    lease_owner: str
    lease_token: str
    lease_expires_at: float
    attempt: int

    @property
    def campaign_id(self) -> str:
        return self.job.campaign_id or "default"

    @property
    def queue_namespace(self) -> str:
        return self.job.queue_namespace or self.campaign_id


@dataclass(frozen=True)
class JobRecord:
    """Database record returned by queue read and transition methods."""

    job_id: str
    job_key: str
    task_id: str
    phase: str
    instance_id: int
    candidate_id: str | None
    task_file: Path
    scene_usd: Path | None
    code_path: Path
    output_dir: Path
    service_config: Path | None
    tool_schema: Path | None
    input_hashes: dict[str, str]
    payload: dict[str, Any]
    status: str
    created_at: float
    updated_at: float
    queued_at: float
    leased_at: float | None
    started_at: float | None
    finished_at: float | None
    lease_owner: str | None
    lease_token: str | None
    lease_expires_at: float | None
    attempt: int
    result_summary: dict[str, Any] | None
    artifact_hashes: dict[str, str]
    error: str | None
    campaign_id: str
    queue_namespace: str
    wave_id: str
    controller_id: str
    worker_pool_id: str

    @property
    def namespace(self) -> str:
        return self.queue_namespace

    @property
    def provenance(self) -> dict[str, Any]:
        """Return the immutable task/input identity recorded for this job."""
        value = {
            "schema_version": 1,
            "job_id": self.job_id,
            "job_key": self.job_key,
            "task_id": self.task_id,
            "phase": self.phase,
            "instance_id": self.instance_id,
            "candidate_id": self.candidate_id,
            "campaign_id": self.campaign_id,
            "queue_namespace": self.queue_namespace,
            "wave_id": self.wave_id,
            "controller_id": self.controller_id,
            "worker_pool_id": self.worker_pool_id,
            "inputs": {
                "task_file": str(self.task_file),
                "scene_usd": str(self.scene_usd) if self.scene_usd else None,
                "code_path": str(self.code_path),
                "service_config": str(self.service_config) if self.service_config else None,
                "tool_schema": str(self.tool_schema) if self.tool_schema else None,
            },
            "input_hashes": dict(self.input_hashes),
        }
        # Stable named aliases keep result provenance easy to consume without
        # requiring callers to know the internal path-key map.
        value.update(
            {
                "task_file_sha256": self.input_hashes.get("task_file"),
                "code_path_sha256": self.input_hashes.get("code_path"),
                "scene_usd_sha256": self.input_hashes.get("scene_usd"),
                "service_config_sha256": self.input_hashes.get("service_config"),
                "tool_schema_sha256": self.input_hashes.get("tool_schema"),
            }
        )
        value["sha256"] = hashlib.sha256(_canonical(value).encode("utf-8")).hexdigest()
        return value

    @property
    def queue_wait_seconds(self) -> float | None:
        """Seconds spent waiting before the first lease/start event."""
        end = self.started_at or self.leased_at
        return None if end is None else max(0.0, end - self.queued_at)

    @property
    def runtime_seconds(self) -> float | None:
        """Seconds spent running, available after a terminal transition."""
        return None if self.started_at is None or self.finished_at is None else max(
            0.0, self.finished_at - self.started_at
        )

    def as_job(self) -> SimulationJob:
        return SimulationJob(
            task_id=self.task_id,
            phase=self.phase,
            instance_id=self.instance_id,
            task_file=self.task_file,
            scene_usd=self.scene_usd,
            code_path=self.code_path,
            output_dir=self.output_dir,
            candidate_id=self.candidate_id,
            service_config=self.service_config,
            tool_schema=self.tool_schema,
            job_key=self.job_key,
            job_id=self.job_id,
            timeout_seconds=float(self.payload.get("timeout_seconds", 1800.0)),
            payload=self.payload,
            campaign_id=self.campaign_id,
            queue_namespace=self.queue_namespace,
            namespace=self.queue_namespace,
            wave_id=self.wave_id,
            controller_id=self.controller_id,
            worker_pool_id=self.worker_pool_id,
        )


def file_sha256(path: Path) -> str:
    """Return the SHA-256 digest of a regular file without following symlinks."""
    if not path.is_file() or path.is_symlink():
        raise PathPolicyError(f"expected a regular file, got {path}")
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _json_value(value: Any, *, context: str = "payload") -> Any:
    """Validate JSON-safe data and reject environment/credential material."""
    if isinstance(value, Mapping):
        result: dict[str, Any] = {}
        for raw_key, item in value.items():
            if not isinstance(raw_key, str) or not raw_key:
                raise ValueError(f"{context} keys must be non-empty strings")
            key = raw_key.strip()
            if _SECRET_KEY_RE.search(key) or key.lower() in {"env", "environment", "environ"}:
                raise ValueError(f"{context} contains a forbidden secret/environment field: {key}")
            # The queue itself emits a provenance subtree with names such as
            # ``task_file_sha256``.  It contains hashes, not paths, and must
            # remain re-enqueueable after a resume.  All other payload path
            # keys continue to require explicit job fields.
            if (
                context.startswith("payload")
                and not context.startswith("payload.provenance")
                and _PATH_KEY_RE.search(key)
            ):
                raise ValueError(f"{context} contains a path field; declare job paths explicitly: {key}")
            result[key] = _json_value(item, context=f"{context}.{key}")
        return result
    if isinstance(value, (list, tuple)):
        return [_json_value(item, context=f"{context}[]") for item in value]
    if isinstance(value, str):
        if _ENV_VALUE_RE.search(value):
            raise ValueError(f"{context} contains an environment-variable reference")
        return value
    if isinstance(value, float) and not math.isfinite(value):
        raise ValueError(f"{context} contains a non-finite number")
    if value is None or isinstance(value, (bool, int, float)):
        return value
    raise TypeError(f"{context} must contain only JSON-compatible values")


def _canonical(value: Any) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=True)


def _absolute_lexical(path: Path) -> Path:
    """Make a path absolute without resolving symlink components."""
    value = path.expanduser()
    if not value.is_absolute():
        value = Path.cwd() / value
    return value.absolute()


def _path_has_symlink(path: Path, stop: Path) -> bool:
    """Check existing components, including a non-existent leaf's parents."""
    current = path
    while True:
        if current.exists() or current.is_symlink():
            try:
                if current.is_symlink():
                    return True
            except OSError:
                return True
        if current == stop or current.parent == current:
            return False
        current = current.parent


def _inside(path: Path, roots: tuple[Path, ...], *, must_exist: bool, label: str) -> Path:
    if not roots:
        raise PathPolicyError(f"no allow roots configured for {label}")
    candidate = _absolute_lexical(path)
    # Resolve before the containment check, but independently reject symlink
    # components so a later replacement cannot silently escape the root.
    resolved = candidate.resolve(strict=False)
    for root in roots:
        try:
            resolved.relative_to(root)
        except ValueError:
            continue
        if _path_has_symlink(candidate, root):
            raise PathPolicyError(f"{label} contains a symlink: {candidate}")
        if must_exist and (not candidate.is_file() or candidate.is_symlink()):
            raise PathPolicyError(f"{label} must be a regular file: {candidate}")
        # Keep the lexical spelling after validation so a later symlink
        # replacement remains visible to the next policy check.
        return candidate
    raise PathPolicyError(f"{label} escapes configured allow roots: {candidate}")


def _roots(values: Iterable[str | Path] | None) -> tuple[Path, ...]:
    roots = []
    for value in values or ():
        root = Path(value).expanduser()
        if root.exists() and root.is_symlink():
            raise PathPolicyError(f"allow root must not be a symlink: {root}")
        root = root.resolve(strict=False)
        if not root.exists() or not root.is_dir():
            raise PathPolicyError(f"allow root must be an existing directory: {root}")
        roots.append(root)
    # Most-specific roots first makes symlink checks stop at the intended root.
    return tuple(sorted(set(roots), key=lambda item: len(item.parts), reverse=True))


class SimulationQueue:
    """Persistent FIFO queue with worker-pool-isolated concurrent leases."""

    def __init__(
        self,
        db_path: str | Path,
        *,
        allowed_roots: Iterable[str | Path] | None = None,
        input_roots: Iterable[str | Path] | None = None,
        output_roots: Iterable[str | Path] | None = None,
        lease_seconds: float = 300.0,
        campaign_id: str | None = None,
        queue_namespace: str | None = None,
        namespace: str | None = None,
        wave_id: str | None = None,
        controller_id: str | None = None,
        worker_pool_id: str | None = None,
        max_queue_depth: int | None = None,
    ) -> None:
        if queue_namespace is not None and namespace is not None and queue_namespace != namespace:
            raise NamespaceError("queue_namespace and namespace must match")
        queue_namespace = queue_namespace or namespace
        self.campaign_id = self._validate_namespace(
            campaign_id or queue_namespace or "default", "campaign_id"
        )
        # ``queue_namespace`` is retained as a first-class name in the
        # database/API.  It normally equals campaign_id, but an operator may
        # deliberately place several campaign IDs in one named queue pool.
        self.queue_namespace = self._validate_namespace(
            queue_namespace or campaign_id or "default", "queue_namespace"
        )
        self.wave_id = self._validate_namespace(wave_id or "default", "wave_id")
        self.controller_id = self._validate_namespace(
            controller_id or "default", "controller_id"
        )
        self.worker_pool_id = self._validate_namespace(
            worker_pool_id or "default", "worker_pool_id"
        )
        self.schema_version = QUEUE_SCHEMA_VERSION
        if max_queue_depth is not None and (
            isinstance(max_queue_depth, bool)
            or not isinstance(max_queue_depth, int)
            or max_queue_depth < 1
        ):
            raise ValueError("max_queue_depth must be an integer >= 1")
        self.max_queue_depth = max_queue_depth
        common = _roots(allowed_roots)
        self.input_roots = _roots(input_roots) or common
        self.output_roots = _roots(output_roots) or common
        if not self.input_roots or not self.output_roots:
            raise PathPolicyError("explicit input_roots/output_roots (or allowed_roots) are required")
        # Validate the lexical path before resolving it.  Resolving first
        # would turn a symlinked database into its target and make the
        # symlink check ineffective.  SQLite also creates WAL/SHM siblings,
        # so the database parent must be inside the same explicit roots.
        raw_db_path = Path(db_path).expanduser()
        if not raw_db_path.is_absolute():
            raw_db_path = Path.cwd() / raw_db_path
        db_path_candidate = raw_db_path.absolute()
        db_path_resolved = db_path_candidate.resolve(strict=False)
        db_roots = tuple(
            sorted(
                set((*common, *self.input_roots, *self.output_roots)),
                key=lambda item: len(item.parts),
                reverse=True,
            )
        )
        matching_root = next(
            (root for root in db_roots if _is_relative_to(db_path_resolved, root)),
            None,
        )
        if matching_root is None:
            raise PathPolicyError("queue database escapes configured allow roots")
        if _path_has_symlink(db_path_candidate, matching_root):
            raise PathPolicyError("queue database path contains a symlink")
        if db_path_candidate.exists() and (
            not db_path_candidate.is_file() or db_path_candidate.is_symlink()
        ):
            raise PathPolicyError("queue database must be a regular file")
        # Retain the lexical path for SQLite and subsequent no-symlink checks;
        # the resolved value is used only for containment validation above.
        self.db_path = db_path_candidate
        self._db_root = matching_root
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        if (
            isinstance(lease_seconds, bool)
            or not math.isfinite(float(lease_seconds))
            or float(lease_seconds) <= 0
        ):
            raise ValueError("lease_seconds must be positive")
        self.lease_seconds = float(lease_seconds)
        self._initialize()

    @staticmethod
    def _validate_namespace(value: str, label: str) -> str:
        if not isinstance(value, str) or not _ID_RE.fullmatch(value):
            raise NamespaceError(f"{label} must be a short non-empty identifier")
        return value

    @property
    def namespace(self) -> str:
        """Compatibility alias for queue_namespace."""
        return self.queue_namespace

    def _connect(self) -> sqlite3.Connection:
        # Re-check before every SQLite open.  This closes the persistent
        # redirect window where a database or WAL sibling is replaced by a
        # symlink after queue construction.
        if _path_has_symlink(self.db_path, self._db_root):
            raise PathPolicyError(f"queue database path contains a symlink: {self.db_path}")
        for suffix in ("", "-journal", "-wal", "-shm"):
            candidate = Path(f"{self.db_path}{suffix}")
            # One lstat avoids a startup race in which SQLite removes a WAL or
            # SHM sibling between separate exists()/is_file() calls.  A file
            # disappearing after lstat is harmless; SQLite will reopen it.
            try:
                metadata = candidate.lstat()
            except FileNotFoundError:
                continue
            if stat.S_ISLNK(metadata.st_mode):
                raise PathPolicyError(f"queue database file contains a symlink: {candidate}")
            if not stat.S_ISREG(metadata.st_mode):
                raise PathPolicyError(f"queue database file must be regular: {candidate}")
        conn = sqlite3.connect(
            self.db_path,
            timeout=_SQLITE_BUSY_TIMEOUT_MS / 1000.0,
            isolation_level=None,
        )
        conn.row_factory = sqlite3.Row
        conn.execute(f"PRAGMA busy_timeout={_SQLITE_BUSY_TIMEOUT_MS}")
        conn.execute("PRAGMA foreign_keys=ON")
        conn.execute("PRAGMA synchronous=FULL")
        return conn

    @staticmethod
    def _is_sqlite_busy(error: BaseException) -> bool:
        if not isinstance(error, sqlite3.OperationalError):
            return False
        code = getattr(error, "sqlite_errorcode", None)
        if isinstance(code, int) and (code & 0xFF) in {
            sqlite3.SQLITE_BUSY,
            sqlite3.SQLITE_LOCKED,
        }:
            return True
        message = str(error).lower()
        return "database is locked" in message or "database table is locked" in message

    def _configure_journal_mode(self) -> None:
        """Set WAL mode without making simultaneous worker startup fragile."""
        deadline = time.monotonic() + _SQLITE_WRITE_RETRY_SECONDS
        delay = 0.01
        while True:
            conn: sqlite3.Connection | None = None
            try:
                conn = self._connect()
                conn.execute("PRAGMA journal_mode=WAL")
                return
            except sqlite3.OperationalError as error:
                if not self._is_sqlite_busy(error) or time.monotonic() >= deadline:
                    raise
            finally:
                if conn is not None:
                    conn.close()
            time.sleep(delay + random.uniform(0.0, delay))
            delay = min(delay * 2.0, 0.5)

    @contextmanager
    def _write_connection(self) -> Iterator[sqlite3.Connection]:
        """Wait fairly for SQLite's single writer instead of failing a job.

        Each retry uses a fresh connection so a failed ``BEGIN IMMEDIATE``
        cannot leave transaction state behind. Randomised backoff prevents a
        pool of idle Isaac workers from repeatedly waking in lockstep.
        """
        deadline = time.monotonic() + _SQLITE_WRITE_RETRY_SECONDS
        delay = 0.01
        conn: sqlite3.Connection | None = None
        while conn is None:
            candidate: sqlite3.Connection | None = None
            try:
                candidate = self._connect()
                candidate.execute("BEGIN IMMEDIATE")
                conn = candidate
            except sqlite3.OperationalError as error:
                if candidate is not None:
                    candidate.close()
                if not self._is_sqlite_busy(error) or time.monotonic() >= deadline:
                    raise
                time.sleep(delay + random.uniform(0.0, delay))
                delay = min(delay * 2.0, 0.5)
            except Exception:
                if candidate is not None:
                    candidate.close()
                raise
        try:
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    def _initialize(self) -> None:
        self._configure_journal_mode()
        with self._write_connection() as conn:
            table = conn.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='simulation_jobs'"
            ).fetchone()
            if table is None:
                self._create_schema_v2(conn)
            else:
                columns = {
                    row[1]
                    for row in conn.execute("PRAGMA table_info(simulation_jobs)")
                }
                required = {
                    "campaign_id",
                    "queue_namespace",
                    "wave_id",
                    "controller_id",
                    "worker_pool_id",
                    "queued_at",
                    "leased_at",
                    "started_at",
                    "finished_at",
                }
                if not required.issubset(columns):
                    self._migrate_v1_to_v2(conn)
            conn.execute(
                "CREATE TABLE IF NOT EXISTS simulation_queue_meta (schema_version INTEGER NOT NULL)"
            )
            row = conn.execute(
                "SELECT schema_version FROM simulation_queue_meta LIMIT 1"
            ).fetchone()
            if row is None:
                conn.execute(
                    "INSERT INTO simulation_queue_meta(schema_version) VALUES (?)",
                    (QUEUE_SCHEMA_VERSION,),
                )
            elif row[0] == 1:
                conn.execute(
                    "UPDATE simulation_queue_meta SET schema_version=?",
                    (QUEUE_SCHEMA_VERSION,),
                )
            elif row[0] != QUEUE_SCHEMA_VERSION:
                raise SimulationQueueError(
                    f"unsupported simulation queue schema: {row[0]}"
                )
            conn.commit()

    @staticmethod
    def _create_schema_v2(conn: sqlite3.Connection) -> None:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS simulation_jobs (
                job_id TEXT PRIMARY KEY,
                job_key TEXT NOT NULL,
                campaign_id TEXT NOT NULL,
                queue_namespace TEXT NOT NULL,
                wave_id TEXT NOT NULL,
                controller_id TEXT NOT NULL,
                worker_pool_id TEXT NOT NULL,
                task_id TEXT NOT NULL,
                phase TEXT NOT NULL,
                instance_id INTEGER NOT NULL,
                candidate_id TEXT,
                task_file TEXT NOT NULL,
                scene_usd TEXT,
                code_path TEXT NOT NULL,
                output_dir TEXT NOT NULL,
                service_config TEXT,
                tool_schema TEXT,
                input_hashes TEXT NOT NULL,
                payload TEXT NOT NULL,
                status TEXT NOT NULL CHECK(status IN ('queued','leased','running','succeeded','failed','timed_out')),
                created_at REAL NOT NULL,
                queued_at REAL NOT NULL,
                leased_at REAL,
                started_at REAL,
                finished_at REAL,
                updated_at REAL NOT NULL,
                lease_owner TEXT,
                lease_token TEXT,
                lease_expires_at REAL,
                attempt INTEGER NOT NULL DEFAULT 0,
                result_summary TEXT,
                artifact_hashes TEXT NOT NULL DEFAULT '{}',
                error TEXT
            );
            CREATE UNIQUE INDEX IF NOT EXISTS simulation_jobs_key_namespace
                ON simulation_jobs(campaign_id, queue_namespace, job_key);
            CREATE INDEX IF NOT EXISTS simulation_jobs_fifo
                ON simulation_jobs(campaign_id, queue_namespace, status, created_at, job_id);
            CREATE UNIQUE INDEX IF NOT EXISTS simulation_jobs_output_dir
                ON simulation_jobs(output_dir);
            """
        )

    def _migrate_v1_to_v2(self, conn: sqlite3.Connection) -> None:
        """Rebuild the pre-namespace table while preserving queued work.

        SQLite cannot drop the old global UNIQUE(job_key) constraint with an
        ALTER TABLE.  Rebuilding also lets two independent campaigns reuse a
        job key after migration, which is the reason namespaces exist.
        """
        conn.execute("DROP INDEX IF EXISTS simulation_jobs_fifo")
        conn.execute("DROP INDEX IF EXISTS simulation_jobs_output_dir")
        conn.execute("ALTER TABLE simulation_jobs RENAME TO simulation_jobs_v1")
        self._create_schema_v2(conn)
        # The migration intentionally maps all legacy rows into the default
        # namespace.  A caller must opt into a named namespace on new jobs;
        # existing DB contents remain claimable by the compatibility default.
        conn.execute(
            """INSERT INTO simulation_jobs
               (job_id,job_key,campaign_id,queue_namespace,wave_id,controller_id,worker_pool_id,
                task_id,phase,instance_id,candidate_id,task_file,scene_usd,code_path,output_dir,
                service_config,tool_schema,input_hashes,payload,status,created_at,updated_at,
                queued_at,leased_at,started_at,finished_at,
                lease_owner,lease_token,lease_expires_at,attempt,result_summary,artifact_hashes,error)
               SELECT job_id,job_key,'default','default','default','default','default',
                      task_id,phase,instance_id,candidate_id,task_file,scene_usd,code_path,output_dir,
                      service_config,tool_schema,input_hashes,payload,status,created_at,updated_at,
                      created_at,NULL,NULL,
                      CASE WHEN status IN ('succeeded','failed','timed_out') THEN updated_at ELSE NULL END,
                      lease_owner,lease_token,lease_expires_at,attempt,result_summary,artifact_hashes,error
                 FROM simulation_jobs_v1"""
        )
        conn.execute("DROP TABLE simulation_jobs_v1")

    @staticmethod
    def _validate_id(value: str, label: str) -> str:
        if not isinstance(value, str) or not _ID_RE.fullmatch(value):
            raise ValueError(f"{label} must be a short non-empty identifier")
        return value

    def _normalize_job(self, job: SimulationJob) -> tuple[SimulationJob, dict[str, str], dict[str, Any]]:
        self._validate_id(job.task_id, "task_id")
        self._validate_id(job.phase, "phase")
        campaign_id = self._validate_namespace(
            job.campaign_id or self.campaign_id, "campaign_id"
        )
        queue_namespace = self._validate_namespace(
            job.queue_namespace or job.namespace or self.queue_namespace, "queue_namespace"
        )
        if job.queue_namespace is not None and job.namespace is not None and job.queue_namespace != job.namespace:
            raise NamespaceError("job queue_namespace and namespace must match")
        if campaign_id != self.campaign_id:
            raise NamespaceError(
                f"job campaign_id {campaign_id!r} does not belong to queue campaign "
                f"{self.campaign_id!r}"
            )
        if queue_namespace != self.queue_namespace:
            raise NamespaceError(
                f"job queue_namespace {queue_namespace!r} does not belong to queue "
                f"namespace {self.queue_namespace!r}"
            )
        wave_id = self._validate_namespace(job.wave_id or self.wave_id, "wave_id")
        controller_id = self._validate_namespace(
            job.controller_id or self.controller_id, "controller_id"
        )
        worker_pool_id = self._validate_namespace(
            job.worker_pool_id or self.worker_pool_id, "worker_pool_id"
        )
        if job.candidate_id is not None:
            self._validate_id(job.candidate_id, "candidate_id")
        if isinstance(job.instance_id, bool) or not isinstance(job.instance_id, int):
            raise ValueError("instance_id must be an integer")
        self._validate_id(job.job_id, "job_id")
        if job.job_key is not None:
            self._validate_id(job.job_key, "job_key")
        if (
            isinstance(job.timeout_seconds, bool)
            or not math.isfinite(float(job.timeout_seconds))
            or float(job.timeout_seconds) <= 0
        ):
            raise ValueError("timeout_seconds must be positive")
        payload = _json_value(dict(job.payload), context="payload")
        # Keep runtime timeout in the record without allowing a second source
        # of truth to be smuggled through an opaque payload.
        payload["timeout_seconds"] = float(job.timeout_seconds)
        max_attempts = payload.get("max_attempts", 1)
        if (
            isinstance(max_attempts, bool)
            or not isinstance(max_attempts, int)
            or max_attempts < 1
        ):
            raise ValueError("payload.max_attempts must be a positive integer")
        task_file = _inside(Path(job.task_file), self.input_roots, must_exist=True, label="task_file")
        code_path = _inside(Path(job.code_path), self.input_roots, must_exist=True, label="code_path")
        scene_usd = None if job.scene_usd is None else _inside(Path(job.scene_usd), self.input_roots, must_exist=True, label="scene_usd")
        service = None if job.service_config is None else _inside(Path(job.service_config), self.input_roots, must_exist=True, label="service_config")
        tool = None if job.tool_schema is None else _inside(Path(job.tool_schema), self.input_roots, must_exist=True, label="tool_schema")
        output_dir = _inside(Path(job.output_dir), self.output_roots, must_exist=False, label="output_dir")
        if output_dir.exists() and (
            not output_dir.is_dir() or output_dir.is_symlink()
        ):
            raise PathPolicyError(f"output_dir must be a directory: {output_dir}")
        input_paths = {
            "task_file": task_file,
            "code_path": code_path,
            "scene_usd": scene_usd,
            "service_config": service,
            "tool_schema": tool,
        }
        hashes = {name: file_sha256(path) for name, path in input_paths.items() if path is not None}
        # ``input_files`` is the controller's current serialized field name;
        # ``inputs`` is accepted for compatibility with early queue clients.
        declared_inputs = payload.get("input_files", payload.get("inputs", {}))
        if declared_inputs is not None:
            if not isinstance(declared_inputs, Mapping):
                raise ValueError("payload.inputs must be a path-to-sha256 mapping")
            for raw_path, expected in declared_inputs.items():
                if (
                    not isinstance(raw_path, str)
                    or not isinstance(expected, str)
                    or not re.fullmatch(r"[0-9a-f]{64}", expected)
                ):
                    raise ValueError("payload.inputs entries must contain path and SHA-256 digest")
                normalized_input = _inside(
                    Path(raw_path), self.input_roots, must_exist=True, label="payload input"
                )
                actual = file_sha256(normalized_input)
                if actual != expected:
                    raise IntegrityError(f"payload input hash mismatch: {normalized_input}")
                hashes[f"payload:{normalized_input}"] = actual
        payload["provenance"] = {
            "schema_version": 1,
            "campaign_id": campaign_id,
            "queue_namespace": queue_namespace,
            "wave_id": wave_id,
            "controller_id": controller_id,
            "worker_pool_id": worker_pool_id,
            "task_id": job.task_id,
            "phase": job.phase,
            "instance_id": job.instance_id,
            "candidate_id": job.candidate_id,
            "task_file_sha256": hashes.get("task_file"),
            "code_path_sha256": hashes.get("code_path"),
            "scene_usd_sha256": hashes.get("scene_usd"),
            "service_config_sha256": hashes.get("service_config"),
            "tool_schema_sha256": hashes.get("tool_schema"),
        }
        job_key = job.job_key
        if job_key is None:
            identity = {
                "task_id": job.task_id,
                "campaign_id": campaign_id,
                "queue_namespace": queue_namespace,
                "wave_id": wave_id,
                "controller_id": controller_id,
                "worker_pool_id": worker_pool_id,
                "phase": job.phase,
                "instance_id": job.instance_id,
                "candidate_id": job.candidate_id,
                "paths": {name: str(path) for name, path in input_paths.items()},
                "input_hashes": hashes,
                "payload": payload,
            }
            job_key = "sim-" + hashlib.sha256(_canonical(identity).encode()).hexdigest()
        normalized = SimulationJob(
            task_id=job.task_id, phase=job.phase, instance_id=job.instance_id,
            task_file=task_file, scene_usd=scene_usd, code_path=code_path,
            output_dir=output_dir, candidate_id=job.candidate_id, service_config=service,
            tool_schema=tool, job_key=job_key, job_id=job.job_id,
            timeout_seconds=float(job.timeout_seconds), payload=payload,
            campaign_id=campaign_id,
            queue_namespace=queue_namespace,
            namespace=queue_namespace,
            wave_id=wave_id,
            controller_id=controller_id,
            worker_pool_id=worker_pool_id,
        )
        return normalized, hashes, payload

    def enqueue(self, job: SimulationJob) -> JobRecord:
        normalized, hashes, payload = self._normalize_job(job)
        now = time.time()
        encoded_hashes = _canonical(hashes)
        encoded_payload = _canonical(payload)
        with self._write_connection() as conn:
            existing = conn.execute(
                """SELECT * FROM simulation_jobs
                   WHERE job_id=? OR (campaign_id=? AND queue_namespace=? AND job_key=?)""",
                (
                    normalized.job_id,
                    normalized.campaign_id,
                    normalized.queue_namespace,
                    normalized.job_key,
                ),
            ).fetchone()
            if existing is not None:
                expected = {
                    "job_key": normalized.job_key,
                    "campaign_id": normalized.campaign_id,
                    "queue_namespace": normalized.queue_namespace,
                    "wave_id": normalized.wave_id,
                    "controller_id": normalized.controller_id,
                    "worker_pool_id": normalized.worker_pool_id,
                    "task_id": normalized.task_id,
                    "phase": normalized.phase,
                    "instance_id": normalized.instance_id,
                    "candidate_id": normalized.candidate_id,
                    "task_file": str(normalized.task_file),
                    "scene_usd": str(normalized.scene_usd) if normalized.scene_usd else None,
                    "code_path": str(normalized.code_path),
                    "output_dir": str(normalized.output_dir),
                    "service_config": str(normalized.service_config) if normalized.service_config else None,
                    "tool_schema": str(normalized.tool_schema) if normalized.tool_schema else None,
                    "input_hashes": encoded_hashes,
                    "payload": encoded_payload,
                }
                same = all(existing[name] == value for name, value in expected.items())
                if not same:
                    raise JobConflictError("job_id/job_key already identifies a different job")
                # A managed worker is deliberately terminated when its parent
                # Controller stops. That lifecycle event must not permanently
                # poison this immutable idempotency key: the next Controller
                # resumes the exact same job and reuses any artifacts the
                # native evaluator already completed. Ordinary failures and
                # timeouts remain terminal and are returned unchanged.
                if (
                    existing["status"] == "failed"
                    and (
                        existing["error"] == "worker shutdown interrupted simulation"
                        or self._is_sqlite_busy(
                            sqlite3.OperationalError(existing["error"] or "")
                        )
                    )
                ):
                    refund_infrastructure_attempt = self._is_sqlite_busy(
                        sqlite3.OperationalError(existing["error"] or "")
                    )
                    conn.execute(
                        """UPDATE simulation_jobs SET status='queued', updated_at=?,
                           queued_at=?, leased_at=NULL, started_at=NULL,
                           finished_at=NULL, lease_owner=NULL, lease_token=NULL,
                           lease_expires_at=NULL, error=NULL,
                           attempt=CASE WHEN ? AND attempt>0 THEN attempt-1 ELSE attempt END
                           WHERE job_id=? AND campaign_id=? AND queue_namespace=?""",
                        (
                            now,
                            now,
                            refund_infrastructure_attempt,
                            existing["job_id"],
                            normalized.campaign_id,
                            normalized.queue_namespace,
                        ),
                    )
                    existing = conn.execute(
                        """SELECT * FROM simulation_jobs
                           WHERE job_id=? AND campaign_id=? AND queue_namespace=?""",
                        (
                            existing["job_id"],
                            normalized.campaign_id,
                            normalized.queue_namespace,
                        ),
                    ).fetchone()
                return self._row_to_record(existing)
            if self.max_queue_depth is not None:
                depth = conn.execute(
                    """SELECT COUNT(*) FROM simulation_jobs
                       WHERE campaign_id=? AND queue_namespace=?
                         AND status='queued'""",
                    (self.campaign_id, self.queue_namespace),
                ).fetchone()[0]
                if depth >= self.max_queue_depth:
                    raise QueueCapacityError(
                        f"simulation queue depth limit reached ({self.max_queue_depth})"
                    )
            try:
                conn.execute(
                    """INSERT INTO simulation_jobs
                    (job_id,job_key,campaign_id,queue_namespace,wave_id,controller_id,worker_pool_id,
                     task_id,phase,instance_id,candidate_id,task_file,scene_usd,
                     code_path,output_dir,service_config,tool_schema,input_hashes,payload,status,
                     created_at,queued_at,leased_at,started_at,finished_at,updated_at,
                     attempt,artifact_hashes)
                    VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                    (
                        normalized.job_id, normalized.job_key, normalized.campaign_id,
                        normalized.queue_namespace, normalized.wave_id,
                        normalized.controller_id, normalized.worker_pool_id,
                        normalized.task_id, normalized.phase,
                        normalized.instance_id, normalized.candidate_id, str(normalized.task_file),
                        str(normalized.scene_usd) if normalized.scene_usd else None, str(normalized.code_path),
                        str(normalized.output_dir), str(normalized.service_config) if normalized.service_config else None,
                        str(normalized.tool_schema) if normalized.tool_schema else None, encoded_hashes,
                        encoded_payload, "queued", now, now, None, None, None, now, 0, "{}",
                    ),
                )
            except sqlite3.IntegrityError as exc:
                raise JobConflictError("job_id/job_key already exists") from exc
            return self._row_to_record(
                conn.execute(
                    """SELECT * FROM simulation_jobs
                       WHERE job_id=? AND campaign_id=? AND queue_namespace=?""",
                    (normalized.job_id, self.campaign_id, self.queue_namespace),
                ).fetchone()
            )

    def _row_to_record(self, row: sqlite3.Row) -> JobRecord:
        return JobRecord(
            job_id=row["job_id"], job_key=row["job_key"], task_id=row["task_id"], phase=row["phase"],
            instance_id=row["instance_id"], candidate_id=row["candidate_id"], task_file=Path(row["task_file"]),
            scene_usd=Path(row["scene_usd"]) if row["scene_usd"] else None, code_path=Path(row["code_path"]),
            output_dir=Path(row["output_dir"]), service_config=Path(row["service_config"]) if row["service_config"] else None,
            tool_schema=Path(row["tool_schema"]) if row["tool_schema"] else None,
            input_hashes=json.loads(row["input_hashes"]), payload=json.loads(row["payload"]), status=row["status"],
            created_at=row["created_at"], updated_at=row["updated_at"],
            queued_at=row["queued_at"], leased_at=row["leased_at"],
            started_at=row["started_at"], finished_at=row["finished_at"],
            lease_owner=row["lease_owner"],
            lease_token=row["lease_token"], lease_expires_at=row["lease_expires_at"], attempt=row["attempt"],
            result_summary=json.loads(row["result_summary"]) if row["result_summary"] else None,
            artifact_hashes=json.loads(row["artifact_hashes"] or "{}"), error=row["error"],
            campaign_id=row["campaign_id"], queue_namespace=row["queue_namespace"],
            wave_id=row["wave_id"], controller_id=row["controller_id"],
            worker_pool_id=row["worker_pool_id"],
        )

    def get(self, job_id: str) -> JobRecord | None:
        with self._connect() as conn:
            row = conn.execute(
                """SELECT * FROM simulation_jobs
                   WHERE job_id=? AND campaign_id=? AND queue_namespace=?""",
                (job_id, self.campaign_id, self.queue_namespace),
            ).fetchone()
        return None if row is None else self._row_to_record(row)

    def list(self, *, status: str | None = None) -> tuple[JobRecord, ...]:
        if status is not None and status not in STATUSES:
            raise ValueError(f"unknown status: {status}")
        query = (
            "SELECT * FROM simulation_jobs WHERE campaign_id=? AND queue_namespace=?"
            + (" AND status=?" if status else "")
            + " ORDER BY created_at, job_id"
        )
        params: tuple[Any, ...] = (self.campaign_id, self.queue_namespace)
        if status:
            params += (status,)
        with self._connect() as conn:
            rows = conn.execute(query, params).fetchall()
        return tuple(self._row_to_record(row) for row in rows)

    def purge_terminal(
        self,
        *,
        before: float | None = None,
        statuses: Iterable[str] = ("succeeded", "failed", "timed_out"),
    ) -> int:
        """Delete terminal records in this queue namespace only.

        This intentionally removes database metadata, not Job output
        directories or artifacts. Callers must opt into this operation; no
        worker/controller path invokes it automatically. ``before`` filters
        by ``finished_at`` (or ``updated_at`` for legacy rows).
        """
        selected = tuple(statuses)
        if not selected or any(status not in {"succeeded", "failed", "timed_out"} for status in selected):
            raise ValueError("statuses must contain only terminal queue states")
        placeholders = ",".join("?" for _ in selected)
        with self._write_connection() as conn:
            query = (
                f"DELETE FROM simulation_jobs WHERE campaign_id=? AND queue_namespace=? "
                f"AND status IN ({placeholders})"
            )
            params: list[Any] = [self.campaign_id, self.queue_namespace, *selected]
            if before is not None:
                if not math.isfinite(float(before)):
                    raise ValueError("before must be finite")
                query += " AND COALESCE(finished_at, updated_at) < ?"
                params.append(float(before))
            cursor = conn.execute(query, tuple(params))
            conn.commit()
            return int(cursor.rowcount)

    def metrics(self) -> dict[str, Any]:
        """Return read-only queue depth and timing aggregates for this namespace."""
        with self._connect() as conn:
            rows = conn.execute(
                """SELECT status, COUNT(*) AS count,
                          AVG(CASE WHEN finished_at IS NOT NULL AND started_at IS NOT NULL
                                   THEN finished_at-started_at END) AS runtime_seconds,
                          AVG(CASE WHEN COALESCE(started_at, leased_at) IS NOT NULL
                                   THEN COALESCE(started_at, leased_at)-queued_at END)
                              AS queue_wait_seconds
                   FROM simulation_jobs
                   WHERE campaign_id=? AND queue_namespace=?
                   GROUP BY status""",
                (self.campaign_id, self.queue_namespace),
            ).fetchall()
        return {
            "schema_version": self.schema_version,
            "campaign_id": self.campaign_id,
            "queue_namespace": self.queue_namespace,
            "statuses": {
                row["status"]: {
                    "count": int(row["count"]),
                    "runtime_seconds": row["runtime_seconds"],
                    "queue_wait_seconds": row["queue_wait_seconds"],
                }
                for row in rows
            },
        }

    def _recover_expired_locked(self, conn: sqlite3.Connection, now: float) -> int:
        rows = conn.execute(
            """SELECT job_id, attempt, payload FROM simulation_jobs
               WHERE status IN ('leased','running')
                 AND lease_expires_at IS NOT NULL AND lease_expires_at<=?
                 AND campaign_id=? AND queue_namespace=? AND worker_pool_id=?""",
            (
                now,
                self.campaign_id,
                self.queue_namespace,
                self.worker_pool_id,
            ),
        ).fetchall()
        for row in rows:
            payload = json.loads(row["payload"])
            max_attempts = payload.get("max_attempts")
            # Legacy queue records without a budget retain their historical
            # recoverable behavior; current controller records always carry
            # a positive integer budget.
            exhausted = (
                isinstance(max_attempts, int)
                and not isinstance(max_attempts, bool)
                and max_attempts <= row["attempt"]
            )
            status = "timed_out" if exhausted else "queued"
            error = (
                "lease expired; retry budget exhausted"
                if exhausted
                else "lease expired; requeued"
            )
            conn.execute(
                """UPDATE simulation_jobs SET status=?, lease_owner=NULL,
                   lease_token=NULL, lease_expires_at=NULL, updated_at=?,
                   finished_at=CASE WHEN ? IN ('failed','timed_out') THEN ? ELSE NULL END,
                   leased_at=NULL, started_at=NULL, error=?
                   WHERE job_id=?""",
                (
                    status, now, status, now if exhausted else None, error,
                    row["job_id"],
                ),
            )
        return len(rows)

    def recover_expired(self) -> int:
        now = time.time()
        with self._write_connection() as conn:
            return self._recover_expired_locked(conn, now)

    def _verify_record_inputs(self, record: JobRecord) -> dict[str, str]:
        actual = {}
        for name, expected in record.input_hashes.items():
            path = (
                Path(name.removeprefix("payload:"))
                if name.startswith("payload:")
                else getattr(record, name)
            )
            if path is None:
                raise IntegrityError(
                    f"{record.job_id}: recorded {name} path is missing"
                )
            try:
                # Database contents are mutable state; re-apply the same
                # allow-root and no-symlink policy before opening any file.
                path = _inside(path, self.input_roots, must_exist=True, label=name)
            except PathPolicyError as exc:
                raise IntegrityError(
                    f"{record.job_id}: {name} is outside input roots"
                ) from exc
            try:
                actual[name] = file_sha256(path)
            except PathPolicyError as exc:
                raise IntegrityError(
                    f"{record.job_id}: {name} is no longer a regular file"
                ) from exc
            if actual[name] != expected:
                raise IntegrityError(f"{record.job_id}: {name} hash changed")
        return actual

    def verify_inputs(self, job_id: str) -> dict[str, str]:
        record = self.get(job_id)
        if record is None:
            raise KeyError(job_id)
        return self._verify_record_inputs(record)

    def lease_next(self, owner: str, *, lease_seconds: float | None = None) -> LeasedJob | None:
        self._validate_id(owner, "lease owner")
        duration = self.lease_seconds if lease_seconds is None else float(lease_seconds)
        if isinstance(lease_seconds, bool) or not math.isfinite(duration) or duration <= 0:
            raise ValueError("lease_seconds must be positive")
        now = time.time()
        # The common idle path is read-only. Previously every worker acquired
        # a write reservation four times per second even when its pool had no
        # work, starving real heartbeats on a shared multi-pool database.
        with self._connect() as conn:
            runnable = conn.execute(
                """SELECT 1 FROM simulation_jobs
                   WHERE campaign_id=? AND queue_namespace=? AND worker_pool_id=?
                     AND (status='queued' OR (
                         status IN ('leased','running')
                         AND lease_expires_at IS NOT NULL
                         AND lease_expires_at<=?
                     ))
                   LIMIT 1""",
                (
                    self.campaign_id,
                    self.queue_namespace,
                    self.worker_pool_id,
                    now,
                ),
            ).fetchone()
        if runnable is None:
            return None
        with self._write_connection() as conn:
            self._recover_expired_locked(conn, now)
            row = conn.execute(
                """SELECT * FROM simulation_jobs
                   WHERE campaign_id=? AND queue_namespace=? AND worker_pool_id=?
                     AND status='queued'
                   ORDER BY created_at, job_id LIMIT 1""",
                (
                    self.campaign_id,
                    self.queue_namespace,
                    self.worker_pool_id,
                ),
            ).fetchone()
            if row is None:
                return None
            record = self._row_to_record(row)
            try:
                # Validate from the row already read under this transaction;
                # opening a second SQLite connection while holding BEGIN
                # IMMEDIATE can otherwise contend on WAL metadata.
                self._verify_record_inputs(record)
            except IntegrityError as exc:
                conn.execute(
                    """UPDATE simulation_jobs SET status='failed', updated_at=?, error=?
                       WHERE job_id=? AND campaign_id=? AND queue_namespace=?""",
                    (now, str(exc), record.job_id, self.campaign_id, self.queue_namespace),
                )
                conn.commit()
                raise
            token = secrets.token_urlsafe(32)
            expires = now + duration
            conn.execute(
                """UPDATE simulation_jobs SET status='leased', lease_owner=?, lease_token=?,
                   lease_expires_at=?, attempt=attempt+1, updated_at=?, leased_at=?,
                   started_at=NULL, finished_at=NULL, error=NULL
                   WHERE job_id=? AND campaign_id=? AND queue_namespace=?""",
                (
                    owner, token, expires, now, now, record.job_id,
                    self.campaign_id, self.queue_namespace,
                ),
            )
            leased = self._row_to_record(
                conn.execute(
                    """SELECT * FROM simulation_jobs
                       WHERE job_id=? AND campaign_id=? AND queue_namespace=?""",
                    (record.job_id, self.campaign_id, self.queue_namespace),
                ).fetchone()
            )
        return LeasedJob(leased.as_job(), owner, token, expires, leased.attempt)

    # Short alias used by workers that call this operation simply ``lease``.
    lease = lease_next

    def _transition(self, job_id: str, owner: str, token: str, *, status: str,
                    result_summary: Mapping[str, Any] | None = None,
                    artifact_hashes: Mapping[str, str] | None = None,
                    error: str | None = None) -> JobRecord:
        if status not in {"succeeded", "failed", "timed_out", "running"}:
            raise ValueError(status)
        now = time.time()
        with self._write_connection() as conn:
            row = conn.execute(
                """SELECT * FROM simulation_jobs
                   WHERE job_id=? AND campaign_id=? AND queue_namespace=?""",
                (job_id, self.campaign_id, self.queue_namespace),
            ).fetchone()
            if row is None:
                raise KeyError(job_id)
            if row["status"] not in ACTIVE_STATUSES or row["lease_owner"] != owner or row["lease_token"] != token:
                raise LeaseError(f"invalid or expired lease for {job_id}")
            if row["lease_expires_at"] is not None and row["lease_expires_at"] <= now:
                self._recover_expired_locked(conn, now)
                conn.commit()
                raise LeaseError(f"lease expired for {job_id}")
            summary_json = None if result_summary is None else _canonical(_json_value(dict(result_summary), context="result_summary"))
            hashes_json = _canonical(dict(artifact_hashes or {}))
            conn.execute(
                """UPDATE simulation_jobs SET status=?, updated_at=?, lease_owner=NULL,
                   lease_token=NULL, lease_expires_at=NULL, result_summary=?,
                   artifact_hashes=?, error=?,
                   finished_at=CASE WHEN ? IN ('succeeded','failed','timed_out') THEN ? ELSE finished_at END
                   WHERE job_id=? AND campaign_id=? AND queue_namespace=?""",
                (
                    status, now, summary_json, hashes_json, error, status, now, job_id,
                    self.campaign_id, self.queue_namespace,
                ),
            )
            return self._row_to_record(
                conn.execute(
                    """SELECT * FROM simulation_jobs
                       WHERE job_id=? AND campaign_id=? AND queue_namespace=?""",
                    (job_id, self.campaign_id, self.queue_namespace),
                ).fetchone()
            )

    def start_running(self, job_id: str, owner: str, lease_token: str) -> JobRecord:
        now = time.time()
        with self._write_connection() as conn:
            row = conn.execute(
                """SELECT * FROM simulation_jobs
                   WHERE job_id=? AND campaign_id=? AND queue_namespace=?""",
                (job_id, self.campaign_id, self.queue_namespace),
            ).fetchone()
            if row is None:
                raise KeyError(job_id)
            if row["status"] != "leased" or row["lease_owner"] != owner or row["lease_token"] != lease_token:
                raise LeaseError(f"invalid lease for {job_id}")
            if row["lease_expires_at"] <= now:
                self._recover_expired_locked(conn, now)
                conn.commit()
                raise LeaseError(f"lease expired for {job_id}")
            conn.execute(
                """UPDATE simulation_jobs SET status='running', updated_at=?, started_at=?
                   WHERE job_id=? AND campaign_id=? AND queue_namespace=?""",
                (now, now, job_id, self.campaign_id, self.queue_namespace),
            )
            return self._row_to_record(
                conn.execute(
                    """SELECT * FROM simulation_jobs
                       WHERE job_id=? AND campaign_id=? AND queue_namespace=?""",
                    (job_id, self.campaign_id, self.queue_namespace),
                ).fetchone()
            )

    def heartbeat(self, job_id: str, owner: str, lease_token: str, *, lease_seconds: float | None = None) -> float:
        duration = self.lease_seconds if lease_seconds is None else float(lease_seconds)
        if isinstance(lease_seconds, bool) or not math.isfinite(duration) or duration <= 0:
            raise ValueError("lease_seconds must be positive")
        now = time.time()
        with self._write_connection() as conn:
            row = conn.execute(
                """SELECT status,lease_owner,lease_token,lease_expires_at
                   FROM simulation_jobs
                   WHERE job_id=? AND campaign_id=? AND queue_namespace=?""",
                (job_id, self.campaign_id, self.queue_namespace),
            ).fetchone()
            if row is None:
                raise KeyError(job_id)
            if row["status"] not in ACTIVE_STATUSES or row["lease_owner"] != owner or row["lease_token"] != lease_token or row["lease_expires_at"] <= now:
                raise LeaseError(f"invalid or expired lease for {job_id}")
            expires = now + duration
            conn.execute(
                """UPDATE simulation_jobs SET lease_expires_at=?, updated_at=?
                   WHERE job_id=? AND campaign_id=? AND queue_namespace=?""",
                (expires, now, job_id, self.campaign_id, self.queue_namespace),
            )
        return expires

    def complete_success(self, job_id: str, owner: str, lease_token: str,
                         result_summary: Mapping[str, Any] | None = None,
                         artifacts: Mapping[str, str | Path] | Iterable[str | Path] | None = None) -> JobRecord:
        summary = _json_value(dict(result_summary or {}), context="result_summary")
        now = time.time()
        # Hashing can traverse many artifacts and perform substantial I/O. It
        # must not monopolise SQLite's single writer while other workers need
        # to refresh leases. The immutable job row is revalidated under the
        # short publication transaction below before any state transition.
        record = self.get(job_id)
        if record is None:
            raise KeyError(job_id)
        if (
            record.status not in ACTIVE_STATUSES
            or record.lease_owner != owner
            or record.lease_token != lease_token
            or record.lease_expires_at is None
            or record.lease_expires_at <= now
        ):
            raise LeaseError(f"invalid or expired lease for {job_id}")
        artifact_hashes = self._hash_artifacts(record.output_dir, artifacts)
        payload = {
            "schema_version": 1,
            "job_id": job_id,
            "provenance": record.provenance,
            "result_summary": summary,
            "artifacts": artifact_hashes,
        }
        with self._write_connection() as conn:
            row = conn.execute(
                """SELECT * FROM simulation_jobs
                   WHERE job_id=? AND campaign_id=? AND queue_namespace=?""",
                (job_id, self.campaign_id, self.queue_namespace),
            ).fetchone()
            if row is None:
                raise KeyError(job_id)
            if (
                row["status"] not in ACTIVE_STATUSES
                or row["lease_owner"] != owner
                or row["lease_token"] != lease_token
                or row["lease_expires_at"] is None
                or row["lease_expires_at"] <= now
            ):
                raise LeaseError(f"invalid or expired lease for {job_id}")
            locked_record = self._row_to_record(row)
            if locked_record.output_dir != record.output_dir:
                raise IntegrityError(f"{job_id}: output_dir changed before publication")
            self._atomic_result_file(locked_record.output_dir, payload)
            conn.execute(
                """UPDATE simulation_jobs SET status='succeeded', updated_at=?, lease_owner=NULL,
                   lease_token=NULL, lease_expires_at=NULL, result_summary=?, artifact_hashes=?,
                   error=NULL, finished_at=? WHERE job_id=? AND campaign_id=? AND queue_namespace=?""",
                (
                    now, _canonical(summary), _canonical(artifact_hashes), now, job_id,
                    self.campaign_id, self.queue_namespace,
                ),
            )
            return self._row_to_record(
                conn.execute(
                    """SELECT * FROM simulation_jobs
                       WHERE job_id=? AND campaign_id=? AND queue_namespace=?""",
                    (job_id, self.campaign_id, self.queue_namespace),
                ).fetchone()
            )

    def _hash_artifacts(self, output_dir: Path, artifacts: Mapping[str, str | Path] | Iterable[str | Path] | None) -> dict[str, str]:
        if artifacts is None:
            return {}
        paths = artifacts.values() if isinstance(artifacts, Mapping) else artifacts
        result = {}
        for raw_path in paths:
            path = Path(raw_path)
            if not path.is_absolute():
                path = output_dir / path
            path = _inside(path, self.output_roots, must_exist=True, label="artifact")
            try:
                path.relative_to(output_dir)
            except ValueError as exc:
                raise PathPolicyError(f"artifact escapes job output_dir: {path}") from exc
            relative = path.relative_to(output_dir).as_posix()
            result[relative] = file_sha256(path)
        return result

    def _atomic_result_file(self, output_dir: Path, payload: Mapping[str, Any]) -> None:
        output_dir = _inside(output_dir, self.output_roots, must_exist=False, label="output_dir")
        output_dir.mkdir(parents=True, exist_ok=True)
        if _path_has_symlink(output_dir, next(root for root in self.output_roots if _is_relative_to(output_dir, root))):
            raise PathPolicyError(f"output_dir contains a symlink: {output_dir}")
        fd, temporary = tempfile.mkstemp(prefix=".result.", suffix=".tmp", dir=output_dir)
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as stream:
                json.dump(payload, stream, indent=2, sort_keys=True, ensure_ascii=True)
                stream.write("\n")
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(temporary, output_dir / "result.json")
        finally:
            try:
                os.unlink(temporary)
            except FileNotFoundError:
                pass

    def complete_failed(
        self,
        job_id: str,
        owner: str,
        lease_token: str,
        error: str,
        *,
        retry: bool = False,
    ) -> JobRecord:
        if not isinstance(error, str) or not error.strip():
            raise ValueError("error must be a non-empty string")
        if retry:
            requeued = self._requeue_if_allowed(job_id, owner, lease_token, error)
            if requeued is not None:
                return requeued
        return self._transition(job_id, owner, lease_token, status="failed", error=error)

    fail = complete_failed

    def _requeue_if_allowed(
        self, job_id: str, owner: str, lease_token: str, error: str
    ) -> JobRecord | None:
        """Atomically requeue an active job when its retry budget remains."""
        now = time.time()
        with self._write_connection() as conn:
            row = conn.execute(
                """SELECT * FROM simulation_jobs
                   WHERE job_id=? AND campaign_id=? AND queue_namespace=?""",
                (job_id, self.campaign_id, self.queue_namespace),
            ).fetchone()
            if row is None:
                raise KeyError(job_id)
            if (
                row["status"] not in ACTIVE_STATUSES
                or row["lease_owner"] != owner
                or row["lease_token"] != lease_token
                or row["lease_expires_at"] is None
                or row["lease_expires_at"] <= now
            ):
                raise LeaseError(f"invalid or expired lease for {job_id}")
            payload = json.loads(row["payload"])
            max_attempts = payload.get("max_attempts", 1)
            if (
                isinstance(max_attempts, bool)
                or not isinstance(max_attempts, int)
                or max_attempts <= row["attempt"]
            ):
                return None
            conn.execute(
                """UPDATE simulation_jobs SET status='queued', updated_at=?,
                   lease_owner=NULL, lease_token=NULL, lease_expires_at=NULL,
                   leased_at=NULL, started_at=NULL, finished_at=NULL, error=?
                   WHERE job_id=? AND campaign_id=? AND queue_namespace=?""",
                (now, error[:4000], job_id, self.campaign_id, self.queue_namespace),
            )
            return self._row_to_record(
                conn.execute(
                    """SELECT * FROM simulation_jobs
                       WHERE job_id=? AND campaign_id=? AND queue_namespace=?""",
                    (job_id, self.campaign_id, self.queue_namespace),
                ).fetchone()
            )

    def complete_timed_out(
        self,
        job_id: str,
        owner: str,
        lease_token: str,
        error: str = "simulation timed out",
        *,
        retry: bool = False,
    ) -> JobRecord:
        if not isinstance(error, str) or not error.strip():
            raise ValueError("error must be a non-empty string")
        if retry:
            requeued = self._requeue_if_allowed(job_id, owner, lease_token, error)
            if requeued is not None:
                return requeued
        return self._transition(job_id, owner, lease_token, status="timed_out", error=error)


def _is_relative_to(path: Path, root: Path) -> bool:
    try:
        path.relative_to(root)
    except ValueError:
        return False
    return True


__all__ = [
    "IntegrityError", "JobConflictError", "JobRecord", "LeaseError", "LeasedJob",
    "NamespaceError", "QueueCapacityError", "QUEUE_SCHEMA_VERSION",
    "PathPolicyError", "SimulationJob", "SimulationQueue", "SimulationQueueError",
    "file_sha256",
]
