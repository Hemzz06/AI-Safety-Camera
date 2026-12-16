from dataclasses import dataclass, field
from threading import RLock
from typing import Any, Callable


@dataclass
class ModelState:
    name: str
    ready: bool = False
    error: str | None = None
    model: Any = field(default=None, repr=False)


class ModelManager:
    """Explicit model registry. A model is ready only after its loader succeeds."""
    def __init__(self) -> None:
        self._loaders: dict[str, Callable[[], Any]] = {}
        self._states: dict[str, ModelState] = {}
        self._lock = RLock()

    def register(self, name: str, loader: Callable[[], Any]) -> None:
        with self._lock:
            self._loaders[name] = loader
            self._states[name] = ModelState(name=name)

    def load(self, name: str) -> ModelState:
        with self._lock:
            if name not in self._loaders:
                raise KeyError(name)
            state = self._states[name]
            try:
                loaded = self._loaders[name]()
                if loaded is None:
                    raise RuntimeError("Model loader returned no model")
                state.model, state.ready, state.error = loaded, True, None
            except Exception as exc:
                state.model, state.ready, state.error = None, False, str(exc)
            return state

    def get(self, name: str) -> ModelState | None:
        with self._lock:
            return self._states.get(name)

    def status(self) -> list[dict[str, Any]]:
        with self._lock:
            return [{"name": s.name, "ready": s.ready, "error": s.error} for s in self._states.values()]
