"""Landing showcase and responsive styles for the public entry page.

Pure HTML/CSS through st.html (scripts don't survive sanitization anyway): a
staggered entrance on the hero, scroll-driven reveals where the browser
supports `animation-timeline: view()`, and plain static content everywhere
else. Palette mirrors .streamlit/config.toml and ui's tone colors.
"""

from __future__ import annotations

import streamlit as st

LANDING_STYLE = """
<style>
  .st-key-landing-hero { border:1px solid rgba(79,70,229,.18); border-radius:22px;
    background:linear-gradient(120deg, rgba(79,70,229,.10), transparent 72%);
    padding:clamp(1rem, 3vw, 2.5rem); }
  .st-key-landing-hero h1 { font-size:clamp(2.25rem, 5vw, 3.8rem);
    line-height:1.08; letter-spacing:-.04em; padding-top:0; }
  .st-key-showcase-footer { align-items:center; }
  .ch-show { max-width:1020px; margin:0 auto; padding:2.4rem 0 .6rem; }
  .ch-show h2 { margin:0 0 .2rem; padding:0; font-size:clamp(1.7rem, 3.8vw, 2.5rem); }
  .ch-feat { display:flex; gap:2.4rem; align-items:center; padding:1.55rem 0;
    border-bottom:1px solid rgba(90,100,114,.22); }
  .ch-flip { flex-direction:row-reverse; }
  .ch-feat-text { flex:1 1 0; min-width:0; }
  .ch-feat-art { flex:1 1 0; min-width:0; display:flex; justify-content:center;
    align-items:center; flex-direction:column; gap:.45rem; color:#1c1e26; }
  .ch-kicker { letter-spacing:.14em; font-size:.7rem; font-weight:700; color:#4f46e5;
    text-transform:uppercase; }
  .ch-feat-title { font-size:1.45rem; font-weight:800; margin:.35rem 0 .55rem;
    padding:0; line-height:1.2; }
  .ch-feat-copy { line-height:1.6; margin:0; }
  .ch-example { font-size:.73rem; color:var(--text-color, #5a6472); }
  .ch-art-card { background:#fff; border:1px solid #e3e5ee; border-radius:16px;
    max-width:100%; box-sizing:border-box; padding:1.2rem 1.4rem;
    box-shadow:0 12px 32px rgba(28,30,38,.08); }

  .ch-chip { display:inline-block; background:#4f46e5; color:#fff; padding:2px 9px;
    border-radius:12px; font-size:.72rem; margin:2px; }
  .ch-chip-good { background:#1e7e34; }
  .ch-chip-warn { background:#8a6308; }
  .ch-chip-ghost { background:#eceef6; color:#3b3f4d; }

  .ch-doc-row { display:flex; align-items:center; gap:1rem; }
  .ch-doc { width:110px; flex:none; background:#fff; border:1px solid #e3e5ee;
    border-radius:10px; padding:.7rem; }
  .ch-doc i { display:block; height:7px; border-radius:4px; background:#e9eaf2;
    margin:.42rem 0; }
  .ch-doc .ch-doc-head { width:55%; background:#cfd3ea; }
  .ch-arrow { color:#8a90a0; font-size:1.2rem; flex:none; }
  .ch-chips { display:flex; flex-wrap:wrap; align-content:center; max-width:230px; }

  .ch-gauge-row { display:flex; align-items:center; gap:1.5rem; }
  .ch-gauge { width:118px; height:118px; border-radius:50%; flex:none;
    background:conic-gradient(#4f46e5 0 82%, #eceef6 0); display:grid;
    place-items:center; }
  .ch-gauge-num { width:90px; height:90px; border-radius:50%; background:#fff;
    display:flex; flex-direction:column; align-items:center; justify-content:center;
    font-weight:800; font-size:1.65rem; }
  .ch-gauge-num small { font-size:.6rem; font-weight:600; color:#8a90a0;
    letter-spacing:.08em; text-transform:uppercase; }
  .ch-weights { flex:1; min-width:170px; }
  .ch-w { display:flex; align-items:center; gap:.5rem; margin:.45rem 0;
    font-size:.74rem; color:#5a6472; }
  .ch-w span { width:64px; flex:none; }
  .ch-w b { color:#1c1e26; }
  .ch-track { flex:1; height:7px; border-radius:4px; background:#eceef6;
    overflow:hidden; }
  .ch-track i { display:block; height:100%; border-radius:4px; background:#4f46e5; }

  .ch-letter { position:relative; width:230px; background:#fff;
    border:1px solid #e3e5ee; border-radius:12px; padding:1.1rem;
    box-shadow:0 12px 32px rgba(28,30,38,.08); }
  .ch-letter i { display:block; height:7px; border-radius:4px; background:#e9eaf2;
    margin:.5rem 0; }
  .ch-stamp { position:absolute; right:-14px; top:-14px; transform:rotate(5deg);
    background:#fff; border:2px solid #1e7e34; color:#1e7e34; font-weight:700;
    font-size:.7rem; padding:.28rem .55rem; border-radius:8px; white-space:nowrap; }

  .ch-gap-cols { display:flex; gap:1.2rem; flex-wrap:wrap; }
  .ch-label { display:block; font-size:.66rem; font-weight:700; letter-spacing:.06em;
    text-transform:uppercase; color:#8a90a0; margin-bottom:.25rem; }
  .ch-qs { margin-top:.9rem; }
  .ch-qs i { display:block; height:7px; border-radius:4px; background:#e9eaf2;
    margin:.45rem 0; }

  .ch-pipe { display:flex; flex-wrap:wrap; align-items:flex-start;
    justify-content:center; gap:2px; }
  .ch-node { display:flex; flex-direction:column; align-items:center; gap:3px;
    width:54px; }
  .ch-node span { width:38px; height:38px; border-radius:50%; background:#fff;
    border:2px solid #e3e5ee; display:grid; place-items:center; font-size:1rem;
    animation:ch-node-glow 5.6s infinite; animation-delay:calc(var(--d) * .8s); }
  .ch-node small { font-size:.6rem; color:#5a6472; }
  .ch-link { width:12px; height:2px; background:#e3e5ee; margin-top:18px; }
  @keyframes ch-node-glow {
    0%, 15%, 100% { border-color:#e3e5ee; box-shadow:none; transform:none; }
    5%, 10% { border-color:#4f46e5; box-shadow:0 0 0 6px rgba(79,70,229,.12);
      transform:translateY(-2px); }
  }

  .ch-board { display:flex; gap:.55rem; flex-wrap:wrap; }
  .ch-col { background:#f4f5f8; border-radius:10px; padding:.5rem .55rem;
    min-width:84px; }
  .ch-col b { display:block; font-size:.64rem; color:#5a6472; white-space:nowrap;
    margin-bottom:.15rem; }
  .ch-col i { display:block; height:24px; background:#fff; border:1px solid #e3e5ee;
    border-radius:6px; margin-top:.3rem; }

  @keyframes ch-rise {
    from { opacity:0; transform:translateY(26px); }
    to { opacity:1; transform:none; }
  }
  @supports (animation-timeline: view()) {
    .ch-reveal { animation-name:ch-rise; animation-duration:1ms;
      animation-fill-mode:both; animation-timeline:view();
      animation-range:entry 5% entry 45%; }
  }
  @media (max-width:760px) {
    .st-key-landing-hero [data-testid="stHorizontalBlock"] { flex-direction:column; gap:1.25rem; }
    .st-key-landing-hero [data-testid="stColumn"] { width:100%; }
    .ch-feat, .ch-flip { flex-direction:column; align-items:stretch; gap:1.2rem; }
    .ch-gauge-row { flex-wrap:wrap; justify-content:center; }
  }
  @media (prefers-reduced-motion: reduce) {
    .ch-show, .ch-show * { animation:none !important; }
  }
</style>
"""

