# 0003 — La IA del radar corre local (Ollama); DeepSeek queda opcional y apagado

> **Clase:** HISTÓRICO · **Estado:** VIGENTE · **Fecha:** 01/12/2026
> Escrita el 04/12/2026 a partir de lo que ya decían `CLAUDE.md` y el código. Las alternativas
> descartadas son una reconstrucción: en su momento no quedaron escritas.

## Contexto

El radar evalúa cada oferta con un modelo y escribe una nota para el reclutador. Para eso le pasa el
perfil, que incluye un resumen libre y evidencias (datos personales). La PC también se usa para
jugar.

## Decisión

- Camino principal: **Ollama local** con el modelo de `WF_MODELO`, administrado por el guardián de
  recursos (`src/radar/recursos.py`): tope de VRAM y RAM, sin GPU durante una partida.
- **DeepSeek** es un respaldo opcional y **apagado** por defecto: solo se usa con `WF_DEEPSEEK=1` y
  `DEEPSEEK_API_KEY`. Cuando se usa, recibe el perfil **sin** resumen libre ni evidencias
  (`ia.preparar` es el único lugar que lo decide).
- Si no hay recursos y DeepSeek está apagado, el radar espera al próximo ciclo.

## Por qué

- Gratis y sin mandar datos personales afuera.
- La GPU es compartida con juegos: el guardián evita colgar la PC.
- Alternativa descartada: una API externa como camino principal. Costo por oferta y el perfil
  saliendo de la PC.
- No se reusa la clave de DeepSeek del bot de trading: cada proyecto tiene sus secretos.

## Consecuencias

- Con la PC ocupada, la evaluación se demora. Para no perder las mejores, una oferta de media jornada
  con puntaje rápido ≥ `WF_UMBRAL_SIN_IA` abre ventana sin IA.
- La calidad depende de un modelo chico: la salida siempre pasa por el validador (Pydantic) y por
  reglas duras de rechazo.

## Qué la reabriría

Que el modelo local no alcance la calidad necesaria según una calibración escrita, o que la PC deje
de tener GPU.
