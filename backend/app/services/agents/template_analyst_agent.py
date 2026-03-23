"""Template Analyst Agent - Template Skill + Layout Map generation."""
import json
import logging

from app.config import settings
from app.services.llm_client import LLMClient

logger = logging.getLogger(__name__)

# ── Layout Map (Pure Python, no LLM) ──────────────────────────────

_COVER_KEYWORDS = {"title", "표지", "cover", "타이틀"}
_SECTION_KEYWORDS = {"section", "구분", "divider", "중간", "separator"}


def build_layout_map(style_analysis: dict) -> dict:
    """Build a deterministic layout map from style_analysis (no LLM needed).

    Classifies each layout by role (cover / section_header / content)
    and produces a recommended slide_flow based on existing slides.
    """
    layouts = []
    table_capable = []

    for layout in style_analysis.get("slide_layouts", []):
        idx = layout["index"]
        name = layout.get("name", "")
        name_lower = name.lower()

        # Classify role
        if any(kw in name_lower for kw in _COVER_KEYWORDS):
            role = "cover"
        elif any(kw in name_lower for kw in _SECTION_KEYWORDS):
            role = "section_header"
        else:
            role = "content"

        ph_indices = [ph["idx"] for ph in layout.get("placeholders", [])]
        layouts.append({
            "index": idx,
            "name": name,
            "role": role,
            "placeholders": ph_indices,
        })

        # Detect table-capable layouts: those with table placeholder or used for tables
        if len(ph_indices) >= 2:
            table_capable.append(idx)

    # Build slide_flow from existing slides
    slide_flow = []
    for slide in style_analysis.get("slides", []):
        layout_name = slide.get("layout_name", "")
        # Find matching layout index
        matched_idx = 0
        for lay in layouts:
            if lay["name"] == layout_name:
                matched_idx = lay["index"]
                break
        slide_flow.append(matched_idx)

    # Detect table-capable layouts from actual slide content
    for slide in style_analysis.get("slides", []):
        for shape in slide.get("shapes", []):
            if shape.get("has_table"):
                layout_name = slide.get("layout_name", "")
                for lay in layouts:
                    if lay["name"] == layout_name and lay["index"] not in table_capable:
                        table_capable.append(lay["index"])

    # Build archetypes from shape_based slides
    archetypes = []
    for slide in style_analysis.get("slides", []):
        if slide.get("slide_type") != "shape_based":
            continue
        named_shapes = slide.get("named_text_shapes", [])
        if not named_shapes:
            continue

        # Sort by position: top → bottom, then left → right
        sorted_shapes = sorted(named_shapes, key=lambda s: (s.get("top", 0), s.get("left", 0)))
        shape_slots = []
        for slot_idx, ns in enumerate(sorted_shapes):
            shape_slots.append({
                "name": ns["name"],
                "role": f"slot_{slot_idx + 1}",
                "text_preview": ns.get("text_preview", ""),
            })

        # Find title text from placeholder_idx 0
        title_text = ""
        for shape in slide.get("shapes", []):
            if shape.get("placeholder_idx") == 0 and shape.get("has_text"):
                for para in shape.get("text_content", []):
                    t = para.get("text", "").strip()
                    if t:
                        title_text = t
                        break
                break

        archetypes.append({
            "slide_index": slide.get("index"),
            "layout_name": slide.get("layout_name", ""),
            "title": title_text,
            "shape_slots": shape_slots,
            "slot_count": len(shape_slots),
        })

    result = {
        "layouts": layouts,
        "slide_flow": slide_flow,
        "table_capable_layouts": sorted(set(table_capable)),
        "slide_count": style_analysis.get("slide_count", len(slide_flow)),
        "archetypes": archetypes,
    }
    logger.info(
        "Layout map built: %d layouts, %d slide flow, %d table-capable, %d archetypes",
        len(layouts), len(slide_flow), len(table_capable), len(archetypes),
    )
    return result


# ── Deterministic Slide Structure Planning (Pure Python) ──────────

_CONTENTS_KEYWORDS = {"contents", "목차", "table of contents", "toc", "index", "agenda"}


