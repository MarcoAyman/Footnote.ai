from footnote.runs import gpulock
from footnote.runs.gpulock import GpuLock, gpu_check


def test_busy_when_lock_held(settings, tmp_path, monkeypatch):
    s = settings
    monkeypatch.setattr(gpulock, "_gpu_processes", list)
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
    monkeypatch.setattr(gpulock, "_gpu_processes", list)
    monkeypatch.setattr(gpulock, "_ollama_loaded", lambda _s: [("other:7b", 6000)])
    ok, reasons = gpu_check(settings=settings)
    assert not ok and "other:7b" in reasons[0]


def test_no_nvidia_smi_is_ok_with_note(settings, monkeypatch):
    monkeypatch.setattr(gpulock, "_gpu_processes", lambda: None)
    monkeypatch.setattr(gpulock, "_ollama_loaded", lambda _s: None)
    ok, reasons = gpu_check(settings=settings)
    assert ok and any(r.startswith("note:") for r in reasons)


def test_only_ollama_runner_is_not_busy(settings, monkeypatch):
    # The runner holds more than /api/ps size_vram (CUDA context, compute buffers): that is not another process.
    monkeypatch.setattr(gpulock, "_gpu_processes", lambda: [(111, 7600)])
    monkeypatch.setattr(gpulock, "_ollama_loaded", lambda _s: [("qwen3.5:9b-16k", 7000)])
    ok, reasons = gpu_check(settings=settings)
    assert ok, reasons


def test_two_ollama_runners_are_not_busy(settings, monkeypatch):
    monkeypatch.setattr(gpulock, "_gpu_processes", lambda: [(111, 7600), (112, 1500)])
    monkeypatch.setattr(
        gpulock, "_ollama_loaded", lambda _s: [("qwen3.5:9b-16k", 7000), ("qwen3-embedding:0.6b", 640)]
    )
    ok, reasons = gpu_check(settings=settings)
    assert ok, reasons


def test_foreign_process_beside_ollama_is_busy(settings, monkeypatch):
    # A 5000 MB process is smaller than the 7000 MB Ollama model but still leaves no room for a run.
    monkeypatch.setattr(gpulock, "_gpu_processes", lambda: [(111, 7600), (222, 5000)])
    monkeypatch.setattr(gpulock, "_ollama_loaded", lambda _s: [("qwen3.5:9b-16k", 7000)])
    ok, reasons = gpu_check(settings=settings)
    assert not ok and any("222" in r for r in reasons)


def test_busy_rule_uses_the_documented_margin(settings, monkeypatch):
    limit = settings.gpu.busy_vram_mb
    margin = gpulock.RUNNER_OVERHEAD_MB
    monkeypatch.setattr(gpulock, "_ollama_loaded", lambda _s: [("qwen3.5:9b-16k", 7000)])
    monkeypatch.setattr(gpulock, "_gpu_processes", lambda: [(1, 7000 + margin + limit)])
    assert gpu_check(settings=settings)[0]
    monkeypatch.setattr(gpulock, "_gpu_processes", lambda: [(1, 7000 + margin + limit + 1)])
    assert not gpu_check(settings=settings)[0]
