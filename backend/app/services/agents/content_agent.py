"""Content Agent - Generates structured slide content using LLM."""
import json
import logging

from app.config import settings
from app.services.llm_client import LLMClient

logger = logging.getLogger(__name__)

SYSTEM_PROMPT = """You are a presentation content generation agent. Your job is to create structured slide content for a PowerPoint presentation.

You will receive:
1. Template Writing Skill (if available) — a detailed style guide extracted from the template
2. Layout Map (if available) — layout roles and recommended slide flow
3. Template style analysis (available layouts, slide dimensions, fonts, colors)
4. Data summary (key metrics, trends, chart/table suggestions)
5. User's prompt describing the desired report
6. Template Blueprint (if available) — a structural analysis of the template

Rules:
- Use layout_index 0 for title slides
- The title of layout_index 0 will be automatically replaced with the Report Name, so focus on the subtitle field for that slide
- Use other available layout indices for content slides
- Include a mix of text, tables, and charts where appropriate
- Keep text concise and presentation-friendly (bullet points, not paragraphs)
- Do NOT include formatting instructions in the text (e.g., "bold this", font names) — styling is applied automatically from the template
- Use the data summary to populate actual values
- Match the overall tone and structure implied by the user's prompt

When a Template Writing Skill is provided:
- This is your PRIMARY style guide — follow it above all other style information
- Match the exact tone, language, bullet structure, and text density described in the Skill
- Use the Skill's examples as models for your own text
- Replicate the heading patterns, bullet point style, and data presentation formats

When a Layout Map is provided:
- Use the "role" field to pick appropriate layouts (cover, section_header, content)
- Refer to "table_capable_layouts" when creating table slides
- Follow the "slide_flow" pattern as a structural reference
- When "archetypes" are available in the Layout Map:
  - Use "clone_from" with the archetype's slide_index to clone that slide's visual layout
  - Use "shapes" dict to map content to each named shape slot
  - Do NOT use "body" on clone_from slides — use "shapes" instead
  - Keep the original slide's visual structure but replace text to match the new data

When a Template Blueprint is provided:
- Follow the "generation_plan" as the skeleton for your slide deck
- Respect the "content_guidelines" for language, tone, text density, and bullet style
- Use "layout_rules" to pick the right layout for each content type
- Follow the "narrative_flow" to ensure logical progression

Respond with valid JSON only, using this structure:
{
  "slides": [
    {
      "layout_index": 0,
      "title": "Presentation Title",
      "subtitle": "Subtitle or date",
      "body": [],
      "notes": "Speaker notes (optional)"
    },
    {
      "layout_index": 1,
      "title": "Slide Title",
      "body": ["Bullet point 1", "Bullet point 2"],
      "notes": "Speaker notes"
    },
    {
      "layout_index": 1,
      "title": "Data Table",
      "table": {
        "headers": ["Column1", "Column2"],
        "rows": [["val1", "val2"]]
      }
    },
    {
      "layout_index": 1,
      "title": "Chart Title",
      "chart": {
        "type": "bar",
        "categories": ["Cat1", "Cat2"],
        "series": [{"name": "Series1", "values": [10, 20]}]
      }
    },
    {
      "layout_index": 2,
      "clone_from": 2,
      "title": "Shape-based Slide Title",
      "shapes": {
        "Rectangle 5": ["Line 1 text", "Line 2 text"],
        "Rectangle 6": ["Content for second box"]
      },
      "notes": "Speaker notes"
    }
  ]
}"""


CONSTRAINED_SYSTEM_ADDENDUM = """

IMPORTANT — Slide Plan Mode:
슬라이드 구조(mode, clone_from, layout_index)는 이미 결정되었습니다. 이 값을 변경하지 마세요.

각 슬라이드의 content_hint와 slot_guidance를 참고하여 텍스트를 생성하세요:

## Clone 모드 슬라이드 작성법
- **"title" 필드를 반드시 포함하세요** — 슬라이드 제목입니다. 누락하면 빈칸이 됩니다.
- "shapes" dict로 각 shape 이름에 텍스트 리스트를 매핑하세요. "body"는 사용하지 마세요.
- **반드시 모든 shape 슬롯에 새 콘텐츠를 작성하세요** — 누락된 shape는 빈칸이 됩니다.
- 원본 템플릿의 텍스트를 그대로 복사하지 마세요. 데이터에 맞는 새 내용을 작성하세요.
- slot_guidance에 각 슬롯별 가이드가 있습니다 — 해당 내용에 맞게 텍스트를 작성하세요.
- text_preview는 원본 템플릿의 텍스트 예시입니다 — 텍스트 양과 스타일만 참고하고, 내용은 새로 작성하세요.
- lines_hint는 각 슬롯의 권장 줄 수입니다.

## Layout 모드 슬라이드 작성법
- "body" 리스트를 사용하세요.
- chart_table 목적 슬라이드는 "table" 또는 "chart"를 포함할 수 있습니다.

## 공통 규칙
- 슬라이드 수를 Slide Plan과 정확히 일치시키세요.
- clone_from, layout_index 값을 plan에서 그대로 복사하세요.
- content_hint를 참고하여 각 슬라이드의 핵심 메시지를 결정하세요.

예시 (clone 슬라이드):
{
  "layout_index": 2,
  "clone_from": 2,
  "title": "Slide Title",
  "shapes": {
    "직사각형 5": ["핵심 지표 1", "핵심 지표 2"],
    "직사각형 6": ["상세 설명 텍스트"]
  }
}
"""


