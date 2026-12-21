"""Download the Docling models the layout + OCR lanes use (target of `make docling-models`).

Pinned by the installed Docling release (docling==2.159.1 in uv.lock): it names the Hugging Face repo + revision of the
layout and TableFormer models and the RapidOCR model files. Only those three are fetched (no VLM, picture classifier,
code/formula or form models). Writes `models.json` (Docling version, repo revisions, sha256 of every file) next to the
models; `footnote.ingest.lanes.docling_lane.versions()` copies it into `ConvertDetail.docling`. The lanes then run
offline from `ingest.docling_artifacts_dir`.
"""

from __future__ import annotations

import hashlib
import importlib.metadata as im
import json
import sys
from pathlib import Path

import yaml  # pyyaml is a core dependency

ROOT = Path(__file__).resolve().parents[1]
MANIFEST = "models.json"
OCR_BACKEND = "onnxruntime"  # RapidOCR backend (the torch backend ships pre-zipfile .pth checkpoints)
TABLEFORMER_REVISION = "v2.3.0"  # TableStructureModel.download_models pins this in docling 2.159.1


def rapidocr_lang(languages: list[str]) -> str:
    """RapidOCR runs one recognizer per run: the first configured language as a BCP-47 tag (PP-OCRv6 covers de+en)."""
    return f"iso:{languages[0]}" if languages else "iso:de"


def file_hashes(root: Path) -> dict[str, str]:
    """sha256 of every model file under root (sorted, relative paths); skips the manifest and HF cache metadata."""
    out: dict[str, str] = {}
    for p in sorted(root.rglob("*")):
        if not p.is_file() or p.name == MANIFEST or ".cache" in p.relative_to(root).parts:
            continue
        out[p.relative_to(root).as_posix()] = hashlib.sha256(p.read_bytes()).hexdigest()
    return out


def hf_commits(root: Path) -> dict[str, str]:
    """Resolved Hugging Face commit per model folder (first line of huggingface_hub's download metadata)."""
    out: dict[str, str] = {}
    for d in sorted(p for p in root.iterdir() if p.is_dir()):
        meta = sorted((d / ".cache" / "huggingface" / "download").glob("*.metadata"))
        commits = sorted({m.read_text(encoding="utf-8").splitlines()[0] for m in meta if m.stat().st_size})
        if commits:
            out[d.name] = ",".join(commits)
    return out


def main() -> int:
    ingest = yaml.safe_load((ROOT / "config" / "settings.yaml").read_text(encoding="utf-8"))["ingest"]
    out = ROOT / ingest["docling_artifacts_dir"]
    lang = rapidocr_lang(list(ingest.get("ocr_languages") or []))

    from docling.datamodel.pipeline_options import LayoutObjectDetectionOptions
    from docling.models.stages.table_structure.table_structure_model import TableStructureModel
    from docling.utils.model_downloader import download_models

    download_models(
        out,
        with_layout=True,
        with_tableformer=True,
        with_form_field_classifier=False,
        with_code_formula=False,
        with_picture_classifier=False,
        with_rapidocr=True,
        rapidocr_models=[f"{OCR_BACKEND}:{lang}"],
    )
    spec = LayoutObjectDetectionOptions().model_spec
    manifest = {
        "docling": im.version("docling"),
        "docling_ibm_models": im.version("docling-ibm-models"),
        "rapidocr": im.version("rapidocr"),
        "layout": f"{spec.repo_id}@{spec.revision}",
        "tableformer": f"{TableStructureModel._model_repo_folder}@{TABLEFORMER_REVISION}",
        "ocr": f"rapidocr {OCR_BACKEND} {lang}",
        "commits": hf_commits(out),
        "files": file_hashes(out),
    }
    (out / MANIFEST).write_text(json.dumps(manifest, indent=1, sort_keys=True) + "\n", encoding="utf-8")
    print(f"docling models: {ingest['docling_artifacts_dir']} ({len(manifest['files'])} files)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
