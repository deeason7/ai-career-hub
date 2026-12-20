"""Fictional data shared by the demo API and the offline reference."""

import json
from dataclasses import asdict, dataclass
from hashlib import sha256

from app.services.llm_schemas import JobExtraction
from app.services.resume_parser import ParsedResume


@dataclass(frozen=True)
class Experience:
    title: str
    company: str
    duration: str
    bullets: tuple[str, ...]

    def reference(self) -> dict:
        return {
            "title": self.title,
            "company": self.company,
            "duration": self.duration,
            "description": " ".join(self.bullets),
        }


EXPERIENCE = (
    Experience(
        "Data Engineering Intern",
        "Cedar Transit Research",
        "January 2025 – August 2025",
        (
            "Combined two n8n review workflows into one pipeline for 180 weekly support tickets.",
            "Added Python validation checks and measured a 16% drop in model requests on a test set.",
            "Wrote pytest regression tests for ticket routing and documented the support handoff.",
            "Used SQL to audit duplicate records and reported weekly data quality trends.",
        ),
    ),
    Experience(
        "Software Engineering Intern",
        "Juniper Atlas Studio",
        "May 2024 – August 2024",
        (
            "Built an internal FastAPI service that tracks review jobs in PostgreSQL.",
            "Defined request and response schemas with Pydantic and added API integration tests.",
            "Added Docker builds and GitHub Actions checks for API and database changes.",
            "Documented local setup and rehearsed database migration rollbacks with the team.",
        ),
    ),
)
BULLET_COUNT = sum(len(role.bullets) for role in EXPERIENCE)

_RESUME = ParsedResume(
    full_name="Maya Calder",
    email="maya.calder@example.com",
    phone="+1 312-555-0148",
    location="Chicago, IL",
    linkedin_url="https://linkedin.example/in/maya-calder",
    github_url="https://github.example/maya-calder",
    summary=(
        "Early-career engineer who builds Python services and tests applied AI workflows. "
        "Internship experience spans API development, data quality and reliable deployments."
    ),
    skills=[
        "API development",
        "Data validation",
        "Automated testing",
        "CI/CD",
        "Retrieval-augmented generation (RAG)",
    ],
    programming_languages=["Python", "SQL"],
    frameworks=["FastAPI", "Pydantic", "pytest"],
    tools=["PostgreSQL", "Docker", "GitHub Actions", "Qdrant", "n8n"],
    experience=[role.reference() for role in EXPERIENCE],
    education=[
        {
            "degree": "B.S. Information Science",
            "institution": "Aster College",
            "year": "2025",
            "gpa": "3.7/4.0",
        }
    ],
    certifications=["Certificate in Data Engineering Foundations — Aster College, 2025"],
    projects=[
        {
            "name": "Trailnote",
            "description": (
                "Built a document assistant that retrieves evidence from Qdrant, validates "
                "structured model outputs and checks citations against source passages."
            ),
            "tech_stack": ["Python", "FastAPI", "Pydantic", "Qdrant", "pytest"],
        }
    ],
)


@dataclass(frozen=True)
class SampleJob:
    title: str
    company: str
    location: str
    work_model: str
    employment_type: str
    experience_level: str
    team: str
    responsibilities: tuple[str, ...]
    required_skills: tuple[str, ...]
    preferred_skills: tuple[str, ...]

    @property
    def posting(self) -> str:
        return "\n".join(
            (
                self.title,
                self.company,
                f"{self.location} · {self.work_model} · {self.employment_type}",
                self.experience_level,
                "",
                "About the team",
                self.team,
                "",
                "What you'll do",
                *[f"- {item}" for item in self.responsibilities],
                "",
                "Required qualifications",
                *[f"- {item}" for item in self.required_skills],
                "",
                "Preferred qualifications",
                *[f"- {item}" for item in self.preferred_skills],
            )
        )

    def reference(self) -> dict:
        return JobExtraction(
            title=self.title,
            company=self.company,
            required_skills=list(self.required_skills),
            preferred_skills=list(self.preferred_skills),
            experience_level=self.experience_level,
            description_summary=self.team,
        ).model_dump()


