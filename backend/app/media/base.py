"""Interface commune des moteurs de génération multimédia (local CPU ou GPU Kaggle)."""
from abc import ABC, abstractmethod

class MediaBackend(ABC):
    name = "base"
    @abstractmethod
    def images(self, ctx, tasks: list[dict]) -> dict: ...      # {task_id: Path png}
    @abstractmethod
    def clips(self, ctx, tasks: list[dict], on_progress) -> dict: ...  # {task_id: Path mp4}
    @abstractmethod
    def speech(self, ctx, tasks: list[dict]) -> dict: ...      # {task_id: Path wav 48 kHz / 24 bits}
    def describe(self) -> str: return self.name

def get_backend(name: str | None = None, stage: str | None = None) -> "MediaBackend":
    """stage : « environment » / « storyboard » restent en local en mode éco (aucune heure GPU pour de simples aperçus)."""
    from .. import settings_store
    name = name or settings_store.get("gpu_backend")
    if name == "kaggle" and stage in ("environment", "storyboard") and str(settings_store.get("gpu_eco")) == "1": name = "local"
    if name == "kaggle":
        from .kaggle import KaggleBackend; return KaggleBackend()
    from .local_cpu import LocalBackend; return LocalBackend()
