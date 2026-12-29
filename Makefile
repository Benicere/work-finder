# Interfaz única y portable (Linux/macOS/CI). En Windows usar uv directamente
# o instalar make (choco install make).
.DEFAULT_GOAL := help
.PHONY: help install test lint fmt run results export ci docker-build docker-run clean

help: ## Mostrar esta ayuda
	@grep -E '^[a-zA-Z_-]+:.*?## .*$$' $(MAKEFILE_LIST) | awk 'BEGIN{FS=":.*?## "}{printf "  \033[36m%-14s\033[0m %s\n", $$1, $$2}'

install: ## Instalar dependencias (runtime + dev) con uv
	uv sync

test: ## Correr los tests (pytest, offline)
	uv run pytest

lint: ## Lintear el código con ruff
	uv run ruff check .

fmt: ## Formatear el código con ruff
	uv run ruff format .

run: ## Ejecutar una búsqueda de empleos
	uv run python main.py search

results: ## Mostrar resultados
	uv run python main.py results

export: ## Exportar resultados a exports/*.md
	uv run python main.py export

ci: lint test ## Pipeline de CI local: lint + tests

docker-build: ## Construir la imagen Docker
	docker build -t work-finder:latest .

docker-run: ## Correr una búsqueda dentro de Docker
	docker compose run --rm work-finder search

clean: ## Borrar caches y artefactos temporales
	rm -rf .pytest_cache .ruff_cache **/__pycache__