JOBS = {
    "platform": SampleJob(
        title="Backend Engineer",
        company="Northwind Labs",
        location="Chicago, IL",
        work_model="Hybrid, two office days per week",
        employment_type="Full time",
        experience_level="Early career, 0–2 years; internships count",
        team=(
            "Our platform team builds the APIs retailers use to track fulfillment exceptions. "
            "You will join four engineers responsible for the services behind delivery updates, "
            "shipment investigations and internal support tools."
        ),
        responsibilities=(
            "Build and maintain REST APIs that expose shipment events and exception history.",
            "Write and review PostgreSQL migrations and split slow requests into background jobs.",
            "Add tests, document release steps and investigate failures alongside a senior engineer.",
        ),
        required_skills=(
            "Python and FastAPI for API development",
            "SQL and PostgreSQL for relational data and migrations",
            "Docker and CI/CD for repeatable builds",
            "Automated testing for service and database behavior",
        ),
        preferred_skills=(
            "Experience operating production Redis queues",
            "Deploying and troubleshooting services on AWS",
        ),
    ),
    "applied-ai": SampleJob(
        title="Applied AI Engineer",
        company="Harbor Signal",
        location="United States",
        work_model="Remote",
        employment_type="Full time",
        experience_level="Early career, 0–2 years; internships or project work count",
        team=(
            "We build a document study assistant for customer support teams. You will help "
            "reviewers find the right policy excerpt, inspect citations and report cases "
            "where search results or generated answers go wrong."
        ),
        responsibilities=(
            "Maintain Python document ingestion and retrieval pipelines.",
            "Record retrieval and citation failures and expand a labeled evaluation dataset.",
            "Validate structured model outputs and troubleshoot pipeline regressions.",
        ),
        required_skills=(
            "Python for data pipelines and service integration",
            "Qdrant or another vector store for retrieval-augmented generation (RAG)",
            "Pydantic for structured model outputs",
            "Automated testing and evaluation of incorrect or unsupported results",
        ),
        preferred_skills=(
            "n8n for workflow automation",
            "Terraform for repeatable infrastructure",
            "Model observability and monitoring in production",
        ),
    ),
}


def resume_text(priority: list[int] | None = None) -> str:
    """Render fixture facts and optionally reorder bullets within their original roles."""
    rank = {bullet_id: position for position, bullet_id in enumerate(priority or [])}
    headers = (
        _RESUME.full_name,
        f"Email: {_RESUME.email}",
        f"Phone: {_RESUME.phone}",
        f"Location: {_RESUME.location}",
        f"LinkedIn: {_RESUME.linkedin_url}",
        f"GitHub: {_RESUME.github_url}",
    )
    skill_lines = (
        ", ".join(_RESUME.skills),
        "Languages: " + ", ".join(_RESUME.programming_languages),
        "Frameworks: " + ", ".join(_RESUME.frameworks),
        "Tools: " + ", ".join(_RESUME.tools),
    )
    roles = []
    offset = 0
    for role in EXPERIENCE:
        ordered = sorted(
            enumerate(role.bullets, offset), key=lambda pair: rank.get(pair[0], len(rank))
        )
        roles.append(
            f"{role.title} — {role.company} ({role.duration})\n"
            + "\n".join(f"- {bullet}" for _, bullet in ordered)
        )
        offset += len(role.bullets)
    projects = [
        f"{item['name']}\n{item['description']}\nTech stack: {', '.join(item['tech_stack'])}"
        for item in _RESUME.projects
    ]
    education = [
        f"{item['degree']} — {item['institution']}, {item['year']} (GPA {item['gpa']})"
        for item in _RESUME.education
    ]
    return "\n\n".join(
        (
            "\n".join(headers),
            f"SUMMARY\n{_RESUME.summary}",
            "SKILLS\n" + "\n".join(skill_lines),
            "EXPERIENCE\n" + "\n\n".join(roles),
            "PROJECTS\n" + "\n\n".join(projects),
            "EDUCATION\n" + "\n".join(education),
            "CERTIFICATIONS\n" + "\n".join(_RESUME.certifications),
        )
    )


def saved_analysis() -> dict:
    return _RESUME.model_dump()


def saved_letter(job: SampleJob) -> dict:
    return {
        "text": (
            f"Dear {job.company} hiring team,\n\n"
            f"I'm applying for the {job.title} role. At Juniper Atlas Studio, I built an "
            "internal FastAPI service that tracked review jobs in PostgreSQL. I also added "
            "Docker builds and GitHub Actions checks for changes to the API and database.\n\n"
            "At Cedar Transit Research, I combined two ticket review workflows into one n8n "
            "pipeline. My Trailnote project gave me practice retrieving documents from Qdrant "
            "and validating structured model outputs. I'd like to bring that experience to "
            f"{job.company}.\n\nSincerely,\n{_RESUME.full_name}"
        )
    }


def saved_resume(job: SampleJob) -> dict:
    return {"text": resume_text(), "job_title": job.title}


def catalog() -> dict:
    return {
        "fixture_id": FIXTURE_ID,
        "candidate": _RESUME.full_name,
        "resume": resume_text(),
        "reference_analysis": saved_analysis(),
        "jobs": [
            {
                "id": job_id,
                "label": f"{job.title} · {job.company}",
                "title": job.title,
                "company": job.company,
                "description": job.posting,
                "details": asdict(job),
                "reference_job": job.reference(),
            }
            for job_id, job in JOBS.items()
        ],
    }


# Hash the facts and rendered inputs so outputs from independently deployed
# frontend and API versions cannot accidentally mix different sample data.
FIXTURE_ID = sha256(
    json.dumps((saved_analysis(), resume_text(), [asdict(job) for job in JOBS.values()])).encode()
).hexdigest()[:16]
