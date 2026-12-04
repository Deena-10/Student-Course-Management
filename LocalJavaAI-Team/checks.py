"""Deterministic scope checks for the Student Course Management project.

The Reviewer used to be an LLM that was asked to be "strict", but a 7B model
approves almost anything. These checks are plain Python, so the same text
always gives the same verdict.
"""
import re

# (regex, label) - anything matching is outside the project scope.
FORBIDDEN = [
    (r"\bdocker(file|ize|ized|ise)?\b", "Docker"),
    (r"\bkubernetes\b|\bk8s\b", "Kubernetes"),
    (r"\bci/?cd\b|\bjenkins\b|\bgithub actions\b|\bgitlab\b", "CI/CD"),
    (r"\bswagger\b|\bopenapi\b|\bspringdoc\b", "Swagger/OpenAPI"),
    (r"\bdeploy(ment|ing|ed)?\b", "deployment"),
    (r"\bmonitor(ing)?\b|\bprometheus\b|\bgrafana\b", "monitoring"),
    (r"\bcach(e|ing)\b|\bredis\b", "caching"),
    (r"\bmicroservices?\b", "microservices"),
    (r"\bjwt\b|\bspring security\b|\bauthenticat\w*|\bauthoriz\w*|\brole-based\b", "security/auth"),
    (r"\bh2\b|\bmysql\b|\bmongo(db)?\b|\bsqlite\b", "non-PostgreSQL database"),
    (r"\bgrades?\b|\bgpa\b|\battendance\b", "grades/attendance"),
    (r"\binternationali[sz]ation\b|\bi18n\b|\blocali[sz]ation\b", "internationalization"),
    (r"\blombok\b", "Lombok"),
    (r"\bansible\b|\bpuppet\b|\bterraform\b", "config-management tool"),
    (r"\bsharding\b|\bkafka\b|\brabbitmq\b", "advanced infrastructure"),
    (r"\bperformance testing\b|\bload testing\b", "performance testing"),
    (r"\bslf4j\b|\blogback\b", "logging framework"),
]

# Lines that say "no X" / "without X" are not violations.
NEGATION = re.compile(r"\b(no|not|without|never|avoid|exclude[sd]?)\b|n't", re.I)

BASES = ("Student", "Course", "Enrollment")
LAYERS = ("Repository", "Service", "Controller")
REQUIRED_CLASSES = [b + l for b in BASES for l in LAYERS]

NAME_TOKEN = re.compile(r"\b([A-Z][A-Za-z]*(?:Entity|Repository|Service|Controller))\b")
ALLOWED_NAME = re.compile(r"^(Student|Course|Enrollment)(Entity|Repository|Service|Controller)$")
GENERIC_OK = {"JpaRepository", "CrudRepository", "RestController"}


def check_document(text: str, label: str) -> list[str]:
    """Return a list of problems found in one document (architecture or plan)."""
    issues: list[str] = []
    seen = set()

    for line in text.splitlines():
        stripped = line.strip()
        if not stripped or NEGATION.search(stripped):
            continue
        for pattern, name in FORBIDDEN:
            if re.search(pattern, stripped, re.I) and (name, stripped) not in seen:
                seen.add((name, stripped))
                issues.append(f"[{label}] Out of scope: {name} -> \"{stripped[:90]}\"")

    for token in sorted(set(NAME_TOKEN.findall(text))):
        if token in GENERIC_OK or ALLOWED_NAME.match(token):
            continue
        issues.append(f"[{label}] Class name not in spec: {token}")

    for cls in REQUIRED_CLASSES:
        if cls not in text:
            issues.append(f"[{label}] Missing required class: {cls}")

    low = text.lower()
    for needle, name in (("postgresql", "PostgreSQL"), ("maven", "Maven")):
        if needle not in low:
            issues.append(f"[{label}] Does not mention {name}")

    return issues