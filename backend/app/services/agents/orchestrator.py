"""Orchestrator Agent - Coordinates the multi-agent pipeline for report generation."""
import logging
import time
import uuid
from pathlib import Path

from sqlalchemy.orm import Session

from app.config import settings
from app.models.report import Report
from app.models.source import DataSource
from app.models.template import DocumentTemplate
from app.services.data_fetcher import fetch_data
from app.services.agents.style_agent import analyze_pptx_style, extract_style_profile
from app.services.agents.data_agent import analyze_data
from app.services.agents.content_agent import generate_slide_content
from app.services.agents.design_agent import generate_design_directives
from app.services.agents.template_analyst_agent import (
    analyze_template,
    build_layout_map,
    generate_template_skill,
    plan_slide_structure,
)
from app.services.generators.pptx_gen import PptxGenerator

logger = logging.getLogger(__name__)

# Progress step constants
STEP_FETCH_DATA = "1/7 데이터 수집 중..."
STEP_STYLE_ANALYSIS = "2/7 템플릿 스타일 분석 중..."
STEP_BLUEPRINT = "3/7 템플릿 스킬 생성 중 (AI)..."
STEP_DATA_ANALYSIS = "4/7 데이터 분석 중 (AI)..."
STEP_CONTENT_GEN = "5/7 슬라이드 콘텐츠 생성 중 (AI)..."
STEP_DESIGN = "6/7 디자인 향상 중..."
STEP_ASSEMBLE = "7/7 문서 조립 중..."

_STEP_MAX_RETRIES = 2


def _update_progress(report: Report, db: Session, step: str):
    """Update the report's progress step and commit."""
    report.progress_step = step
    db.commit()


def _retry_step(step_name: str, fn, *args, max_retries: int = _STEP_MAX_RETRIES):
    """Execute a pipeline step with automatic retry on failure."""
    last_exc = None
    for attempt in range(1, max_retries + 1):
        try:
            return fn(*args)
        except Exception as e:
            last_exc = e
            if attempt < max_retries:
                logger.warning(
                    "%s failed (attempt %d/%d): %s — retrying...",
                    step_name, attempt, max_retries, e,
                )
                time.sleep(2)
            else:
                logger.error("%s failed after %d attempts: %s", step_name, max_retries, e)
                raise last_exc


def _validate_data_summary(data_summary: dict) -> dict:
    """Validate data agent output and return it, or raise on failure."""
    if not isinstance(data_summary, dict):
        raise ValueError(f"Data agent returned {type(data_summary).__name__}, expected dict")
    # Ensure required keys exist with sensible defaults
    data_summary.setdefault("key_metrics", [])
    data_summary.setdefault("trends", [])
    data_summary.setdefault("chart_suggestions", [])
    data_summary.setdefault("table_suggestions", [])
    data_summary.setdefault("summary_text", "")
    return data_summary


def _validate_ai_content(ai_content: dict, max_layout: int,
                         template_slide_count: int = 0) -> dict:
    """Validate content agent output: must have slides with valid layout indices."""
    if not isinstance(ai_content, dict):
        raise ValueError(f"Content agent returned {type(ai_content).__name__}, expected dict")
    slides = ai_content.get("slides")
    if not slides or not isinstance(slides, list):
        raise ValueError(f"Content agent returned no slides (got {type(slides).__name__})")
    # Clamp layout indices and validate clone_from
    for slide in slides:
        idx = slide.get("layout_index", 0)
        if not isinstance(idx, int) or idx < 0 or idx > max_layout:
            slide["layout_index"] = min(max(idx if isinstance(idx, int) else 0, 0), max_layout)

        # Validate clone_from
        clone_from = slide.get("clone_from")
        if clone_from is not None:
            if not isinstance(clone_from, int) or clone_from < 0:
                slide["clone_from"] = 0
            elif template_slide_count > 0 and clone_from >= template_slide_count:
                logger.warning(
                    "clone_from=%d exceeds template slide count %d, clamping",
                    clone_from, template_slide_count,
                )
                slide["clone_from"] = template_slide_count - 1

            # Warn if clone_from + body used together
            if slide.get("body") and slide.get("shapes"):
                logger.warning(
                    "Slide has both 'body' and 'shapes' with clone_from=%s — 'shapes' takes priority",
                    slide.get("clone_from"),
                )

            # Validate shapes keys are strings
            shapes = slide.get("shapes")
            if shapes and isinstance(shapes, dict):
                for key in list(shapes.keys()):
                    if not isinstance(key, str):
                        shapes[str(key)] = shapes.pop(key)

    logger.info("Content validation passed: %d slides", len(slides))
    return ai_content


