"""Hybrid ATS scorer: 50% semantic similarity, 30% keyword match, 20% structure heuristics."""

import logging
import math
import os
import re
from dataclasses import dataclass, field
from functools import lru_cache
from typing import Any

logger = logging.getLogger(__name__)

# --- Model Configuration ---
# all-MiniLM-L6-v2: 80MB, 384-dim, excellent speed/quality tradeoff for CPU
# Production loads a bundled directory; local development uses the Hub cache.
MODEL_NAME = "all-MiniLM-L6-v2"


@lru_cache(maxsize=1)
def _get_model() -> Any:
    from sentence_transformers import SentenceTransformer  # lazy import

    model_path = os.environ.get("ATS_MODEL_PATH", "").strip()
    if model_path:
        logger.info("Loading bundled sentence-transformers model: %s", model_path)
        return SentenceTransformer(model_path, local_files_only=True)
    logger.info("Loading sentence-transformers model: %s", MODEL_NAME)
    return SentenceTransformer(MODEL_NAME)


def semantic_healthcheck() -> dict[str, str | None]:
    """Exercise inference so a cached but unusable model cannot pass readiness."""
    try:
        embedding = _get_model().encode(["Career Hub readiness probe"], show_progress_bar=False)[0]
        if (
            len(embedding) != 384
            or not all(math.isfinite(float(value)) for value in embedding)
            or not any(float(value) != 0 for value in embedding)
        ):
            raise ValueError("Invalid embedding from semantic model")
    except Exception as exc:
        logger.exception("Semantic model readiness failed")
        return {"status": "down", "model": MODEL_NAME, "detail": type(exc).__name__}
    return {"status": "ok", "model": MODEL_NAME, "detail": None}


# --- Constants ---
PRIORITY_KEYWORDS = {
    "python",
    "sql",
    "machine learning",
    "deep learning",
    "nlp",
    "pytorch",
    "tensorflow",
    "docker",
    "kubernetes",
    "aws",
    "azure",
    "gcp",
    "fastapi",
    "django",
    "flask",
    "react",
    "typescript",
    "ci/cd",
    "data science",
    "ai",
    "llm",
    "rag",
    "fine-tuning",
    "mlops",
    "spark",
    "hadoop",
    "airflow",
    "dbt",
    "kafka",
    "elasticsearch",
    "pandas",
    "numpy",
    "scikit-learn",
    "xgboost",
    "lightgbm",
}

SECTION_PATTERNS = {
    "experience": r"(?:(?:professional|work|relevant) )?experience|employment(?: history)?|work history",
    "education": r"education(?: and training)?|academic background|degrees",
    "skills": r"(?:technical )?skills(?: and tools)?|technologies|tech stack|competencies",
    "projects": r"(?:(?:selected|personal|academic) )?projects|portfolio|open.source contributions",
    "summary": r"(?:professional )?(?:summary|objective|profile)|about me",
    "certifications": r"certifications?|licen[cs]es?|credentials|certifications and licenses",
}

# Segment-level markers for JD boilerplate (EEO statements, benefits lists).
# Matched as lowercase substrings; a hit drops the whole sentence/line before
# keyword extraction so legal text never surfaces as "missing skills".
_BOILERPLATE_MARKERS = (
    "equal opportunity",
    "equal employment",
    "without regard to",
    "reasonable accommodation",
    "all qualified applicants",
    "affirmative action",
    "protected veteran",
    "protected characteristic",
    "criminal histor",
    "background check",
    "e-verify",
    "drug-free workplace",
    "drug free workplace",
    "401(k)",
    "401k",
    "paid time off",
    "parental leave",
    "tuition reimbursement",
    "health insurance",
    "dental insurance",
    "life insurance",
    "medical, dental",
    "dental, and vision",
    "dental and vision",
    "competitive salary",
    "competitive compensation",
    "comprehensive benefits",
    "benefits package",
    "access account",
    "apply online",
    "submit your application",
    "submit accurate information",
)