def plan_slide_structure(
    layout_map: dict,
    data_summary: dict,
    user_prompt: str,
    style_analysis: dict,
    template_skill: str | None = None,
) -> list[dict] | None:
    """Plan slide structure using LLM semantic planning with deterministic fallback.

    Hybrid approach:
      1. LLM generates a semantic structure plan (archetype selection per slide)
      2. Python maps semantic choices to concrete archetypes/shapes
      3. Falls back to deterministic round-robin if LLM fails

    Returns a list of slide plan dicts, or None if no archetypes available.
    """
    archetypes = layout_map.get("archetypes", [])
    if not archetypes:
        logger.info("plan_slide_structure: no archetypes, returning None (Layout Mode fallback)")
        return None

    # Step A: Try LLM semantic structure planning
    semantic_plan = _generate_semantic_plan(
        archetypes, data_summary, user_prompt, style_analysis, template_skill,
    )
    if semantic_plan and len(semantic_plan) >= 3:
        mapped = _map_semantic_to_archetypes(semantic_plan, layout_map, style_analysis)
        if mapped:
            clone_count = sum(1 for s in mapped if s["mode"] == "clone")
            layout_count = sum(1 for s in mapped if s["mode"] == "layout")
            logger.info(
                "Step 5a: LLM semantic plan succeeded → %d slides (%d clone, %d layout)",
                len(mapped), clone_count, layout_count,
            )
            return mapped
        logger.warning("Step 5a: Semantic plan mapping failed, falling back to deterministic")
    else:
        reason = "too short" if semantic_plan else "generation failed"
        logger.warning("Step 5a: LLM semantic plan %s, falling back to deterministic", reason)

    # Step B: Deterministic fallback
    return _plan_slide_structure_deterministic(layout_map, data_summary, user_prompt, style_analysis)


def _plan_slide_structure_deterministic(
    layout_map: dict,
    data_summary: dict,
    user_prompt: str,
    style_analysis: dict,
) -> list[dict] | None:
    """Plan slide structure deterministically from archetypes — no LLM call.

    Returns a list of slide plan dicts, or None if no archetypes available
    (falls back to legacy Layout Mode).
    """
    archetypes = layout_map.get("archetypes", [])
    if not archetypes:
        logger.info("plan_slide_structure: no archetypes, returning None (Layout Mode fallback)")
        return None

    slides_info = style_analysis.get("slides", [])
    template_slide_count = len(slides_info)

    # Classify template slides
    cover_index = 0  # First slide is always cover
    ending_index = template_slide_count - 1 if template_slide_count > 1 else None

    # Detect TOC slide (index 1 or 2 with CONTENTS-like keywords)
    toc_index = None
    for slide in slides_info[:3]:  # Only check first 3 slides
        idx = slide.get("index", 0)
        if idx == 0:
            continue
        # Check title and shape text for TOC keywords
        for shape in slide.get("shapes", []):
            if not shape.get("has_text"):
                continue
            for para in shape.get("text_content", []):
                text_lower = para.get("text", "").strip().lower()
                if any(kw in text_lower for kw in _CONTENTS_KEYWORDS):
                    toc_index = idx
                    break
            if toc_index is not None:
                break
        if toc_index is not None:
            break

    # Determine how many content slides we need
    # Use data_summary sections/metrics to estimate content slides
    key_metrics = data_summary.get("key_metrics", [])
    trends = data_summary.get("trends", [])
    chart_suggestions = data_summary.get("chart_suggestions", [])
    table_suggestions = data_summary.get("table_suggestions", [])

    # Each metric group, trend, chart, or table gets ~1 slide
    content_items = max(
        len(key_metrics) + len(trends),
        len(chart_suggestions) + len(table_suggestions),
        3,  # Minimum 3 content slides
    )
    # Cap to reasonable range — driven by data volume, not template page count
    content_items = min(content_items, 15)

    # Separate chart/table items that need layout mode
    chart_table_count = len(chart_suggestions) + len(table_suggestions)
    clone_content_count = max(content_items - chart_table_count, 1)

    # Build the plan
    plan: list[dict] = []

    # 1. Cover slide — always clone from first template slide
    cover_archetype = None
    for a in archetypes:
        if a.get("slide_index") == cover_index:
            cover_archetype = a
            break
    plan.append({
        "mode": "clone",
        "clone_from": cover_index,
        "layout_index": _get_layout_index(slides_info, cover_index, layout_map),
        "purpose": "cover",
        "shape_slots": cover_archetype["shape_slots"] if cover_archetype else [],
    })

    # 2. TOC slide — clone if exists
    if toc_index is not None:
        toc_archetype = None
        for a in archetypes:
            if a.get("slide_index") == toc_index:
                toc_archetype = a
                break
        plan.append({
            "mode": "clone",
            "clone_from": toc_index,
            "layout_index": _get_layout_index(slides_info, toc_index, layout_map),
            "purpose": "toc",
            "shape_slots": toc_archetype["shape_slots"] if toc_archetype else [],
        })

    # 3. Content slides — round-robin through archetypes
    # Filter archetypes: exclude cover/toc/ending slides
    excluded_indices = {cover_index}
    if toc_index is not None:
        excluded_indices.add(toc_index)
    if ending_index is not None:
        excluded_indices.add(ending_index)

    content_archetypes = [a for a in archetypes if a.get("slide_index") not in excluded_indices]

    if content_archetypes:
        # Clone-based content slides (round-robin)
        for i in range(clone_content_count):
            arch = content_archetypes[i % len(content_archetypes)]
            plan.append({
                "mode": "clone",
                "clone_from": arch["slide_index"],
                "layout_index": _get_layout_index(slides_info, arch["slide_index"], layout_map),
                "purpose": "content",
                "shape_slots": arch["shape_slots"],
            })

        # Layout-based slides for charts/tables
        table_capable = layout_map.get("table_capable_layouts", [])
        default_layout = table_capable[0] if table_capable else min(1, len(layout_map.get("layouts", [])) - 1)
        for i in range(min(chart_table_count, content_items - clone_content_count)):
            plan.append({
                "mode": "layout",
                "layout_index": default_layout,
                "purpose": "chart_table",
                "shape_slots": [],
            })
    else:
        # No content archetypes — all layout mode
        for i in range(content_items):
            plan.append({
                "mode": "layout",
                "layout_index": min(1, len(layout_map.get("layouts", [])) - 1),
                "purpose": "content",
                "shape_slots": [],
            })

    # 4. Ending slide — clone from last template slide
    if ending_index is not None and ending_index != cover_index:
        ending_archetype = None
        for a in archetypes:
            if a.get("slide_index") == ending_index:
                ending_archetype = a
                break
        plan.append({
            "mode": "clone",
            "clone_from": ending_index,
            "layout_index": _get_layout_index(slides_info, ending_index, layout_map),
            "purpose": "ending",
            "shape_slots": ending_archetype["shape_slots"] if ending_archetype else [],
        })

    clone_count = sum(1 for s in plan if s["mode"] == "clone")
    layout_count = sum(1 for s in plan if s["mode"] == "layout")
    logger.info(
        "Step 5a (deterministic fallback): %d archetypes → "
        "%d slides (%d clone, %d layout)",
        len(archetypes), len(plan), clone_count, layout_count,
    )
    return plan