def run_pipeline(report: Report, db: Session) -> str:
    """Run the full multi-agent report generation pipeline.

    Each AI step is validated and retried automatically on failure.
    Returns the output file path.
    """
    template = report.template
    if not template:
        raise ValueError("Template not found")

    user_prompt = report.prompt or "Generate a professional report based on the provided data."
    skip_cache = getattr(report, "skip_cache", False) or False

    # ── Step 1: Fetch source data ──────────────────────────────────
    _update_progress(report, db, STEP_FETCH_DATA)
    logger.info("Step 1: Fetching source data for report %d", report.id)
    source_previews = {}
    for source_id in (report.source_ids or []):
        source = db.query(DataSource).filter(DataSource.id == source_id).first()
        if not source:
            logger.warning("Source %d not found, skipping", source_id)
            continue
        preview = fetch_data(source, limit=10000)
        source_previews[str(source_id)] = {
            "columns": preview.columns,
            "rows": preview.rows,
            "total_rows": preview.total_rows,
        }
    logger.info("Fetched data from %d sources", len(source_previews))

    # ── Step 2: Style analysis ─────────────────────────────────────
    _update_progress(report, db, STEP_STYLE_ANALYSIS)
    logger.info("Step 2: Analyzing template style (skip_cache=%s)", skip_cache)
    style_analysis = None if skip_cache else template.style_analysis
    if not style_analysis:
        style_analysis = analyze_pptx_style(template.file_path)
        template.style_analysis = style_analysis
        # Invalidate dependent caches
        template.template_skill = None
        template.layout_map = None
        template.template_blueprint = None
        db.commit()
    max_layout = len(style_analysis.get("slide_layouts", [])) - 1
    logger.info("Style analysis: %d layouts available", max_layout + 1)

    # ── Step 3: Template Skill + Layout Map (cached per template) ──
    _update_progress(report, db, STEP_BLUEPRINT)

    # 3a: Layout Map (Python, always succeeds)
    # Invalidate cache if archetypes key is missing (old format)
    layout_map = None if skip_cache else template.layout_map
    if layout_map and "archetypes" not in layout_map:
        logger.info("Step 3a: Layout map cache missing 'archetypes', regenerating")
        layout_map = None
    if layout_map:
        logger.info("Step 3a: Using cached layout map")
    else:
        logger.info("Step 3a: Building layout map (Python)")
        layout_map = build_layout_map(style_analysis)
        template.layout_map = layout_map
        db.commit()

    # 3b: Template Skill (LLM, cached)
    template_skill = None if skip_cache else template.template_skill
    if template_skill:
        logger.info("Step 3b: Using cached template skill")
    else:
        logger.info("Step 3b: Generating template skill with LLM")
        try:
            template_skill = _retry_step("Template Skill", generate_template_skill, style_analysis, layout_map)
        except Exception as e:
            logger.warning("Template skill generation failed, continuing without: %s", e)
            template_skill = None
        if template_skill:
            template.template_skill = template_skill
            db.commit()
            logger.info("Template skill generated and cached (%d chars)", len(template_skill))

    # 3c: Legacy blueprint — only used as fallback when skill is unavailable
    template_blueprint = None
    if not template_skill:
        template_blueprint = None if skip_cache else template.template_blueprint
        if not template_blueprint:
            logger.info("Step 3c: Generating template blueprint with LLM (skill unavailable)")
            try:
                template_blueprint = _retry_step("Template Analyst", lambda: analyze_template(style_analysis))
                template.template_blueprint = template_blueprint
                db.commit()
            except Exception as e:
                logger.warning("Template blueprint generation failed: %s", e)
                template_blueprint = None
    else:
        logger.info("Step 3c: Skipping blueprint (template skill available)")

    # ── Step 4: Data Agent (with retry + validation) ───────────────
    _update_progress(report, db, STEP_DATA_ANALYSIS)
    logger.info("Step 4: Analyzing source data with LLM")

    def _run_data_agent():
        result = analyze_data(source_previews, user_prompt)
        return _validate_data_summary(result)

    data_summary = _retry_step("Data Agent", _run_data_agent)
    logger.info("Data analysis complete")

    # ── Step 5a: Deterministic slide structure plan (no LLM) ────────
    _update_progress(report, db, STEP_CONTENT_GEN)
    template_slide_count = style_analysis.get("slide_count", 0)

    slide_plan = None
    archetypes = layout_map.get("archetypes", []) if layout_map else []
    if archetypes:
        logger.info("Step 5a: Planning slide structure with LLM (%d archetypes available)", len(archetypes))
        slide_plan = plan_slide_structure(
            layout_map, data_summary, user_prompt, style_analysis, template_skill,
        )
    else:
        logger.info("Step 5a: No archetypes — skipping structure plan (Layout Mode)")

    # ── Step 5b: Content generation (LLM, constrained by slide_plan) ──
    logger.info("Step 5b: Generating slide content with LLM (slide_plan=%s)",
                "yes" if slide_plan else "no")

    def _run_content_agent():
        result = generate_slide_content(
            style_analysis, data_summary, user_prompt,
            template_blueprint=template_blueprint,
            template_skill=template_skill,
            layout_map=layout_map,
            slide_plan=slide_plan,
        )
        # Step 5c: structure enforcement is already done inside content_agent
        return _validate_ai_content(result, max_layout, template_slide_count)

    ai_content = _retry_step("Content Agent", _run_content_agent)
    logger.info("Content generation complete: %d slides", len(ai_content.get("slides", [])))

    # Inject style profile and report name
    style_profile = extract_style_profile(style_analysis)
    ai_content["style_profile"] = style_profile
    ai_content["report_name"] = report.name

    # ── Step 5c: Design Enhancement ──────────────────────────────
    if settings.DESIGN_AGENT_ENABLED:
        _update_progress(report, db, STEP_DESIGN)
        logger.info("Step 5c: Generating design directives (level=%s)", settings.DESIGN_AGENT_LEVEL)
        design_directives = generate_design_directives(
            ai_content, style_analysis, style_profile, data_summary,
            design_level=settings.DESIGN_AGENT_LEVEL,
        )
        ai_content["design_directives"] = design_directives
    else:
        logger.info("Step 5c: Design agent disabled, skipping")

    # Save AI content for debugging/regeneration
    report.ai_content = ai_content
    db.commit()

    # ── Step 6: Assemble PPTX ─────────────────────────────────────
    _update_progress(report, db, STEP_ASSEMBLE)
    logger.info("Step 6: Assembling PPTX document")
    output_id = uuid.uuid4().hex[:12]
    output_path = str(settings.OUTPUT_DIR / f"{output_id}.pptx")

    generator = PptxGenerator()
    generator.generate(template.file_path, ai_content, output_path)

    # Validate output file
    output_file = Path(output_path)
    if not output_file.exists() or output_file.stat().st_size == 0:
        raise RuntimeError(f"PPTX assembly produced empty or missing file: {output_path}")

    logger.info("Pipeline complete: %s", output_path)
    return output_path