_ART_RESUME = (
    '<div class="ch-art-card ch-doc-row">'
    '<div class="ch-doc"><i class="ch-doc-head"></i><i></i><i style="width:85%"></i>'
    '<i style="width:70%"></i><i style="width:90%"></i></div>'
    '<div class="ch-arrow">→</div>'
    '<div class="ch-chips">'
    '<span class="ch-chip">Python</span><span class="ch-chip">FastAPI</span>'
    '<span class="ch-chip">PostgreSQL</span><span class="ch-chip">Docker</span>'
    '<span class="ch-chip">AWS</span>'
    '<span class="ch-chip ch-chip-ghost">indexed for retrieval ✓</span>'
    "</div></div>"
)

_ART_ATS = (
    '<div class="ch-art-card ch-gauge-row">'
    '<div class="ch-gauge"><div class="ch-gauge-num">82<small>match</small></div></div>'
    '<div class="ch-weights">'
    '<div class="ch-w"><span>Semantic</span>'
    '<div class="ch-track"><i style="width:100%"></i></div><b>50%</b></div>'
    '<div class="ch-w"><span>Keywords</span>'
    '<div class="ch-track"><i style="width:60%"></i></div><b>30%</b></div>'
    '<div class="ch-w"><span>Structure</span>'
    '<div class="ch-track"><i style="width:40%"></i></div><b>20%</b></div>'
    "</div></div>"
)