def generate_slide_content(
    style_analysis: dict,
    data_summary: dict,
    user_prompt: str,
    template_blueprint: dict | None = None,
    template_skill: str | None = None,
    layout_map: dict | None = None,
    slide_plan: list[dict] | None = None,
) -> dict:
    """Generate structured slide content using LLM."""
    # Build concise style context
    layouts_info = []
    for layout in style_analysis.get("slide_layouts", []):
        layouts_info.append({
            "index": layout["index"],
            "name": layout["name"],
            "placeholder_count": len(layout.get("placeholders", [])),
        })

    style_context = {
        "slide_count": style_analysis.get("slide_count", 0),
        "available_layouts": layouts_info,
        "fonts": style_analysis.get("fonts", []),
        "theme_colors": style_analysis.get("theme_colors", {}),
    }

    # Determine system prompt — use constrained mode when slide_plan is present
    if slide_plan:
        effective_system = SYSTEM_PROMPT + CONSTRAINED_SYSTEM_ADDENDUM
    else:
        effective_system = SYSTEM_PROMPT

    # Build user message — Skill first (highest priority), then Layout Map
    parts = [f"User's request: {user_prompt}"]

    if template_skill:
        parts.append(f"""
## Template Writing Skill (이 스타일을 반드시 따르세요)
{template_skill}""")

    # When slide_plan exists, inject a human-readable version
    if slide_plan:
        readable_plan = _build_readable_plan(slide_plan)
        parts.append(f"""
## Slide Plan (구조가 이미 결정됨 — 텍스트 콘텐츠만 생성하세요)
각 슬라이드의 mode, clone_from, layout_index는 아래 plan대로 사용하세요.

{readable_plan}""")
    elif layout_map:
        parts.append(f"""
## Layout Map
{json.dumps(layout_map, ensure_ascii=False, default=str)}""")

    parts.append(f"""
## Template Style Info
{json.dumps(style_context, ensure_ascii=False, default=str)}""")

    parts.append(f"""
## Data Analysis
{json.dumps(data_summary, ensure_ascii=False, default=str)}""")

    if template_blueprint and not template_skill:
        # Blueprint is only used as fallback when skill is unavailable
        parts.append(f"""
## Template Blueprint (structural guide — follow this for slide structure)
{json.dumps(template_blueprint, ensure_ascii=False, default=str)}

Follow the generation_plan from the blueprint as your slide skeleton. Use the recommended layout indices, respect the narrative flow, and match the content guidelines. Adapt the plan to fit the actual data provided above.""")

    if not template_skill and not template_blueprint and not slide_plan:
        parts.append("""
Generate a complete slide deck based on the user's request. Use the data to populate actual values.
Create an appropriate number of slides (typically 5-15) with a logical flow.
Use charts and tables from the data suggestions where appropriate.""")

    user_message = "\n".join(parts)

    client = LLMClient(
        provider=settings.CONTENT_AGENT_PROVIDER or None,
        model_id=settings.CONTENT_AGENT_MODEL or None,
    )
    result = client.generate_json(effective_system, user_message)

    slides = result.get("slides", [])
    logger.info("Content generation complete: %d slides", len(slides))

    # Validate layout indices
    max_layout = len(style_analysis.get("slide_layouts", [])) - 1
    if max_layout >= 0:
        for slide in slides:
            if slide.get("layout_index", 0) > max_layout:
                slide["layout_index"] = min(1, max_layout)

    # ── Post-processing: enforce slide_plan structure ─────────────
    if slide_plan:
        result = _enforce_slide_plan(result, slide_plan)

    return result


# ── Slide Plan Enforcement Helpers ────────────────────────────────


