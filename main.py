import asyncio
import json
from datetime import datetime

import typer
from dotenv import load_dotenv
from rich import box
from rich.console import Console
from rich.panel import Panel
from rich.table import Table

load_dotenv()

from config.profile import CV_PROFILE, SEARCH_CONFIG
from src.generator.cover_letter import generate_cover_letter, generate_recruiter_message
from src.logging_config import get_logger
from src.matcher.scorer import score_job
from src.settings import EXPORTS_DIR
from src.sources import fetch_jobs
from src.storage.database import (
    VALID_STATUSES,
    get_all_jobs,
    get_job_urls,
    get_top_jobs,
    init_db,
    save_job,
    update_job_status,
)

app = typer.Typer(help="Job Bot: public job boards, AI scoring and cover letters")
console = Console()
log = get_logger("cli")

# Mismo límite en `results`, `show`, `export` y `mark` para que la numeración coincida
RESULTS_LIMIT = 50


async def _run_search():
    await init_db()

    console.print(Panel.fit(
        f"[bold cyan]Job Bot[/bold cyan]\n"
        f"Candidato: [green]{CV_PROFILE['name']}[/green]\n"
        f"Buscando: {', '.join(SEARCH_CONFIG['keywords'][:3])}...\n"
        "Fuentes: bolsas de empleo públicas (API/RSS)",
        border_style="cyan"
    ))

    processed = 0
    recommended = 0

    jobs = await asyncio.to_thread(
        fetch_jobs, SEARCH_CONFIG["keywords"], SEARCH_CONFIG["max_jobs_per_run"],
        known_urls=await get_job_urls(),
    )
    for job in jobs:
        log.info("Analizando: %s @ %s", job["title"], job["company"])

        try:
            score_result = await score_job(job)
            score = score_result.get("score", 0)
            rec = score_result.get("recommended", False)
            log.info("Score %s/100 | Recomendado: %s", score, rec)

            cover_letter = ""
            recruiter_msg = ""

            if rec:
                recommended += 1
                log.info("Generando cover letter para %s", job["title"])
                cover_letter = await generate_cover_letter(job, score_result)
                recruiter_msg = await generate_recruiter_message(job, score_result)

            await save_job(job, score_result, cover_letter, recruiter_msg)
            processed += 1

        except Exception as e:
            log.exception("Error procesando '%s': %s", job.get("title", "?"), e)
            continue

    console.print(Panel.fit(
        f"[bold green]Búsqueda completada[/bold green]\n"
        f"Procesados: {processed} | Recomendados: {recommended}",
        border_style="green"
    ))


async def _show_results(top_only: bool = True):
    await init_db()
    jobs = await get_top_jobs(RESULTS_LIMIT) if top_only else await get_all_jobs()

    if not jobs:
        console.print("[yellow]No hay empleos en la base de datos. Ejecutá primero: python main.py search[/yellow]")
        return

    table = Table(title="Empleos encontrados", box=box.ROUNDED, show_lines=True)
    table.add_column("#", style="dim", width=3)
    table.add_column("Score", justify="center", width=7)
    table.add_column("Título", style="bold", width=28)
    table.add_column("Empresa", width=18)
    table.add_column("Estado", width=10)
    table.add_column("Match", width=33)

    for i, job in enumerate(jobs, 1):
        score = job.get("score", 0)
        score_str = f"[green]{score}[/green]" if score >= 70 else f"[yellow]{score}[/yellow]"
        try:
            reasons = json.loads(job.get("match_reasons", "[]"))
            match_str = reasons[0] if reasons else "-"
        except Exception:
            match_str = "-"

        table.add_row(
            str(i),
            score_str,
            job.get("title", "")[:26],
            job.get("company", "")[:16],
            job.get("status", "")[:10],
            match_str[:31],
        )

    console.print(table)


async def _show_cover_letter(job_num: int, all_jobs: bool = False):
    await init_db()
    jobs = await get_all_jobs() if all_jobs else await get_top_jobs(RESULTS_LIMIT)
    if job_num < 1 or job_num > len(jobs):
        console.print(f"[red]Número inválido. Hay {len(jobs)} empleos en la lista.[/red]")
        return

    job = jobs[job_num - 1]
    console.print(Panel(
        f"[bold]{job.get('title')} @ {job.get('company')}[/bold]\n"
        f"Score: {job.get('score')}/100 | Estado: {job.get('status')} | {job.get('url', '')}\n\n"
        f"[cyan]--- COVER LETTER ---[/cyan]\n\n"
        f"{job.get('cover_letter', 'No generada')}\n\n"
        f"[cyan]--- MENSAJE PARA EL RECLUTADOR ---[/cyan]\n\n"
        f"{job.get('recruiter_message') or 'No generado'}",
        title="Detalle del empleo",
        border_style="cyan",
    ))