_QUALIFICATIONS = PRIORITY_KEYWORDS | {
    term.strip()
    for term in (
        "postgresql, redis, sqlite, mysql, oracle database, spring boot, hibernate, maven, jee, java, "
        "javascript, next.js, node.js, vue, angular, css, html, accessibility, wcag, tailwind, jest, "
        "playwright, visual regression, design system, end-to-end testing, rest api, graphql, ci/cd, "
        "microservices, sqlalchemy, alembic, pytest, git, github actions, c++, c#, .net, ruby, rails, "
        "rust, bash, linux, terraform, ansible, prometheus, grafana, mongodb, snowflake, bigquery, "
        "redshift, tableau, looker, power bi, dimensional data modeling, data modeling, data analysis, "
        "data visualization, data quality, data governance, data lineage, excel, pivot tables, etl, "
        "elt, api design, database migrations, unit testing, test automation, distributed systems, "
        "caching, incident response, observability, on-call rotation, qdrant, vector search, n8n, "
        "hugging face, transformers, embeddings, retrieval evaluation, structured outputs, pydantic, "
        "prompt engineering, classification, model evaluation, drift monitoring, quantization, "
        "financial reporting, risk assessment, fraud detection, aml, cams, kyc, gaap, cpa, cfa, "
        "object-oriented programming, communication skills, project management, technical writing, "
        "computer science, information science, software engineering, bachelor's degree, master's degree, "
        "forklift, forklift certification, pallet jack, inventory management"
    ).split(",")
}
_QUALIFICATION_ALIASES = {
    "ai/ml": "ai/ml",
    "ai / ml": "ai/ml",
    "artificial intelligence and machine learning": "ai/ml",
    "artificial intelligence": "ai",
    "ml": "machine learning",
    "natural language processing": "nlp",
    "retrieval augmented generation": "rag",
    "retrieval-augmented generation": "rag",
    "large language models": "llm",
    "llms": "llm",
    "postgres": "postgresql",
    "rest apis": "rest api",
    "restful apis": "rest api",
    "continuous integration and continuous delivery": "ci/cd",
    "ci cd": "ci/cd",
    "ci / cd": "ci/cd",
    "object oriented programming": "object-oriented programming",
    "oop": "object-oriented programming",
    "nextjs": "next.js",
    "nodejs": "node.js",
    "anti money laundering": "aml",
    "anti-money laundering": "aml",
}
_TERM_LOOKUP = {**dict.fromkeys(_QUALIFICATIONS), **_QUALIFICATION_ALIASES}
_TERM_PATTERN = re.compile(
    r"(?<![\w])(?:"
    + "|".join(re.escape(term) for term in sorted(_TERM_LOOKUP, key=lambda key: (-len(key), key)))
    + r")(?![\w])",
    flags=re.IGNORECASE,
)
_SEGMENTS = re.compile(r"(?<=[.!?])\s+|\n+")
_JOB_HEADINGS = {
    "required": (
        r"(?:minimum |basic |required )?(?:requirements|qualifications|skills)|"
        r"what (?:we(?: are|'re) looking for|you(?: will|'ll) (?:bring|need))|must.haves"
    ),
    "preferred": r"(?:preferred|desired|bonus) (?:requirements|qualifications|skills)|nice.to.haves",
    "mentioned": (
        r"(?:key )?responsibilities|what you(?: will|'ll) do|about (?:you|the (?:role|team))|"
        r"role overview|the opportunity"
    ),
    "excluded": (
        r"how to apply|application (?:process|instructions)|benefits(?: and compensation)?|"
        r"compensation(?: and benefits)?|what we offer|about (?:us|the company)|"
        r"equal opportunity(?: statement)?|location(?: and schedule)?"
    ),
}
_JOB_HEADER = re.compile(
    r"^\s*(?:#{1,4}\s+)?(?:"
    + "|".join(f"(?P<{name}>{pattern})" for name, pattern in _JOB_HEADINGS.items())
    + r")\s*(?::\s*(.*)|$)",
    flags=re.IGNORECASE,
)
_SECTION_HEADER = re.compile(
    r"^\s*(?:#{1,4}\s+)?(?:"
    + "|".join(f"(?P<{name}>{pattern})" for name, pattern in SECTION_PATTERNS.items())
    + r")\s*(?::\s*(.*)|$)",
    flags=re.IGNORECASE,
)
_QUALIFICATION_ORDER = {"required": 0, "preferred": 1, "mentioned": 2}
_SHORT_REQUIREMENT = re.compile(r"[A-Za-z][\w.+#-]*(?:\s+[A-Za-z][\w.+#-]*){0,2}")


@dataclass
class ATSResult:
    score: float  # 0–100 composite
    semantic_score: float  # sentence-transformer cosine sim (0–100)
    keyword_score: float  # keyword overlap (0–100)
    structure_score: float  # section/length heuristics (0–100)
    matched_keywords: list[str]
    missing_keywords: list[str]
    recommendations: list[str]
    section_scores: dict  # per-section semantic similarity
    breakdown: dict
    qualification_evidence: list[dict[str, str | None]] = field(default_factory=list)
    section_status: dict[str, str] = field(default_factory=dict)


# --- Semantic Similarity ---


def _cosine_similarity(a: Any, b: Any) -> float:
    """Numerically stable cosine similarity."""
    import numpy as np  # lazy import — torch/numpy only loaded on first ATS request

    norm_a = np.linalg.norm(a)
    norm_b = np.linalg.norm(b)
    if norm_a == 0 or norm_b == 0:
        return 0.0
    return float(np.dot(a, b) / (norm_a * norm_b))


