import os
import sys
import posixpath
from types import SimpleNamespace
from unittest.mock import MagicMock

# Add backend to path so we can import modules if dependencies are installed
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "../../backend")))


def _import_sftp_resolver():
    try:
        from sftp_client import _resolve_safe_remote_path
        return _resolve_safe_remote_path
    except Exception:
        # Fallback for minimal environments without paramiko: load function directly via AST/exec
        sftp_path = os.path.abspath(os.path.join(os.path.dirname(__file__), "../../backend/sftp_client.py"))
        with open(sftp_path, "r", encoding="utf-8") as f:
            source = f.read()
        ns = {"posixpath": posixpath}
        start = source.index("def _resolve_safe_remote_path(")
        end = source.index("\n\ndef download_file(")
        exec(source[start:end], ns)
        return ns["_resolve_safe_remote_path"]


def _load_main_helpers():
    main_path = os.path.abspath(os.path.join(os.path.dirname(__file__), "../../backend/main.py"))
    with open(main_path, "r", encoding="utf-8") as f:
        source = f.read()

    class _FakeHTTPException(Exception):
        def __init__(self, status_code, detail=""):
            self.status_code = status_code
            self.detail = detail
            super().__init__(f"{status_code}: {detail}")

    ns = {
        "os": os,
        "HTTPException": _FakeHTTPException,
        "models": SimpleNamespace(
            Event=SimpleNamespace(
                file_path=MagicMock(),
                thumbnail_path=MagicMock(),
            )
        ),
    }
    start = source.index("def _is_inside_dir(")
    end = source.index("\n@app.get(\"/media/{file_path:path}\")")
    exec(source[start:end], ns)
    return ns["_is_sensitive_data_path"], ns["_check_viewer_media_access"], _FakeHTTPException


def test_sftp_remote_path_confinement():
    resolve = _import_sftp_resolver()
    profile = SimpleNamespace(sftp_remote_path="/nvr")

    # Allowed paths inside base
    assert resolve(profile, "/nvr/cam1/video.mp4") == "/nvr/cam1/video.mp4"
    assert resolve(profile, "nvr/cam1/video.mp4") == "/nvr/cam1/video.mp4"
    assert resolve(profile, "/nvr/sub/../cam1/video.mp4") == "/nvr/cam1/video.mp4"

    # Blocked paths outside base
    assert resolve(profile, "/etc/passwd") is None
    assert resolve(profile, "/etc/hostname") is None
    assert resolve(profile, "/nvr/../../etc/passwd") is None
    assert resolve(profile, "/nvr_other/file.mp4") is None
    assert resolve(profile, "/nvr/secret\x00.mp4") is None
    assert resolve(profile, "") is None


def test_sensitive_data_paths_blocked():
    is_sensitive, _, _ = _load_main_helpers()

    # Blocked sensitive files/directories
    assert is_sensitive("/data/sftp_encryption.key") is True
    assert is_sensitive("/data/logs/backend.log") is True
    assert is_sensitive("/data/logs/engine.log") is True
    assert is_sensitive("/data/cache/sftp/abc_secret") is True
    assert is_sensitive("/data/vibenvr.db") is True
    assert is_sensitive("/data/vibenvr.db-wal") is True
    assert is_sensitive("/data/vibenvr.db-shm") is True
    assert is_sensitive("/data/vibenvr.db-journal") is True

    # Allowed media paths
    assert is_sensitive("/data/recordings/cam1/2026-01-01/event.mp4") is False
    assert is_sensitive("/data/snapshots/cam1/snap.jpg") is False
    assert is_sensitive("/storage/nvr/cam1/event.mp4") is False


def test_viewer_media_rbac():
    _, check_access, FakeHTTPException = _load_main_helpers()

    # Prepare mock crud module
    mock_crud = MagicMock()
    sys.modules["crud"] = mock_crud
    try:
        # 1. Admin is always allowed
        admin = SimpleNamespace(id=1, role="admin", restrict_camera_access=False)
        check_access(MagicMock(), admin, ["/data/recordings/cam2/video.mp4"])

        # 2. Unrestricted viewer is allowed
        unrestricted_viewer = SimpleNamespace(id=2, role="viewer", restrict_camera_access=False)
        check_access(MagicMock(), unrestricted_viewer, ["/data/recordings/cam2/video.mp4"])

        # 3. Restricted viewer accessing allowed camera -> OK
        restricted_viewer = SimpleNamespace(id=3, role="viewer", restrict_camera_access=True)
        mock_crud.get_allowed_camera_ids_for_user.return_value = [1]
        db_allowed = MagicMock()
        db_allowed.query.return_value.filter.return_value.first.return_value = SimpleNamespace(camera_id=1)
        check_access(db_allowed, restricted_viewer, ["/data/recordings/cam1/video.mp4"])

        # 4. Restricted viewer accessing disallowed camera -> 403
        db_denied = MagicMock()
        db_denied.query.return_value.filter.return_value.first.return_value = SimpleNamespace(camera_id=2)
        try:
            check_access(db_denied, restricted_viewer, ["/data/recordings/cam2/video.mp4"])
            raise AssertionError("Expected 403 for disallowed camera")
        except FakeHTTPException as exc:
            assert exc.status_code == 403

        # 5. Restricted viewer accessing unindexed file -> 403
        db_missing = MagicMock()
        db_missing.query.return_value.filter.return_value.first.return_value = None
        try:
            check_access(db_missing, restricted_viewer, ["/data/recordings/other/unknown.mp4"])
            raise AssertionError("Expected 403 for unindexed file")
        except FakeHTTPException as exc:
            assert exc.status_code == 403
    finally:
        sys.modules.pop("crud", None)


if __name__ == "__main__":
    test_sftp_remote_path_confinement()
    test_sensitive_data_paths_blocked()
    test_viewer_media_rbac()
    print("OK: all GHSA-q32g-54j2-42qp security tests passed.")
