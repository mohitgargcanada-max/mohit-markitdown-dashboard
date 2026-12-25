"""One place that decides how Whisper runs: batched on an NVIDIA GPU, else on the CPU."""
import os
import sysconfig
from functools import lru_cache
from pathlib import Path


@lru_cache(maxsize=None)
def has_gpu() -> bool:
    import ctranslate2
    if not ctranslate2.get_cuda_device_count():
        return False
    for bin_dir in (Path(sysconfig.get_paths()["purelib"]) / "nvidia").glob("*/bin"):
        os.environ["PATH"] = f"{bin_dir}{os.pathsep}{os.environ['PATH']}"   # CUDA DLLs from pip
    return True


@lru_cache(maxsize=2)
def _model(size: str, device: str, compute_type: str):
    from faster_whisper import WhisperModel   # loaded once, reused across files
    return WhisperModel(size, device=device, compute_type=compute_type)


def transcribe(path: str, task: str, cpu_size: str = "base", **options):
    """(segments, info), like WhisperModel.transcribe."""
    if not has_gpu():
        return _model(cpu_size, "cpu", "int8").transcribe(path, task=task, **options)
    from faster_whisper import BatchedInferencePipeline
    pipeline = BatchedInferencePipeline(_model("large-v3", "cuda", "float16"))
    return pipeline.transcribe(path, task=task, batch_size=16, without_timestamps=False, **options)


def release() -> None:
    """Drop the loaded Whisper models so another model can use the GPU."""
    if _model.cache_info().currsize:
        _model.cache_clear()
        import gc
        gc.collect()