def _resume_sections(resume_text: str) -> dict[str, list[str]]:
    sections: dict[str, list[str]] = {}
    current = None
    for line in resume_text.splitlines():
        header = _SECTION_HEADER.fullmatch(line)
        if header:
            current = next(name for name in SECTION_PATTERNS if header.group(name))
            sections.setdefault(current, [])
            line = header.group(len(SECTION_PATTERNS) + 1) or ""
        if current and line.strip():
            sections[current].append(line.strip())
    return sections


def _score_semantic(resume_text: str, jd_text: str) -> tuple[float, dict]:
    """Return (overall_semantic_score 0-100, per-section score dict)."""
    model = _get_model()

    # Overall similarity
    resume_emb, jd_emb = model.encode([resume_text, jd_text], show_progress_bar=False)
    overall_sim = _cosine_similarity(resume_emb, jd_emb)
    overall_score = round(max(0.0, overall_sim) * 100, 1)

    # Section-level breakdown
    section_scores: dict[str, float] = {}
    for section_name, lines in _resume_sections(resume_text).items():
        snippet = "\n".join(lines)[:600]
        if len(snippet) < 30:
            continue

        sec_emb = model.encode([snippet], show_progress_bar=False)[0]
        sim = _cosine_similarity(sec_emb, jd_emb)
        section_scores[section_name] = round(max(0.0, sim) * 100, 1)

    return overall_score, section_scores


# --- Keyword Matching ---


def _strip_boilerplate(jd_text: str) -> str:
    """Drop EEO/benefits segments from a JD before keyword extraction.

    Splits on sentence enders and newlines to preserve unpunctuated job
    requirements. A pure-boilerplate posting keeps its original text.
    """
    kept = [segment for _, segment in _job_segments(jd_text)]
    return " ".join(kept) if kept else jd_text


def _job_segments(jd_text: str):
    """Keep role text and carry the qualification heading to each following line."""
    heading = "mentioned"
    for line in jd_text.splitlines():
        header = _JOB_HEADER.fullmatch(line)
        if header:
            heading = next(name for name in _JOB_HEADINGS if header.group(name))
            line = header.group(len(_JOB_HEADINGS) + 1) or ""
        if heading == "excluded":
            continue
        for segment in re.split(r"(?<=[.!?])\s+|;", line):
            segment = segment.strip()
            lower = segment.lower()
            if not segment or any(marker in lower for marker in _BOILERPLATE_MARKERS):
                continue
            kind = heading
            if re.search(r"\b(?:preferred|a plus|nice to have|desirable)\b", lower):
                kind = "preferred"
            elif re.search(r"\b(?:required|must have|essential)\b", lower):
                kind = "required"
            yield kind, segment


def _terms_in(text: str):
    for match in _TERM_PATTERN.finditer(text):
        term = match[0].lower()
        yield _TERM_LOOKUP[term] or term


def _qualification_evidence(resume_text: str, jd_text: str) -> list[dict[str, str | None]]:
    resume_evidence: dict[str, str] = {}
    resume_lines = _SEGMENTS.split(resume_text)
    for line in resume_lines:
        for term in _terms_in(line):
            resume_evidence.setdefault(term, line.strip()[:280])

    job_evidence: dict[str, dict[str, str | None]] = {}
    kind_by_term = {}
    for kind, segment in _job_segments(jd_text):
        terms = dict.fromkeys(_terms_in(segment))
        if kind != "mentioned":
            # Keep concise, explicitly listed qualifications outside the built-in vocabulary.
            for item in re.split(r"\s*(?:,|\band\b|\bor\b)\s*", segment.lstrip("-•* ")):
                term = item.strip(" .")
                if (
                    _SHORT_REQUIREMENT.fullmatch(term)
                    and any(char.isupper() for char in term)
                    and not any(_terms_in(term))
                ):
                    words = term.casefold()
                    terms[words] = None
                    exact = re.compile(rf"(?<!\w){re.escape(words)}(?!\w)", re.IGNORECASE)
                    for line in resume_lines:
                        if exact.search(line):
                            resume_evidence.setdefault(words, line.strip()[:280])
                            break
        for term in terms:
            priority = _QUALIFICATION_ORDER[kind]
            if priority >= kind_by_term.get(term, 3):
                continue
            kind_by_term[term] = priority
            resume_excerpt = resume_evidence.get(term)
            job_evidence[term] = {
                "term": term,
                "requirement": kind,
                "status": "matched" if resume_excerpt else "missing",
                "job_excerpt": segment[:280],
                "resume_excerpt": resume_excerpt,
            }
    return [
        job_evidence[term]
        for term in sorted(
            job_evidence, key=lambda k: (kind_by_term[k], k not in PRIORITY_KEYWORDS)
        )
    ]


