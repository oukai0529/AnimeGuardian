"""Hybrid episode/subgroup matcher: local rule scoring + optional DeepSeek AI selection."""

from __future__ import annotations

import json
import logging
import re
from dataclasses import dataclass
from typing import Any, Optional

import requests
from openai import OpenAI

from anime_guardian.sources.base import TorrentCandidate

logger = logging.getLogger("anime_guardian.matcher")

# Matches common batch/collection ranges like 01-12, 01~24, 1-13
_BATCH_RE = re.compile(r"(?<!\d)(\d{1,3})\s*[-~～]\s*(\d{1,3})(?!\d)")

# Matches episode tokens ordered from most explicit to least explicit
_EP_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"(?:EP|E)\s*(\d{1,3})(?:v\d+)?(?=\D|$)", re.IGNORECASE),
    re.compile(r"第\s*(\d{1,3})\s*[话集話]", re.IGNORECASE),
    re.compile(r"\[\s*(\d{1,3})(?:v\d+)?\s*\]"),
    re.compile(r"\s[-–—]\s*(\d{1,3})(?:v\d+)?(?:\s|\[|\(|$)"),
    re.compile(r"\s(\d{2})(?:v\d+)?(?:\s*\[|\s*\(|\s*(?:END|Fin)\b|$)", re.IGNORECASE),
)

_IGNORED_NUMBERS = {480, 720, 1080, 2160, 264, 265, 10}


@dataclass
class MatchResult:
    candidate: TorrentCandidate
    score: int
    reason: str
    subgroup: str = ""
    method: str = "rules"  # "ai" | "rules"


def load_effective_preferences(config: dict[str, Any]) -> dict[str, Any]:
    """Merge optional remote JSON preferences (e.g. GitHub raw/Gist) over local config."""
    local_prefs = dict(config.get("preferences") or {})
    remote_url = str(local_prefs.get("remote_preferences_url") or "").strip()
    if not remote_url:
        return local_prefs
    try:
        resp = requests.get(remote_url, timeout=10)
        if resp.status_code == 200:
            remote_data = resp.json()
            if isinstance(remote_data, dict):
                merged = dict(local_prefs)
                for key in (
                    "subgroup_priority",
                    "resolution_priority",
                    "language_priority",
                    "exclude_keywords",
                ):
                    if isinstance(remote_data.get(key), list):
                        merged[key] = remote_data[key]
                logger.info("已加载远程字幕组偏好配置: %s", remote_url)
                return merged
    except Exception as exc:
        logger.warning("拉取远程偏好配置失败，继续使用本地配置: %s", exc)
    return local_prefs


def extract_subgroup(title: str) -> str:
    m = re.match(r"^\s*[\[\【]([^\]\】]+)[\]\】]", title)
    return m.group(1).strip() if m else ""


def is_batch_release(title: str, exclude_keywords: list[str]) -> bool:
    low = title.lower()
    for kw in exclude_keywords:
        if kw and kw.lower() in low:
            return True
    for m in _BATCH_RE.finditer(title):
        start, end = int(m.group(1)), int(m.group(2))
        if start < end and end - start >= 1 and end <= 100:
            return True
    return False


def extract_episode_number(title: str) -> Optional[int]:
    # Strip leading bracketed subgroup tag to avoid matching numbers in group names
    cleaned = re.sub(r"^\s*[\[\【][^\]\】]+[\]\】]", " ", title)
    for pattern in _EP_PATTERNS:
        for m in pattern.finditer(cleaned):
            ep = int(m.group(1))
            if 0 < ep < 500 and ep not in _IGNORED_NUMBERS:
                return ep
    return None


def score_candidate(
    candidate: TorrentCandidate,
    target_ep: int,
    prefs: dict[str, Any],
) -> tuple[int, str, str]:
    """Return (score, subgroup, reason) or (-1, '', reason) if disqualified."""
    title = candidate.title
    low = title.lower()
    exclude_keywords = list(prefs.get("exclude_keywords") or [])

    if is_batch_release(title, exclude_keywords):
        return -1, "", "合集/排除关键词"

    ep = extract_episode_number(title)
    if ep is not None and ep != target_ep:
        return -1, "", f"集数不符 (识别为第 {ep} 集)"

    score = 100 if ep == target_ep else 20
    reasons: list[str] = [f"EP{target_ep:02d}" if ep == target_ep else "集数待确认"]

    subgroup_prio = list(prefs.get("subgroup_priority") or [])
    matched_group = extract_subgroup(title)
    for idx, grp in enumerate(subgroup_prio):
        if grp and grp.lower() in low:
            bonus = max(10, (len(subgroup_prio) - idx) * 20)
            score += bonus
            matched_group = grp
            reasons.append(f"字幕组优先#{idx + 1}:{grp}")
            break

    res_prio = list(prefs.get("resolution_priority") or [])
    for idx, res in enumerate(res_prio):
        if res and res.lower() in low:
            score += max(5, (len(res_prio) - idx) * 10)
            reasons.append(res)
            break

    lang_prio = list(prefs.get("language_priority") or [])
    for idx, lang in enumerate(lang_prio):
        if lang and lang.lower() in low:
            score += max(3, (len(lang_prio) - idx) * 6)
            reasons.append(lang)
            break

    # Slightly favor v2 fixes
    if re.search(rf"{target_ep:02d}v[2-9]\b", low):
        score += 5
        reasons.append("修订版v2+")

    return score, matched_group, " / ".join(reasons)