# ── LLM Semantic Structure Planning ──────────────────────────────

_STRUCTURE_SYSTEM_PROMPT = """당신은 프레젠테이션 구조 설계 전문가입니다.
주어진 데이터와 사용 가능한 슬라이드 archetype 카탈로그를 기반으로,
각 슬라이드에 가장 적합한 구조를 선택하세요.

## archetype 선택 기준
각 archetype의 슬롯 수, 역할, 위치 정보를 분석하여 콘텐츠 특성에 맞게 선택하세요:
- **슬롯이 많은 archetype** (3개 이상): 항목 비교, 다중 카테고리 나열, 프로세스 단계 설명에 적합
- **슬롯이 적은 archetype** (1-2개): 상세 설명, 핵심 메시지 전달, 요약에 적합
- **콘텐츠 양 고려**: 각 슬롯의 text_preview 길이를 참고하여 비슷한 양의 콘텐츠가 있는 슬라이드에 매칭
- **slot_guidance 필수**: clone 모드 선택 시 반드시 각 슬롯에 어떤 내용을 넣을지 구체적으로 지정

## 규칙
1. 같은 archetype을 3회 이상 연속 사용 금지 — 시각적 다양성 확보
2. 데이터의 성격에 맞는 archetype 선택 (비교 데이터 → 다열 구조, 상세 설명 → 단일 박스 등)
3. 첫 슬라이드는 반드시 "cover" 목적으로 지정
4. 마지막 슬라이드는 "ending" 또는 "summary" 목적
5. archetype이 적합하지 않은 콘텐츠(차트, 표, archetype 슬롯 구조와 안 맞는 콘텐츠)는 "layout" 타입 사용
6. 최소 3개, 최대 20개 슬라이드
7. 콘텐츠 양과 구조에 맞는 archetype이 없으면 무리하게 clone하지 말고 layout 사용

JSON 배열로 응답하세요. 각 항목:
{
  "purpose": "cover|toc|content|chart_table|ending",
  "structure_type": "clone:arch_N" 또는 "layout",
  "content_hint": "이 슬라이드의 핵심 내용 1줄 설명",
  "slot_guidance": {"slot_name": "이 슬롯에 들어갈 내용 가이드"} (clone일 때만)
}"""