def _coverage(evidence: list[dict[str, str | None]]) -> tuple[float, list[str], list[str]]:
    if not evidence:
        return 0.0, [], []
    matched = []
    missing = []
    total_weight = earned_weight = 0
    for item in evidence:
        term = str(item["term"])
        weight = 1 + (item["requirement"] == "required" or term in PRIORITY_KEYWORDS)
        total_weight += weight
        if item["status"] == "matched":
            earned_weight += weight
            matched.append(term)
        else:
            missing.append(term)
    score = round(earned_weight / total_weight * 100, 1)
    if missing:
        score = min(score, 99.9)
    return score, matched, missing


def _score_keywords(resume_text: str, jd_text: str) -> tuple[float, list[str], list[str]]:
    return _coverage(_qualification_evidence(resume_text, jd_text))


# --- Structure Scoring ---


def _score_structure(resume_text: str) -> tuple[float, list[str]]:
    found = {name for name, lines in _resume_sections(resume_text).items() if lines}
    score = len(found) / len(SECTION_PATTERNS) * 100

    recs: list[str] = []
    if "summary" not in found:
        recs.append("Add a professional summary at the top of your resume.")
    if "experience" not in found:
        recs.append("Add a dedicated 'Experience' section.")
    if "skills" not in found:
        recs.append("Add a 'Skills' section with relevant technical skills.")
    if "projects" not in found:
        recs.append("Consider adding a 'Projects' section to showcase practical work.")

    word_count = len(resume_text.split())
    if word_count < 200:
        recs.append(f"Resume is very short ({word_count} words). Aim for 400–600 words.")
    elif word_count > 900:
        recs.append(f"Resume is long ({word_count} words). Consider trimming to one page.")

    return round(score, 1), recs


# --- Main Entry Point ---


def calculate_ats_score(
    resume_text: str, job_description: str, *, include_semantic: bool = True
) -> ATSResult:
    # Keyword matching already drops EEO and benefits text. The semantic channel
    # needs the same view of the posting or half the composite still drifts with
    # the length of a company's legal boilerplate.
    jd_text = _strip_boilerplate(job_description)

    semantic_available = include_semantic
    semantic_score, section_scores = 0.0, {}
    if include_semantic:
        try:
            semantic_score, section_scores = _score_semantic(resume_text, jd_text)
        except Exception as exc:
            logger.warning("Semantic scoring failed, using keyword and structure scoring: %s", exc)
            semantic_available = False

    evidence = _qualification_evidence(resume_text, job_description)
    kw_score, matched, missing = _coverage(evidence)
    struct_score, struct_recs = _score_structure(resume_text)

    # Composite — if semantic scoring failed, shift weight to keyword
    if not semantic_available:
        final = round(kw_score * 0.80 + struct_score * 0.20, 1)
        kw_weight, sem_weight = 0.80, 0.0
    else:
        final = round(semantic_score * 0.50 + kw_score * 0.30 + struct_score * 0.20, 1)
        kw_weight, sem_weight = 0.30, 0.50

    recommendations: list[str] = []
    if missing:
        top_missing = missing[:5]
        recommendations.append(
            "Check your evidence for these qualifications before editing the résumé: "
            + ", ".join(top_missing)
        )

    # Semantic-aware recommendations
    if semantic_score > 0 and semantic_score < 50:
        recommendations.append(
            "Your resume has low semantic alignment with this JD. "
            "Use specific examples from your experience that address the role."
        )

    weak_sections = [sec for sec, score in section_scores.items() if score < 40]
    if weak_sections:
        recommendations.append(
            f"These sections have low alignment with the JD: {', '.join(weak_sections)}. "
            "Consider adding more relevant content to them."
        )

    recommendations.extend(struct_recs)

    sections = _resume_sections(resume_text)
    section_status = {
        name: (
            "missing"
            if not sections.get(name)
            else "scored"
            if name in section_scores
            else "unavailable"
        )
        for name in SECTION_PATTERNS
    }
    return ATSResult(
        score=final,
        semantic_score=semantic_score,
        keyword_score=kw_score,
        structure_score=struct_score,
        matched_keywords=matched[:30],
        missing_keywords=missing[:20],
        recommendations=recommendations,
        section_scores=section_scores,
        qualification_evidence=evidence[:50],
        section_status=section_status,
        breakdown={
            "semantic_score": semantic_score,
            "keyword_score": kw_score,
            "structure_score": struct_score,
            "semantic_weight": sem_weight,
            "keyword_weight": kw_weight,
            "structure_weight": 0.20,
            "matched_count": len(matched),
            "missing_count": len(missing),
            "model": MODEL_NAME,
        },
    )
