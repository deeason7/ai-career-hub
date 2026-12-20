"""Keep the bundled Streamlit sample in sync with the live demo contract."""

import argparse
import json
from dataclasses import asdict
from pathlib import Path

from app.services.ats_scorer import calculate_ats_score
from app.services.demo_fixtures import (
    JOBS,
    catalog,
    resume_text,
    saved_letter,
    saved_resume,
)

ROOT = Path(__file__).resolve().parents[2]
REFERENCE = ROOT / "frontend/careerhub_frontend/demo_reference.json"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--write", action="store_true", help="Regenerate the bundled reference."
    )
    args = parser.parse_args()
    data = {
        "catalog": catalog(),
        "saved_scores": {
            job_id: asdict(
                calculate_ats_score(resume_text(), job.posting, include_semantic=False)
            )
            for job_id, job in JOBS.items()
        },
        "saved_letters": {job_id: saved_letter(job) for job_id, job in JOBS.items()},
        "saved_resumes": {job_id: saved_resume(job) for job_id, job in JOBS.items()},
    }
    expected = json.dumps(data, indent=2, ensure_ascii=False, sort_keys=True) + "\n"
    if args.write:
        REFERENCE.write_text(expected, encoding="utf-8")
    elif not REFERENCE.exists() or REFERENCE.read_text(encoding="utf-8") != expected:
        raise SystemExit(
            "The bundled demo is stale. Regenerate it with --write and commit the result."
        )
    print("The bundled demo matches the API fixture and offline scorer.")


if __name__ == "__main__":
    main()