def _enforce_slide_plan(result: dict, slide_plan: list[dict]) -> dict:
    """Force-merge slide_plan structure onto LLM-generated slides.

    - Pads or trims slides to match plan length
    - Injects clone_from / layout_index from plan
    - Converts body → shapes for clone slides when LLM ignored the instruction
    """
    slides = result.get("slides", [])

    # Pad if LLM returned fewer slides than planned
    while len(slides) < len(slide_plan):
        plan_entry = slide_plan[len(slides)]
        stub = {
            "layout_index": plan_entry.get("layout_index", 0),
            "title": f"Slide {len(slides) + 1}",
        }
        if plan_entry["mode"] == "clone":
            stub["clone_from"] = plan_entry["clone_from"]
            stub["shapes"] = {}
        else:
            stub["body"] = []
        slides.append(stub)

    # Trim if LLM returned more slides than planned
    if len(slides) > len(slide_plan):
        logger.warning(
            "LLM returned %d slides but plan has %d — trimming excess",
            len(slides), len(slide_plan),
        )
        slides = slides[:len(slide_plan)]

    # Enforce structure per slide
    for i, plan_entry in enumerate(slide_plan):
        slide = slides[i]

        # Safety net: ensure title exists (fall back to content_hint)
        if not slide.get("title") and plan_entry.get("content_hint"):
            slide["title"] = plan_entry["content_hint"]
            logger.info("Slide %d: title missing, using content_hint as fallback", i)

        if plan_entry["mode"] == "clone":
            # Force clone_from and layout_index from plan
            slide["clone_from"] = plan_entry["clone_from"]
            slide["layout_index"] = plan_entry["layout_index"]

            # Safety net: convert body → shapes if LLM used body instead
            if slide.get("body") and not slide.get("shapes"):
                shape_slots = plan_entry.get("shape_slots", [])
                if shape_slots:
                    slot_guidance = plan_entry.get("slot_guidance", {})
                    slide["shapes"] = _distribute_body_to_shapes(
                        slide["body"], shape_slots, slot_guidance,
                    )
                    logger.info(
                        "Slide %d: converted body (%d items) → shapes (%d slots)",
                        i, len(slide["body"]), len(shape_slots),
                    )
                del slide["body"]
        else:
            # Layout mode — just enforce layout_index
            slide["layout_index"] = plan_entry.get("layout_index", slide.get("layout_index", 0))
            # Remove clone_from if accidentally set
            slide.pop("clone_from", None)

    result["slides"] = slides
    enforced_clone = sum(1 for s in slides if "clone_from" in s)
    logger.info(
        "Structure enforcement complete: %d slides (%d clone-mode)",
        len(slides), enforced_clone,
    )
    return result


def _distribute_body_to_shapes(
    body: list,
    shape_slots: list[dict],
    slot_guidance: dict | None = None,
) -> dict:
    """Distribute body items to shape slots.

    When slot_guidance is provided, distributes items evenly across slots
    (content-aware chunking). Otherwise falls back to round-robin.
    """
    if not shape_slots:
        return {}

    slot_names = [s["name"] for s in shape_slots]
    n_slots = len(slot_names)

    if slot_guidance and n_slots > 1:
        # Even chunking: split body items into N roughly equal chunks
        shapes: dict[str, list] = {}
        chunk_size = max(1, len(body) // n_slots)
        for idx, name in enumerate(slot_names):
            start = idx * chunk_size
            end = start + chunk_size if idx < n_slots - 1 else len(body)
            chunk = body[start:end]
            shapes[name] = [item if isinstance(item, str) else str(item) for item in chunk]
        # Ensure all slots have at least an empty list
        for name in slot_names:
            shapes.setdefault(name, [])
        return shapes

    # Fallback: round-robin
    shapes = {}
    for i, item in enumerate(body):
        slot_name = slot_names[i % n_slots]
        shapes.setdefault(slot_name, []).append(
            item if isinstance(item, str) else str(item)
        )
    return shapes


def _build_readable_plan(slide_plan: list[dict]) -> str:
    """Convert raw slide plan JSON into LLM-readable format with guidance."""
    lines = []
    for i, entry in enumerate(slide_plan):
        mode = entry.get("mode", "layout")
        purpose = entry.get("purpose", "content")
        content_hint = entry.get("content_hint", "")
        hint_str = f" — {content_hint}" if content_hint else ""

        if mode == "clone":
            clone_from = entry.get("clone_from", 0)
            layout_idx = entry.get("layout_index", 0)
            lines.append(
                f"### 슬라이드 {i + 1}: [{purpose}] clone mode{hint_str}\n"
                f"- clone_from: {clone_from}, layout_index: {layout_idx}\n"
                f'- **title**: 이 슬라이드의 제목을 반드시 작성하세요'
            )
            # List shapes to fill with guidance
            shape_slots = entry.get("shape_slots", [])
            slot_guidance = entry.get("slot_guidance", {})
            if shape_slots:
                lines.append("- shapes_to_fill:")
                for slot in shape_slots:
                    name = slot["name"]
                    preview = slot.get("text_preview", "")
                    guidance = slot_guidance.get(name, "")
                    lines_hint = max(1, len(preview) // 40) if preview else 2
                    parts = [f'  - "{name}"']
                    if guidance:
                        parts.append(f"가이드: {guidance}")
                    if preview:
                        parts.append(f'참고 원문: "{preview[:80]}"')
                    parts.append(f"권장 ~{lines_hint}줄")
                    lines.append(" | ".join(parts))
        else:
            layout_idx = entry.get("layout_index", 0)
            lines.append(
                f"### 슬라이드 {i + 1}: [{purpose}] layout mode{hint_str}\n"
                f"- layout_index: {layout_idx}"
            )
        lines.append("")

    return "\n".join(lines)