async def _export_jobs(all_jobs: bool = False):
    await init_db()
    jobs = await get_all_jobs() if all_jobs else await get_top_jobs(RESULTS_LIMIT)
    if not jobs:
        console.print("[yellow]No hay empleos para exportar. Ejecutá primero: python main.py search[/yellow]")
        return

    today = datetime.now().strftime("%Y-%m-%d")
    EXPORTS_DIR.mkdir(parents=True, exist_ok=True)
    path = EXPORTS_DIR / f"empleos_{today}.md"

    lines = [f"# Empleos encontrados — {today}", ""]
    for i, job in enumerate(jobs, 1):
        try:
            reasons = "; ".join(json.loads(job.get("match_reasons", "[]")))
        except Exception:
            reasons = ""

        lines += [
            f"## {i}. {job.get('title', '')} — {job.get('company', '')} ({job.get('score', 0)}/100)",
            "",
            f"- **Ubicación:** {job.get('location', '')}",
            f"- **Estado:** {job.get('status', '')}",
            f"- **Link:** {job.get('url', '')}",
            f"- **Encontrado:** {(job.get('created_at') or '')[:10]}",
            f"- **Match:** {reasons}",
            "",
        ]
        if job.get("cover_letter"):
            lines += ["### Cover letter", "", job["cover_letter"], ""]
        if job.get("recruiter_message"):
            lines += ["### Mensaje para el reclutador", "", job["recruiter_message"], ""]
        lines += ["---", ""]

    path.write_text("\n".join(lines), encoding="utf-8")
    console.print(f"[green]Exportados {len(jobs)} empleos a:[/green] {path}")
    log.info("Exportados %s empleos a %s", len(jobs), path)


async def _mark_job(job_num: int, status: str, all_jobs: bool = False):
    await init_db()
    jobs = await get_all_jobs() if all_jobs else await get_top_jobs(RESULTS_LIMIT)
    if job_num < 1 or job_num > len(jobs):
        console.print(f"[red]Número inválido. Hay {len(jobs)} empleos en la lista.[/red]")
        return
    job = jobs[job_num - 1]
    changed = await update_job_status(job["url"], status)
    if changed:
        console.print(f"[green]Empleo #{job_num} ({job['title']}) marcado como '{status}'.[/green]")
    else:
        console.print("[yellow]No se actualizó (¿URL no encontrada?).[/yellow]")


@app.command("search")
def search():
    """Buscar nuevos empleos en bolsas públicas y analizarlos."""
    asyncio.run(_run_search())


@app.command("results")
def results(all_jobs: bool = typer.Option(False, "--all", help="Mostrar todos los empleos, no solo los recomendados")):
    """Ver empleos encontrados y sus scores."""
    asyncio.run(_show_results(top_only=not all_jobs))


@app.command("export")
def export(all_jobs: bool = typer.Option(False, "--all", help="Exportar todos los empleos, no solo los recomendados")):
    """Exportar empleos a un archivo Markdown con fecha en exports/."""
    asyncio.run(_export_jobs(all_jobs=all_jobs))


@app.command("show")
def show(
    number: int = typer.Argument(..., help="Número del empleo de la lista de resultados"),
    all_jobs: bool = typer.Option(False, "--all", help="Numerar sobre la lista completa (results --all)"),
):
    """Ver la carta y el mensaje al reclutador de una oferta."""
    asyncio.run(_show_cover_letter(number, all_jobs=all_jobs))


@app.command("mark")
def mark(
    number: int = typer.Argument(..., help="Número del empleo de la lista de resultados"),
    status: str = typer.Argument(..., help=f"Nuevo estado. Válidos: {', '.join(VALID_STATUSES)}"),
    all_jobs: bool = typer.Option(False, "--all", help="Numerar sobre la lista completa (results --all)"),
):
    """Marcar el estado de un empleo (found/analyzed/applied/interview/rejected/discarded)."""
    if status not in VALID_STATUSES:
        console.print(f"[red]Estado inválido. Válidos: {', '.join(VALID_STATUSES)}[/red]")
        raise typer.Exit(code=1)
    asyncio.run(_mark_job(number, status, all_jobs=all_jobs))


if __name__ == "__main__":
    app()