def _extract_json_object(raw_text: str) -> Optional[dict[str, Any]]:
    text = raw_text.strip()
    if text.startswith("```"):
        text = re.sub(r"^```(?:json)?\s*", "", text)
        text = re.sub(r"\s*```$", "", text)
    try:
        obj = json.loads(text)
        return obj if isinstance(obj, dict) else None
    except json.JSONDecodeError:
        m = re.search(r"\{[^{}]*\}", text, re.DOTALL)
        if m:
            try:
                obj = json.loads(m.group(0))
                return obj if isinstance(obj, dict) else None
            except json.JSONDecodeError:
                return None
    return None


class HybridMatcher:
    def __init__(self, config: dict[str, Any]) -> None:
        self.config = config
        ds_cfg = config.get("deepseek") or {}
        self.ai_enabled = bool(ds_cfg.get("enabled", True)) and bool(
            str(ds_cfg.get("api_key") or "").strip()
        )
        self.model = str(ds_cfg.get("model") or "deepseek-chat")
        self._client: Optional[OpenAI] = None
        if self.ai_enabled:
            self._client = OpenAI(
                api_key=str(ds_cfg["api_key"]).strip(),
                base_url=str(ds_cfg.get("base_url") or "https://api.deepseek.com"),
            )

    def select_best(
        self,
        anime_name: str,
        target_ep: int,
        candidates: list[TorrentCandidate],
        prefs: Optional[dict[str, Any]] = None,
    ) -> Optional[MatchResult]:
        if not candidates:
            return None

        eff_prefs = prefs if prefs is not None else load_effective_preferences(self.config)

        # Stage 1: Rule-based scoring & filtering
        scored: list[tuple[int, TorrentCandidate, str, str]] = []
        for cand in candidates[:50]:
            sc, grp, reason = score_candidate(cand, target_ep, eff_prefs)
            if sc >= 0:
                scored.append((sc, cand, grp, reason))
        scored.sort(key=lambda item: item[0], reverse=True)

        # Fallback candidate list for AI if rules were overly strict
        ai_pool = [item[1] for item in scored[:20]] if scored else candidates[:20]

        # Stage 2: DeepSeek AI selection (respecting subgroup/resolution/language priority)
        if self._client is not None and ai_pool:
            ai_res = self._ask_ai(anime_name, target_ep, ai_pool, eff_prefs)
            if ai_res is not None:
                return ai_res

        # Stage 3: Safe rule-based fallback
        if scored:
            best_score, best_cand, best_grp, best_reason = scored[0]
            if best_score >= 100:  # Must have confident episode match for rule-only selection
                return MatchResult(
                    candidate=best_cand,
                    score=best_score,
                    reason=best_reason,
                    subgroup=best_grp,
                    method="rules",
                )

        return None

    def _ask_ai(
        self,
        anime_name: str,
        target_ep: int,
        candidates: list[TorrentCandidate],
        prefs: dict[str, Any],
    ) -> Optional[MatchResult]:
        assert self._client is not None
        lines = "\n".join(f"{i}. {c.title}" for i, c in enumerate(candidates))
        subgroups = " > ".join(prefs.get("subgroup_priority") or []) or "不限"
        resolutions = " > ".join(prefs.get("resolution_priority") or []) or "1080p > 4K > 720p"
        languages = " > ".join(prefs.get("language_priority") or []) or "简日双语 > 简体 > 繁日"
        excludes = ", ".join(prefs.get("exclude_keywords") or []) or "合集, 全集"

        prompt = f"""你是专业的动画资源筛选器。请为《{anime_name}》挑选第 {target_ep} 集（{target_ep:02d}）的单集最佳资源。

筛选优先级（从高到低）：
1. 必须是第 {target_ep} 集的单集资源，严格排除合集/全集及关键词：{excludes}。
2. 字幕组优先级：{subgroups}
3. 画质优先级：{resolutions}
4. 字幕语言优先级：{languages}

候选列表：
{lines}

请仅返回严格 JSON 对象（不要 markdown 围栏、不要多余文字）：
{{"index": 整数(找不到则返回-1), "subgroup": "字幕组名", "reason": "简短中文理由"}}"""

        try:
            resp = self._client.chat.completions.create(
                model=self.model,
                messages=[
                    {"role": "system", "content": "你只输出合法 JSON 对象。"},
                    {"role": "user", "content": prompt},
                ],
                temperature=0.1,
                timeout=20,
            )
            raw = resp.choices[0].message.content or ""
            parsed = _extract_json_object(raw)
            if not parsed:
                logger.warning("DeepSeek 返回非 JSON 内容: %s", raw[:160])
                return None
            idx = int(parsed.get("index", -1))
            if idx == -1:
                logger.info("DeepSeek 判断当前列表无第 %s 集: %s", target_ep, parsed.get("reason", ""))
                return None
            if 0 <= idx < len(candidates):
                chosen = candidates[idx]
                return MatchResult(
                    candidate=chosen,
                    score=999,
                    reason=str(parsed.get("reason") or "AI 优选"),
                    subgroup=str(parsed.get("subgroup") or extract_subgroup(chosen.title)),
                    method="ai",
                )
        except Exception as exc:
            logger.warning("DeepSeek 调用失败，回退至本地规则筛选: %s", exc)
        return None
