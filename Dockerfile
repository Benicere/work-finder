# Imagen reproducible para correr el bot clásico en Linux/CI.
FROM python:3.12-slim

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1

# uv (gestor de paquetes y entornos)
COPY --from=ghcr.io/astral-sh/uv:latest /uv /uvx /bin/

WORKDIR /app

# 1) Dependencias (capa cacheable): solo metadata primero
COPY pyproject.toml uv.lock* ./
RUN uv sync --no-dev --no-install-project

# 2) Código
COPY . .

# 3) Usuario no-root
RUN useradd -m appuser && chown -R appuser /app
USER appuser

# Por defecto ejecuta una búsqueda; se puede sobreescribir:
#   docker run --rm work-finder results
ENTRYPOINT ["uv", "run", "python", "main.py"]
CMD ["search"]
