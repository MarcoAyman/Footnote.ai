from footnote.runs import gpulock
from footnote.runs.gpulock import GpuLock, gpu_check


def test_busy_when_lock_held(settings, tmp_path, monkeypatch):
    s = settings
    monkeypatch.setattr(gpulock, "_gpu_processes", lambda: [])
    monkeypatch.setattr(gpulock, "_ollama_loaded", lambda _s: [])
    with GpuLock("ingest", s.resolve(s.gpu.lock_path)):
        ok, reasons = gpu_check(settings=s)
    assert not ok and any("lock" in r for r in reasons)


def test_other_process_over_threshold(settings, monkeypatch):
    monkeypatch.setattr(gpulock, "_gpu_processes", lambda: [(4242, 5000)])
    monkeypatch.setattr(gpulock, "_ollama_loaded", lambda _s: [])
    ok, reasons = gpu_check(threshold_mb=1000, settings=settings)
    assert not ok and any("4242" in r for r in reasons)
    ok, _ = gpu_check(threshold_mb=9000, settings=settings)
    assert ok


def test_foreign_ollama_model_busy(settings, monkeypatch):
    monkeypatch.setattr(gpulock, "_gpu_processes", lambda: [])
    monkeypatch.setattr(gpulock, "_ollama_loaded", lambda _s: [("other:7b", 6000)])
    ok, reasons = gpu_check(settings=settings)
    assert not ok and "other:7b" in reasons[0]


def test_no_nvidia_smi_is_ok_with_note(settings, monkeypatch):
    monkeypatch.setattr(gpulock, "_gpu_processes", lambda: None)
    monkeypatch.setattr(gpulock, "_ollama_loaded", lambda _s: None)
    ok, reasons = gpu_check(settings=settings)
    assert ok and any(r.startswith("note:") for r in reasons)
