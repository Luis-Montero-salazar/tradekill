"""Escritura atómica de JSON: nunca se ve un archivo a medias (Windows y volúmenes Docker)."""
import json
import os
import tempfile
import time
from pathlib import Path


def write_json(path, data, retries=10):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=str(path.parent), prefix=path.name + ".", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2, default=str)
            f.flush()
            os.fsync(f.fileno())
        os.chmod(tmp, 0o644)  # mkstemp crea el archivo solo para el dueño
        for i in range(retries):
            try:
                os.replace(tmp, path)
                return
            except PermissionError:  # en Windows falla si otro proceso lo está leyendo
                if i == retries - 1:
                    raise
                time.sleep(0.05 * (i + 1))
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)