_ART_LETTER = (
    '<div class="ch-letter">'
    '<div class="ch-stamp">Honesty 9/10 · Tone 8/10 ✓</div>'
    '<i style="width:40%"></i><i></i><i style="width:92%"></i><i style="width:85%"></i>'
    '<i style="width:60%"></i><i style="width:88%"></i><i style="width:45%"></i>'
    "</div>"
)

_ART_GAP = (
    '<div class="ch-art-card">'
    '<div class="ch-gap-cols">'
    '<div><span class="ch-label">On your resume</span>'
    '<span class="ch-chip ch-chip-good">Python</span>'
    '<span class="ch-chip ch-chip-good">SQL</span>'
    '<span class="ch-chip ch-chip-good">Docker</span></div>'
    '<div><span class="ch-label">Worth adding</span>'
    '<span class="ch-chip ch-chip-warn">Terraform</span>'
    '<span class="ch-chip ch-chip-warn">Kubernetes</span></div>'
    "</div>"
    '<div class="ch-qs"><span class="ch-label">Likely interview questions</span>'
    '<i></i><i style="width:78%"></i><i style="width:64%"></i></div>'
    "</div>"
)

# Mirrors the real seven-step agent pipeline, in order.
_PIPELINE = [
    ("🔗", "scrape"),
    ("🏷️", "extract"),
    ("🔎", "research"),
    ("🎯", "score"),
    ("🧩", "gaps"),
    ("✉️", "letter"),
    ("🎤", "questions"),
]

_ART_BOARD = (
    '<div class="ch-art-card ch-board">'
    '<div class="ch-col"><b>💭 Wishlist</b><i></i><i></i></div>'
    '<div class="ch-col"><b>📤 Applied</b><i></i><i></i><i></i></div>'
    '<div class="ch-col"><b>🎯 Interview</b><i></i></div>'
    '<div class="ch-col"><b>🎉 Offer</b><i></i></div>'
    "</div>"
)


def _art_agent() -> str:
    nodes = []
    for i, (emoji, label) in enumerate(_PIPELINE):
        nodes.append(
            f'<div class="ch-node" style="--d:{i}"><span>{emoji}</span><small>{label}</small></div>'
        )
        if i < len(_PIPELINE) - 1:
            nodes.append('<i class="ch-link"></i>')
    return f'<div class="ch-art-card ch-pipe">{"".join(nodes)}</div>'


_FEATURES = [
    {
        "kicker": "Résumés",
        "title": "Review your skills and experience",
        "copy": "See the skills, roles, and projects extracted from your résumé. Cover letters use "
        "the résumé you select as evidence.",
        "art": _ART_RESUME,
    },
    {
        "kicker": "Job Match",
        "title": "See how your résumé fits the role",
        "copy": "Compare a résumé with a posting and inspect the contributions from meaning, "
        "keywords, and résumé structure.",
        "art": _ART_ATS,
        "example": True,
    },
    {
        "kicker": "Cover letters",
        "title": "Draft and review a cover letter",
        "copy": "Review how the letter uses your experience, refine it, and save the version "
        "you want to send as a PDF.",
        "art": _ART_LETTER,
        "example": True,
    },
    {
        "kicker": "Skill Gap and Interview Prep",
        "title": "Prepare for the requirements in the posting",
        "copy": "Review qualifications to build or verify and practice interview questions "
        "tied to the role.",
        "art": _ART_GAP,
    },
    {
        "kicker": "Quick Apply",
        "title": "Start with a job posting link",
        "copy": "Import a posting, compare the role with your résumé, and prepare a draft and "
        "interview questions in one workflow.",
        "art": _art_agent(),
    },
    {
        "kicker": "Tracker",
        "title": "Keep track of each application",
        "copy": "See which roles are on your wishlist, submitted, in interviews, or at offer "
        "stage. Update the status as you hear back.",
        "art": _ART_BOARD,
    },
]


def _feature_section(i: int, feat: dict) -> str:
    flip = " ch-flip" if i % 2 else ""
    example = '<span class="ch-example">Example result</span>' if feat.get("example") else ""
    return (
        f'<section class="ch-feat{flip} ch-reveal">'
        f'<div class="ch-feat-text"><div class="ch-kicker">{feat["kicker"]}</div>'
        f'<h3 class="ch-feat-title">{feat["title"]}</h3>'
        f'<p class="ch-feat-copy">{feat["copy"]}</p></div>'
        f'<div class="ch-feat-art"><div aria-hidden="true">{feat["art"]}</div>{example}</div>'
        "</section>"
    )


def render() -> None:
    """Show the product walkthrough below the first-screen actions."""
    sections = "".join(_feature_section(i, f) for i, f in enumerate(_FEATURES))
    st.html(
        f'<section class="ch-show" aria-labelledby="showcase-title">'
        f'<h2 id="showcase-title">What’s inside</h2>{sections}</section>'
    )