def _generate_semantic_plan(
    archetypes: list[dict],
    data_summary: dict,
    user_prompt: str,
    style_analysis: dict,
    template_skill: str | None = None,
) -> list[dict] | None:
    """Ask LLM to design slide structure semantically.

    Returns a list of semantic plan entries, or None on failure.
    """
    # Build archetype catalog for LLM
    catalog_parts = []
    for idx, arch in enumerate(archetypes):
        slot_count = arch.get("slot_count", 0)
        slots_info = []
        total_text_len = 0
        for slot in arch.get("shape_slots", []):
            preview = slot.get("text_preview", "")
            total_text_len += len(preview)
            lines_hint = _estimate_lines(preview)
            slots_info.append(
                f'    - "{slot["name"]}": {slot.get("role", "slot")} '
                f'(~{lines_hint}줄, 예: "{preview[:60]}")'
            )
        # Suggest suitable content types based on structure
        if slot_count >= 4:
            fit_hint = "적합: 다항목 비교, 프로세스 단계, 카테고리 나열"
        elif slot_count == 3:
            fit_hint = "적합: 3가지 비교, 장단점, Before/During/After"
        elif slot_count == 2:
            fit_hint = "적합: 대비(As-Is/To-Be), 두 항목 비교, 문제/해결"
        else:
            fit_hint = "적합: 핵심 메시지, 상세 설명, 요약"
        catalog_parts.append(
            f"arch_{idx}: 슬롯 {slot_count}개, "
            f"레이아웃 '{arch.get('layout_name', '?')}', "
            f"제목 '{arch.get('title', '없음')}'\n"
            f"    [{fit_hint}]\n" + "\n".join(slots_info)
        )

    # Build data summary digest
    metrics_desc = ", ".join(
        m.get("name", str(m)) if isinstance(m, dict) else str(m)
        for m in data_summary.get("key_metrics", [])[:10]
    )
    trends_desc = ", ".join(
        t.get("description", str(t)) if isinstance(t, dict) else str(t)
        for t in data_summary.get("trends", [])[:5]
    )
    charts_count = len(data_summary.get("chart_suggestions", []))
    tables_count = len(data_summary.get("table_suggestions", []))

    user_message_parts = [
        f"## 사용자 요청\n{user_prompt}",
        f"\n## 사용 가능한 Archetype 카탈로그\n{chr(10).join(catalog_parts)}",
        f"\n## 데이터 요약\n- 주요 지표: {metrics_desc or '없음'}"
        f"\n- 트렌드: {trends_desc or '없음'}"
        f"\n- 차트 제안: {charts_count}건"
        f"\n- 표 제안: {tables_count}건"
        f"\n- 요약: {data_summary.get('summary_text', '')[:300]}",
    ]

    if template_skill:
        # Include just the structure catalog section from the skill
        user_message_parts.append(
            f"\n## Template Skill (참고)\n{template_skill[:2000]}"
        )

    template_slide_count = style_analysis.get("slide_count", 0)
    if template_slide_count:
        user_message_parts.append(
            f"\n## 참고: 원본 템플릿 슬라이드 수: {template_slide_count}"
            "\n(슬라이드 수를 반드시 일치시킬 필요 없음 — 데이터 양에 맞게 자유롭게 결정하세요)"
        )

    user_message = "\n".join(user_message_parts)

    try:
        provider = settings.TEMPLATE_AGENT_PROVIDER or settings.CONTENT_AGENT_PROVIDER or None
        model_id = settings.TEMPLATE_AGENT_MODEL or settings.CONTENT_AGENT_MODEL or None
        client = LLMClient(provider=provider, model_id=model_id)
        result = client.generate_json(_STRUCTURE_SYSTEM_PROMPT, user_message)

        # Result should be a list (JSON array)
        if isinstance(result, dict) and "slides" in result:
            plan = result["slides"]
        elif isinstance(result, list):
            plan = result
        else:
            logger.warning("Semantic plan: unexpected result type %s", type(result).__name__)
            return None

        # Validate each entry
        valid_plan = []
        for entry in plan:
            if not isinstance(entry, dict):
                continue
            if "structure_type" not in entry:
                continue
            entry.setdefault("purpose", "content")
            entry.setdefault("content_hint", "")
            entry.setdefault("slot_guidance", {})
            valid_plan.append(entry)

        logger.info("Semantic plan generated: %d slides", len(valid_plan))
        return valid_plan if valid_plan else None

    except Exception as e:
        logger.warning("Semantic plan generation failed: %s", e)
        return None


