"""P2-A tmp: the /dev/shm work dir is gone after success and after an exception; TMPDIR points into it."""

import os
import stat
import tempfile

import pytest

from footnote.ingest.tmp import shm_workdir, tmpdir_env


def test_shm_dir_removed_after_success_and_error(tmp_path):
    with shm_workdir("job-1", shm_dir=tmp_path) as wd:
        assert wd.name == "footnote-job-1" and stat.S_IMODE(wd.stat().st_mode) == 0o700
        (wd / "doc.pdf").write_bytes(b"x")
    assert not wd.exists()
    with pytest.raises(RuntimeError), shm_workdir("job-2", shm_dir=tmp_path) as wd2:
        (wd2 / "doc.pdf").write_bytes(b"x")
        raise RuntimeError("boom")
    assert not wd2.exists() and list(tmp_path.iterdir()) == []


def test_bad_job_names_are_refused(tmp_path):
    with pytest.raises(ValueError), shm_workdir("../x", shm_dir=tmp_path):
        pass


def test_tmpdir_env_points_temp_files_into_the_workdir_and_restores(tmp_path, monkeypatch):
    monkeypatch.setenv("TMPDIR", "/somewhere/else")
    monkeypatch.delenv("TEMP", raising=False)
    before = tempfile.tempdir
    with shm_workdir("job-3", shm_dir=tmp_path) as wd, tmpdir_env(wd):
        assert os.environ["TMPDIR"] == os.environ["TEMP"] == os.environ["TMP"] == str(wd)
        with tempfile.NamedTemporaryFile(delete=False) as f:
            assert os.path.dirname(f.name) == str(wd)
        assert tempfile.mkdtemp().startswith(str(wd))
    assert os.environ["TMPDIR"] == "/somewhere/else" and "TEMP" not in os.environ
    assert tempfile.tempdir == before and list(tmp_path.iterdir()) == []