def _map_semantic_to_archetypes(
    semantic_plan: list[dict],
    layout_map: dict,
    style_analysis: dict,
) -> list[dict] | None:
    """Map LLM semantic plan to concrete slide plan with clone_from/layout_index.

    Returns mapped plan list, or None if mapping critically fails.
    """
    archetypes = layout_map.get("archetypes", [])
    slides_info = style_analysis.get("slides", [])
    mapped: list[dict] = []

    for entry in semantic_plan:
        structure_type = entry.get("structure_type", "layout")
        purpose = entry.get("purpose", "content")
        content_hint = entry.get("content_hint", "")
        slot_guidance = entry.get("slot_guidance", {})

        if structure_type.startswith("clone:arch_"):
            # Parse arch_N index
            try:
                arch_idx = int(structure_type.split("arch_")[1])
            except (ValueError, IndexError):
                arch_idx = -1

            # Direct match
            if 0 <= arch_idx < len(archetypes):
                arch = archetypes[arch_idx]
            else:
                # Fuzzy match by slot count from guidance
                arch = _find_closest_archetype(archetypes, slot_guidance)

            if arch:
                slide_index = arch["slide_index"]
                mapped.append({
                    "mode": "clone",
                    "clone_from": slide_index,
                    "layout_index": _get_layout_index(slides_info, slide_index, layout_map),
                    "purpose": purpose,
                    "shape_slots": arch["shape_slots"],
                    "content_hint": content_hint,
                    "slot_guidance": slot_guidance,
                })
            else:
                # All archetype mapping failed → this slide uses layout mode
                mapped.append({
                    "mode": "layout",
                    "layout_index": _pick_layout_for_purpose(purpose, layout_map),
                    "purpose": purpose,
                    "shape_slots": [],
                    "content_hint": content_hint,
                })
        else:
            # Explicit layout mode
            mapped.append({
                "mode": "layout",
                "layout_index": _pick_layout_for_purpose(purpose, layout_map),
                "purpose": purpose,
                "shape_slots": [],
                "content_hint": content_hint,
            })

    # Warn if same archetype cloned 3+ times consecutively
    consecutive = 1
    for i in range(1, len(mapped)):
        if (mapped[i].get("clone_from") == mapped[i - 1].get("clone_from")
                and mapped[i]["mode"] == "clone"):
            consecutive += 1
            if consecutive >= 3:
                logger.warning(
                    "3+ consecutive clone from slide %d (count=%d)",
                    mapped[i]["clone_from"], consecutive,
                )
        else:
            consecutive = 1

    return mapped if mapped else None


def _find_closest_archetype(archetypes: list[dict], slot_guidance: dict) -> dict | None:
    """Find the archetype whose slot_count is closest to the guidance key count."""
    if not archetypes:
        return None
    target = len(slot_guidance) if slot_guidance else 0
    if target == 0:
        # No guidance: return first content archetype
        return archetypes[0]
    return min(archetypes, key=lambda a: abs(a.get("slot_count", 0) - target))


def _pick_layout_for_purpose(purpose: str, layout_map: dict) -> int:
    """Pick an appropriate layout_index based on slide purpose."""
    layouts = layout_map.get("layouts", [])
    if not layouts:
        return 0

    if purpose == "cover":
        for lay in layouts:
            if lay.get("role") == "cover":
                return lay["index"]
        return 0

    if purpose == "chart_table":
        table_capable = layout_map.get("table_capable_layouts", [])
        if table_capable:
            return table_capable[0]

    # Default: first content layout
    for lay in layouts:
        if lay.get("role") == "content":
            return lay["index"]
    return min(1, len(layouts) - 1)


def _estimate_lines(text: str) -> int:
    """Estimate how many lines of text a preview represents."""
    if not text:
        return 1
    # Count by newlines or estimate by length
    lines = text.count("\n") + 1
    char_lines = max(1, len(text) // 40)
    return max(lines, char_lines)


def _get_layout_index(slides_info: list, slide_index: int, layout_map: dict) -> int:
    """Get the layout index for a given template slide index."""
    if slide_index < len(slides_info):
        layout_name = slides_info[slide_index].get("layout_name", "")
        for layout in layout_map.get("layouts", []):
            if layout["name"] == layout_name:
                return layout["index"]
    return 0


# ── Rich Text Extraction (Pure Python) ────────────────────────────

def _extract_rich_text(style_analysis: dict) -> dict:
    """Extract rich text from style_analysis, preserving paragraph-level structure.

    Each bullet/paragraph is kept as a separate item so the LLM can learn
    bullet patterns, counts, and individual sentence structure.

    - 15 slides or fewer: full text for all slides
    - More than 15: full text for 5 representative slides + titles only for the rest
    - Representative slides include run-level formatting detail (bold, italic, etc.)
    """
    slides = style_analysis.get("slides", [])
    total = len(slides)
    include_all = total <= 15

    # Pick representative slides (evenly spaced + first + last)
    if include_all:
        representative_indices = set(range(total))
    else:
        step = max(1, total // 5)
        representative_indices = {0, total - 1}
        for i in range(0, total, step):
            representative_indices.add(i)
            if len(representative_indices) >= 5:
                break

    result_slides = []
    for i, slide in enumerate(slides):
        is_representative = i in representative_indices
        slide_text = {
            "index": slide.get("index", i),
            "layout_name": slide.get("layout_name", ""),
        }

        title_text = None
        body_paragraphs = []  # Each paragraph as separate item
        has_table = False

        is_shape_based = slide.get("slide_type") == "shape_based"
        shape_texts = []  # For shape_based slides: per-shape text grouping

        for shape in slide.get("shapes", []):
            if shape.get("has_table"):
                has_table = True
                # Extract table headers/first row if available
                table_info = _extract_table_text(shape)
                if table_info:
                    slide_text["table_sample"] = table_info
                continue

            if not shape.get("has_text"):
                continue
            text_content = shape.get("text_content", [])
            ph_idx = shape.get("placeholder_idx")

            # Title: take first non-empty paragraph text
            if ph_idx == 0 and title_text is None:
                for para in text_content:
                    t = para.get("text", "").strip()
                    if t:
                        slide_text["title"] = t
                        title_text = t
                        break
                continue

            if not (include_all or is_representative):
                continue

            # Shape-based slides: group text by shape name
            if is_shape_based and ph_idx is None:
                shape_paras = []
                for para in text_content:
                    para_text = para.get("text", "").strip()
                    if para_text:
                        shape_paras.append(para_text)
                if shape_paras:
                    shape_texts.append({
                        "shape_name": shape.get("name", ""),
                        "paragraphs": shape_paras,
                    })
                continue

            # Body: preserve each paragraph as a separate bullet
            for para in text_content:
                para_text = para.get("text", "").strip()
                if not para_text:
                    continue

                if is_representative:
                    # Include run-level formatting detail
                    para_entry = {"text": para_text}
                    runs = para.get("runs", [])
                    fmt_runs = []
                    for run in runs:
                        run_text = run.get("text", "").strip()
                        if not run_text:
                            continue
                        run_info = {"text": run_text}
                        if run.get("bold"):
                            run_info["bold"] = True
                        if run.get("italic"):
                            run_info["italic"] = True
                        if run.get("font_size"):
                            run_info["font_size"] = run["font_size"]
                        if run.get("font_name"):
                            run_info["font"] = run["font_name"]
                        if len(run_info) > 1:
                            fmt_runs.append(run_info)
                    if fmt_runs:
                        para_entry["runs"] = fmt_runs
                    body_paragraphs.append(para_entry)
                else:
                    body_paragraphs.append(para_text)

                # Cap per-slide body at 20 paragraphs to avoid bloat
                if len(body_paragraphs) >= 20:
                    break
            if len(body_paragraphs) >= 20:
                break

        if is_shape_based and shape_texts:
            slide_text["shape_texts"] = shape_texts
        if body_paragraphs:
            slide_text["body"] = body_paragraphs
            slide_text["bullet_count"] = len(body_paragraphs)

        if has_table:
            slide_text["has_table"] = True

        result_slides.append(slide_text)

    return {
        "slide_count": total,
        "slides": result_slides,
        "representative_count": len(representative_indices),
    }


def _extract_table_text(shape: dict) -> dict | None:
    """Extract table header and first data row from a shape's text_content.

    Tables in style_analysis don't have explicit table data, but we can
    detect table-like shapes. Returns None if no useful info found.
    """
    # Table shapes in pptx style_analysis have has_table=True
    # but text_content might not be populated for tables.
    # Return the shape name as a hint.
    name = shape.get("name", "")
    if name:
        return {"shape_name": name}
    return None


# ── Template Skill Generation (LLM) ──────────────────────────────

_SKILL_SYSTEM_PROMPT = """당신은 프레젠테이션 작성 스타일 분석가입니다.
PowerPoint 템플릿의 전체 텍스트를 받아, 이 템플릿의 작성 스타일을
다른 AI가 그대로 재현할 수 있도록 "Template Writing Skill" 문서를 작성하세요.

다음 섹션을 포함하세요:

1. **언어 & 톤**: 사용 언어, 격식 수준, 기술적 수준. 실제 예시 2-3개.
2. **제목 패턴**: 제목 작성 방식, 길이, 구조. 실제 제목 3-5개 예시.
3. **Bullet Point 스타일**: 짧은 구/완전한 문장 여부, 시작 패턴 (동사/명사/숫자),
   슬라이드당 bullet 수. 실제 bullet 5-8개 예시.
4. **텍스트 밀도**: 슬라이드당 텍스트 양 (최소/보통/조밀).
5. **표 & 데이터**: 표 사용 시 헤더 작성법, 숫자 포맷 (단위, %, 통화 등).
6. **슬라이드 구성**: 발견된 패턴 (제목+bullet 3개, 제목+표, 제목+차트+캡션 등).
7. **서사 흐름**: 프레젠테이션 진행 순서, 각 단계의 역할.
8. **슬라이드 구조 카탈로그**: 템플릿에서 발견된 각 레이아웃 archetype을 문서화.
   각 archetype에 대해:
   - archetype 이름 부여 (예: "3박스 비교형", "2열 상세형")
   - 텍스트 박스 개수와 각 박스의 역할
   - 각 박스의 대략적 위치 (상/하/좌/우)
   - 각 박스에 들어가는 텍스트 양 (1줄 헤드라인 vs 3-5줄 bullet)
   - 이 archetype이 적합한 콘텐츠 유형 (비교, 나열, 상세 설명, 요약 등)
   - 실제 원본 텍스트 예시 (각 박스별)

실제 텍스트 예시를 최대한 많이 포함하세요. 이 문서만 읽고도
원본 템플릿과 구분 불가능한 새 슬라이드를 작성할 수 있어야 합니다."""


def generate_template_skill(style_analysis: dict, layout_map: dict | None = None) -> str:
    """Generate a natural-language Template Writing Skill document via LLM.

    Args:
        style_analysis: Full style analysis dict from analyze_pptx_style().
        layout_map: Optional layout map with archetypes for structure catalog.

    Returns the skill text, or None if generation fails or result is too short.
    """
    rich_text = _extract_rich_text(style_analysis)

    user_message = f"""다음 PowerPoint 템플릿의 텍스트를 분석하고 Template Writing Skill 문서를 작성하세요.

템플릿 텍스트 정보:
{json.dumps(rich_text, ensure_ascii=False, default=str)}"""

    # Inject archetype catalog so LLM produces a concrete structure catalog
    if layout_map:
        archetypes = layout_map.get("archetypes", [])
        if archetypes:
            catalog_lines = []
            for idx, arch in enumerate(archetypes):
                slots_desc = []
                for slot in arch.get("shape_slots", []):
                    preview = slot.get("text_preview", "")
                    preview_str = f' (예: "{preview}")' if preview else ""
                    slots_desc.append(f'  - {slot["name"]}: {slot.get("role", "slot")}{preview_str}')
                catalog_lines.append(
                    f"arch_{idx}: 슬라이드#{arch.get('slide_index', '?')} "
                    f"(레이아웃: {arch.get('layout_name', '?')}, "
                    f"제목: {arch.get('title', '없음')}, "
                    f"슬롯 {arch.get('slot_count', 0)}개)\n" + "\n".join(slots_desc)
                )
            user_message += f"""

## 템플릿 구조 Archetype 카탈로그
아래는 템플릿에서 추출된 도형 기반 레이아웃 archetype입니다.
8번 섹션(슬라이드 구조 카탈로그)에서 이 정보를 활용하여 각 archetype의
이름, 적합한 콘텐츠 유형, 텍스트 양 등을 구체적으로 문서화하세요.

{chr(10).join(catalog_lines)}"""

    # Use TEMPLATE_AGENT settings, fallback to CONTENT_AGENT settings
    provider = settings.TEMPLATE_AGENT_PROVIDER or settings.CONTENT_AGENT_PROVIDER or None
    model_id = settings.TEMPLATE_AGENT_MODEL or settings.CONTENT_AGENT_MODEL or None

    client = LLMClient(provider=provider, model_id=model_id)
    skill_text = client.generate(_SKILL_SYSTEM_PROMPT, user_message)

    # Quality check: skill must be at least 200 characters
    if not skill_text or len(skill_text.strip()) < 200:
        logger.warning(
            "Template skill too short (%d chars), treating as failed",
            len(skill_text.strip()) if skill_text else 0,
        )
        return None

    logger.info("Template skill generated: %d chars", len(skill_text))
    return skill_text.strip()


# ── Legacy compatibility ──────────────────────────────────────────

def analyze_template(style_analysis: dict) -> dict:
    """Legacy function — generates blueprint JSON (kept for backward compatibility)."""
    from app.services.llm_client import LLMClient as _Client

    LEGACY_SYSTEM_PROMPT = """You are a presentation template analyst. Analyze the template structure and produce a JSON blueprint with: narrative_flow, layout_rules, slide_archetypes, generation_plan, content_guidelines. Respond with valid JSON only."""

    compressed = _compress_style_for_llm(style_analysis)
    user_message = f"""Analyze this PowerPoint template structure and create a Template Blueprint:

{json.dumps(compressed, ensure_ascii=False, default=str)}"""

    client = _Client(
        provider=settings.TEMPLATE_AGENT_PROVIDER or None,
        model_id=settings.TEMPLATE_AGENT_MODEL or None,
    )
    blueprint = client.generate_json(LEGACY_SYSTEM_PROMPT, user_message)

    for key in ("narrative_flow", "layout_rules", "slide_archetypes", "generation_plan", "content_guidelines"):
        blueprint.setdefault(key, {})

    return blueprint


def _compress_style_for_llm(style_analysis: dict) -> dict:
    """Legacy compression for backward compatibility."""
    compressed = {
        "slide_count": style_analysis.get("slide_count", 0),
        "fonts": style_analysis.get("fonts", []),
        "theme_colors": style_analysis.get("theme_colors", {}),
    }

    layouts = []
    for layout in style_analysis.get("slide_layouts", []):
        ph_summary = [{"idx": ph["idx"], "type": ph.get("type", ""), "name": ph.get("name", "")}
                      for ph in layout.get("placeholders", [])]
        layouts.append({"index": layout["index"], "name": layout["name"], "placeholders": ph_summary})
    compressed["layouts"] = layouts

    slides = []
    layout_usage = {}
    for slide in style_analysis.get("slides", []):
        slide_info = {"index": slide["index"], "layout_name": slide.get("layout_name")}
        layout_name = slide.get("layout_name")
        if layout_name:
            layout_usage.setdefault(layout_name, []).append(slide["index"])

        text_shapes = table_count = 0
        title_text = None
        body_snippets = []
        tables = []
        for shape in slide.get("shapes", []):
            if shape.get("has_table"):
                table_count += 1
                tables.append({"name": shape.get("name", "")})
            if shape.get("has_text"):
                text_shapes += 1
                text_content = shape.get("text_content", [])
                ph_idx = shape.get("placeholder_idx")
                full_text = " ".join(p.get("text", "") for p in text_content).strip()
                if not full_text:
                    continue
                if ph_idx == 0 and title_text is None:
                    title_text = full_text[:100]
                elif len(body_snippets) < 3:
                    body_snippets.append(full_text[:80])

        slide_info["text_shapes"] = text_shapes
        slide_info["table_count"] = table_count
        if title_text:
            slide_info["title"] = title_text
        if body_snippets:
            slide_info["body_snippets"] = body_snippets
        if tables:
            slide_info["tables"] = tables
        slides.append(slide_info)

    compressed["slides"] = slides
    compressed["layout_usage"] = layout_usage
    return compressed
