"""Coder agent: turns the approved design into a real Maven project.

- Boilerplate (pom.xml, application.properties, main class, README) comes from
  templates in this file. A 7B model often gets these wrong, and they are the
  same for every project.
- The 12 Java files (entities, repositories, services, controllers) are written
  by the LLM one at a time against a fixed contract.
- `mvn compile` checks the result; compiler errors go back to the LLM.
"""
import os
import re
import shutil
import subprocess
from pathlib import Path

import llm

# Spring Boot 3.5.16 was the last free 3.5 patch. Change this one line to try a
# newer line (4.x renamed some starters, so check its migration guide first).
SPRING_BOOT_VERSION = "3.5.16"
BASE_PACKAGE = "com.example.studentcourse"
# Folders are anchored to the repository root (the parent of LocalJavaAI-Team),
# so the result is the same no matter which folder you run the script from.
ROOT = Path(__file__).resolve().parent.parent
PROJECT_DIR = ROOT / "generated" / "student-course-system"   # rebuilt on every run
BACKEND_DIR = ROOT / "backend"                                # the copy you keep in Git
MAX_CODE_FIX_ROUNDS = 2

CODE_SYSTEM = (
    "You are a senior Java 17 / Spring Boot 3 developer. Output ONLY the "
    "complete Java source of the one requested file inside a single ```java "
    "code block. No explanations."
)

CONTRACT = f"""PROJECT CONTRACT (every file must follow it exactly):
- Java 17, Spring Boot 3, Spring Data JPA, PostgreSQL. Use jakarta.persistence
  imports (never javax). Do not use Lombok.
- Base package {BASE_PACKAGE} with sub-packages entity, repository, service, controller.
- Student(id: Long, name: String, email: String)
- Course(id: Long, title: String, description: String)
- Enrollment(id: Long, student: Student, course: Course)
- Use constructor injection. Use only the classes named in this contract plus
  Spring and JPA classes."""


# ------------------------------------------------------------ file definitions
def _crud_service(entity: str, fields: str) -> str:
    return (
        f"@Service class {entity}Service with a private final {entity}Repository "
        f"injected through the constructor. Methods: "
        f"public List<{entity}> findAll(); "
        f"public {entity} findById(Long id), which throws new "
        f"ResponseStatusException(HttpStatus.NOT_FOUND, \"{entity} not found\") "
        f"when missing; public {entity} create({entity} item); "
        f"public {entity} update(Long id, {entity} item), which loads the existing "
        f"one with findById, copies {fields}, saves and returns it; "
        f"public void delete(Long id), which calls findById then deletes it."
    )


def _crud_controller(entity: str, path: str) -> str:
    return (
        f"@RestController @RequestMapping(\"{path}\") class {entity}Controller "
        f"with a private final {entity}Service injected through the constructor. "
        f"Endpoints: @GetMapping list all; @GetMapping(\"/{{id}}\") get one; "
        f"@PostMapping create using @RequestBody and @ResponseStatus(HttpStatus.CREATED); "
        f"@PutMapping(\"/{{id}}\") update using @PathVariable and @RequestBody; "
        f"@DeleteMapping(\"/{{id}}\") with @ResponseStatus(HttpStatus.NO_CONTENT)."
    )


_ID = ("@Id @GeneratedValue(strategy = GenerationType.IDENTITY) private Long id")

# (sub-package, class name, requirements, related classes shown as context)
FILES = [
    ("entity", "Student",
     f"@Entity class Student with {_ID}; private String name; private String email; "
     "a public no-argument constructor; getters and setters for all fields.", []),
    ("entity", "Course",
     f"@Entity class Course with {_ID}; private String title; private String description; "
     "a public no-argument constructor; getters and setters for all fields.", []),
    ("entity", "Enrollment",
     f"@Entity class Enrollment with {_ID}; "
     "@ManyToOne @JoinColumn(name = \"student_id\") private Student student; "
     "@ManyToOne @JoinColumn(name = \"course_id\") private Course course; "
     "a public no-argument constructor; getters and setters for all fields. "
     "Student and Course are in the same package.", ["Student", "Course"]),

    ("service", "StudentService", _crud_service("Student", "name and email"),
     ["Student", "StudentRepository"]),
    ("service", "CourseService", _crud_service("Course", "title and description"),
     ["Course", "CourseRepository"]),
    ("service", "EnrollmentService",
     "@Service class EnrollmentService with private final EnrollmentRepository, "
     "StudentRepository and CourseRepository injected through the constructor. Methods: "
     "public Enrollment register(Long studentId, Long courseId), which loads the student "
     "and the course (throw new ResponseStatusException(HttpStatus.NOT_FOUND, ...) if "
     "either is missing), creates an Enrollment, sets both, saves and returns it; "
     "public List<Enrollment> findAll().",
     ["Enrollment", "StudentRepository", "CourseRepository", "EnrollmentRepository"]),

    ("controller", "StudentController", _crud_controller("Student", "/api/students"),
     ["Student", "StudentService"]),
    ("controller", "CourseController", _crud_controller("Course", "/api/courses"),
     ["Course", "CourseService"]),
    ("controller", "EnrollmentController",
     "@RestController @RequestMapping(\"/api/enrollments\") class EnrollmentController "
     "with a private final EnrollmentService injected through the constructor. Endpoints: "
     "@PostMapping with @RequestParam Long studentId and @RequestParam Long courseId, "
     "@ResponseStatus(HttpStatus.CREATED), returns the Enrollment; "
     "@GetMapping returns List<Enrollment>.",
     ["Enrollment", "EnrollmentService"]),
]

# ----------------------------------------------------------------- templates
# Repositories are always this exact pattern, so a template is safer than the LLM.
# (A model once wrote one without JpaRepository, and nothing could call findAll().)
REPOSITORY = f"""package {BASE_PACKAGE}.repository;

import {BASE_PACKAGE}.entity.__E__;
import org.springframework.data.jpa.repository.JpaRepository;

public interface __E__Repository extends JpaRepository<__E__, Long> {{
}}
"""

POM = """<?xml version="1.0" encoding="UTF-8"?>
<project xmlns="http://maven.apache.org/POM/4.0.0"
         xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance"
         xsi:schemaLocation="http://maven.apache.org/POM/4.0.0 https://maven.apache.org/xsd/maven-4.0.0.xsd">
  <modelVersion>4.0.0</modelVersion>

  <parent>
    <groupId>org.springframework.boot</groupId>
    <artifactId>spring-boot-starter-parent</artifactId>
    <version>__SB_VERSION__</version>
    <relativePath/>
  </parent>

  <groupId>com.example</groupId>
  <artifactId>student-course-system</artifactId>
  <version>0.0.1-SNAPSHOT</version>
  <name>student-course-system</name>

  <properties>
    <java.version>17</java.version>
    <project.build.sourceEncoding>UTF-8</project.build.sourceEncoding>
  </properties>

  <dependencies>
    <dependency>
      <groupId>org.springframework.boot</groupId>
      <artifactId>spring-boot-starter-web</artifactId>
    </dependency>
    <dependency>
      <groupId>org.springframework.boot</groupId>
      <artifactId>spring-boot-starter-data-jpa</artifactId>
    </dependency>
    <dependency>
      <groupId>org.postgresql</groupId>
      <artifactId>postgresql</artifactId>
      <scope>runtime</scope>
    </dependency>
    <dependency>
      <groupId>org.springframework.boot</groupId>
      <artifactId>spring-boot-starter-test</artifactId>
      <scope>test</scope>
    </dependency>
  </dependencies>

  <build>
    <plugins>
      <plugin>
        <groupId>org.springframework.boot</groupId>
        <artifactId>spring-boot-maven-plugin</artifactId>
      </plugin>
    </plugins>
  </build>
</project>
"""

# Each value is read from an environment variable, with the text after the colon
# as the default. Set the variables in your terminal (see README.md) or change
# the defaults here. Do NOT edit the generated application.properties: the
# generated folder is rebuilt on every run.
APP_PROPERTIES = """spring.datasource.url=jdbc:postgresql://${DB_HOST:localhost}:${DB_PORT:5432}/${DB_NAME:student_course_db}
spring.datasource.username=${DB_USER:postgres}
spring.datasource.password=${DB_PASSWORD:change_me}
server.port=${SERVER_PORT:8080}
app.cors.allowed-origins=${CORS_ORIGINS:http://localhost:5173,http://127.0.0.1:5173}
spring.jpa.hibernate.ddl-auto=update
spring.jpa.show-sql=true
"""

MAIN_CLASS = f"""package {BASE_PACKAGE};

import org.springframework.boot.SpringApplication;
import org.springframework.boot.autoconfigure.SpringBootApplication;

@SpringBootApplication
public class StudentCourseApplication {{
    public static void main(String[] args) {{
        SpringApplication.run(StudentCourseApplication.class, args);
    }}
}}
"""

# Lets the React frontend (a different port) call the API from the browser.
WEB_CONFIG = f"""package {BASE_PACKAGE}.config;

import org.springframework.beans.factory.annotation.Value;
import org.springframework.context.annotation.Configuration;
import org.springframework.web.servlet.config.annotation.CorsRegistry;
import org.springframework.web.servlet.config.annotation.WebMvcConfigurer;

@Configuration
public class WebConfig implements WebMvcConfigurer {{

    @Value("${{app.cors.allowed-origins}}")
    private String[] allowedOrigins;

    @Override
    public void addCorsMappings(CorsRegistry registry) {{
        registry.addMapping("/api/**")
                .allowedOrigins(allowedOrigins)
                .allowedMethods("GET", "POST", "PUT", "DELETE");
    }}
}}
"""

README = """# Student Course Management System

1. Create the database: `CREATE DATABASE student_course_db;`
2. Set your PostgreSQL password for this terminal session (PowerShell):
   `$env:DB_PASSWORD = "your-password"`
   Optional: DB_USER (default postgres), DB_HOST (localhost), DB_PORT (5432),
   DB_NAME (student_course_db), SERVER_PORT (8080).
3. Run: `mvn spring-boot:run`
4. Try it (PowerShell: use `curl.exe`, not `curl`):

```
curl.exe -X POST http://localhost:8080/api/students -H "Content-Type: application/json" -d "{\\"name\\":\\"Asha\\",\\"email\\":\\"asha@example.com\\"}"
curl.exe -X POST http://localhost:8080/api/courses -H "Content-Type: application/json" -d "{\\"title\\":\\"Java\\",\\"description\\":\\"Intro\\"}"
curl.exe -X POST "http://localhost:8080/api/enrollments?studentId=1&courseId=1"
curl.exe http://localhost:8080/api/enrollments
```
"""


# ----------------------------------------------------------------- helpers
def _write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def clean_java(raw: str, package: str) -> str:
    """Pull Java out of the model reply and fix what can be fixed in code."""
    m = re.search(r"```(?:java)?[ \t]*\r?\n(.*?)```", raw, re.S)
    code = m.group(1) if m else raw
    code = re.sub(r"^\s*```(?:java)?[ \t]*\r?\n", "", code)   # unclosed opening fence
    code = re.sub(r"\r?\n```\s*$", "", code).strip()

    code = code.replace("javax.persistence", "jakarta.persistence")
    code = code.replace("javax.validation", "jakarta.validation")

    if re.search(r"^\s*package\s+[\w.]+;", code, re.M):
        code = re.sub(r"^\s*package\s+[\w.]+;", f"package {package};", code, count=1, flags=re.M)
    else:
        code = f"package {package};\n\n{code}"
    return code + "\n"


def write_project() -> dict[str, str]:
    """Create the project skeleton and generate every Java file."""
    # generated/ is only a work area. A successful build is copied to backend/
    # (see publish below) and Git keeps the history, so no backup folder is needed.
    shutil.rmtree(PROJECT_DIR, ignore_errors=True)
    if PROJECT_DIR.exists():
        print(f"  Warning: could not fully clear {PROJECT_DIR} (is it open in another program?)")

    _write(PROJECT_DIR / "pom.xml", POM.replace("__SB_VERSION__", SPRING_BOOT_VERSION))
    _write(PROJECT_DIR / "src/main/resources/application.properties", APP_PROPERTIES)
    _write(PROJECT_DIR / "README.md", README)
    java_root = PROJECT_DIR / "src/main/java" / Path(*BASE_PACKAGE.split("."))
    _write(java_root / "StudentCourseApplication.java", MAIN_CLASS)
    _write(java_root / "config" / "WebConfig.java", WEB_CONFIG)

    written: dict[str, str] = {}
    for entity in ("Student", "Course", "Enrollment"):
        code = REPOSITORY.replace("__E__", entity)
        written[f"{entity}Repository"] = code
        _write(java_root / "repository" / f"{entity}Repository.java", code)
    print("  Repositories written from templates")

    for sub, name, req, related in FILES:
        print(f"  Writing {sub}/{name}.java")
        context = "\n\n".join(f"// {r}.java\n{written[r]}" for r in related if r in written)
        prompt = f"""{CONTRACT}

Write the complete file {name}.java.
Package: {BASE_PACKAGE}.{sub}
Requirements: {req}

Related files already written (import them from their packages if they are
in a different package):
{context or '(none)'}"""
        raw = llm.ask(prompt, temperature=0.1, system=CODE_SYSTEM,
                      num_ctx=6144, num_predict=1500)
        code = clean_java(raw, f"{BASE_PACKAGE}.{sub}")
        written[name] = code
        _write(java_root / sub / f"{name}.java", code)
    return written


# ------------------------------------------------------------------- maven
def run_cmd(cmd: list[str], cwd: Path, timeout: int) -> tuple[bool, str]:
    """Run a command (mvn, npm...) and return (success, combined output)."""
    try:
        p = subprocess.run(
            cmd, cwd=cwd, capture_output=True, text=True,
            encoding="utf-8", errors="replace", timeout=timeout,
            shell=(os.name == "nt"),
        )
    except subprocess.TimeoutExpired:
        return False, f"{Path(cmd[0]).stem} timed out after {timeout // 60} minutes"
    return p.returncode == 0, (p.stdout or "") + (p.stderr or "")


def run_maven(project_dir: Path) -> tuple[bool, str]:
    mvn = shutil.which("mvn")
    if not mvn:
        return False, "mvn was not found on PATH"
    return run_cmd([mvn, "-B", "-q", "compile"], project_dir, 900)


_DETAIL = re.compile(r"^(?:\[ERROR\])?\s+(symbol|location|required|found|reason):")
_ERR = re.compile(r"\[ERROR\]\s+(?P<file>.+?\.java):\[(?P<line>\d+),\d+\]\s*(?P<msg>.*)")


def parse_errors(log: str) -> dict[str, str]:
    """Group compiler errors by Java file name: {"StudentService.java": "..."}."""
    lines = log.splitlines()
    result: dict[str, list[str]] = {}
    for i, line in enumerate(lines):
        m = _ERR.search(line)
        if not m:
            continue
        fname = re.split(r"[\\/]", m.group("file"))[-1]
        block = [line.strip()]
        for nxt in lines[i + 1:i + 4]:                    # "symbol:" / "location:" lines
            if _DETAIL.match(nxt):
                block.append(re.sub(r"^\[ERROR\]\s*", "", nxt.strip()))
            else:
                break
        result.setdefault(fname, []).extend(block)
    return {f: "\n".join(dict.fromkeys(errs))[:2500] for f, errs in result.items()}


def summarize_errors(log: str, limit: int = 20) -> list[str]:
    """Short, unique one-line problems for the terminal (compile errors and failed tests)."""
    lines = log.splitlines()
    found: dict[str, None] = {}
    for i, line in enumerate(lines):
        m = _ERR.search(line)
        if m:
            fname = re.split(r"[\\/]", m.group("file"))[-1]
            detail = "".join(
                " | " + re.sub(r"^\[ERROR\]\s*", "", nxt.strip())
                for nxt in lines[i + 1:i + 3] if _DETAIL.match(nxt)
            )
            found[f"{fname}:{m.group('line')} {m.group('msg').strip()}{detail}"] = None
        elif line.startswith("[ERROR]") and "<<<" in line and re.search(r"\b\w+Test\.\w+", line):
            test = re.search(r"\b(\w+Test)\.(\w+)", line)
            reason = lines[i + 1].strip() if i + 1 < len(lines) else ""   # the exception line
            found[f"{test.group(1)}.{test.group(2)}  ->  {reason[:230]}"] = None
        elif line.startswith("[ERROR]") and re.search(r"\b\w+Test\.\w+(?::\d+)?\s", line):
            found[re.sub(r"^\[ERROR\]\s*", "", line.strip())] = None
        elif "Tests run:" in line and "Time elapsed" not in line and "Failures: 0, Errors: 0" not in line:
            found[re.sub(r"^\[ERROR\]\s*", "", line.strip())] = None
    return list(found)[:limit]


def _related_sources(project_dir: Path, errs: str, own_name: str) -> str:
    """Source of other project classes named in the errors (read-only context)."""
    root = project_dir / "src" / "main" / "java"
    out, seen = [], {own_name.removesuffix(".java")}
    for token in re.findall(r"\b([A-Z][A-Za-z0-9]+)\b", errs):
        if token in seen:
            continue
        seen.add(token)
        path = next(root.rglob(f"{token}.java"), None)
        if path is not None:
            out.append(f"// {token}.java\n{path.read_text(encoding='utf-8')}")
        if len(out) == 4:
            break
    return "\n\n".join(out)


def fix_files(project_dir: Path, log: str) -> list[str]:
    """Ask the LLM to repair each file the compiler complained about."""
    fixed = []
    for fname, errs in parse_errors(log).items():
        path = next((p for p in (project_dir / "src/main/java").rglob(fname)), None)
        if path is None:
            continue
        src = path.read_text(encoding="utf-8")
        pkg = re.search(r"^\s*package\s+([\w.]+);", src, re.M)
        package = pkg.group(1) if pkg else BASE_PACKAGE
        related = _related_sources(project_dir, errs, fname)
        print(f"  Fixing {fname}")
        prompt = f"""{CONTRACT}

This file does not compile.

FILE {fname}:
{src}

COMPILER ERRORS:
{errs}

OTHER PROJECT FILES NAMED IN THE ERRORS (read-only, do not change them):
{related or '(none)'}

If an error says a method or field does not exist on another class, change THIS file
so that it only uses methods and fields that really exist in that class above.
Return the complete corrected {fname}. Change only what is needed to fix the errors."""
        raw = llm.ask(prompt, temperature=0.1, system=CODE_SYSTEM,
                      num_ctx=6144, num_predict=1500)
        path.write_text(clean_java(raw, package), encoding="utf-8")
        fixed.append(fname)
    return fixed


# ----------------------------------------------------------------- publish
def _git_has_changes(path: Path) -> bool:
    """True if `path` has uncommitted changes in Git. False if Git is unavailable."""
    try:
        p = subprocess.run(
            ["git", "status", "--porcelain", "--", str(path)],
            cwd=path.parent, capture_output=True, text=True,
            encoding="utf-8", errors="replace", timeout=30,
        )
    except (OSError, subprocess.TimeoutExpired):
        return False
    return p.returncode == 0 and bool(p.stdout.strip())


def publish(
        src: Path,
        dest: Path,
        force: bool = False,
        dirs: tuple[str, ...] = ("src",),
        files: tuple[str, ...] = ("pom.xml", "README.md"),
) -> tuple[bool, str]:
    """Copy a built project from generated/ into its Git folder (backend/ or frontend/).

    Replaces the folders in `dirs` and the files in `files`. Anything else in the
    destination is left alone. Refuses to run if the destination has uncommitted
    changes, unless force=True.
    """
    label = dest.name
    if not (src / dirs[0]).exists():
        return False, f"Nothing to publish: {src / dirs[0]} not found."

    if not force and dest.exists() and _git_has_changes(dest):
        return False, (
            f"Not published: {label}/ has uncommitted changes that would be overwritten.\n"
            f"   Commit them first (git add {label}; git commit -m \"...\"), "
            "or run again with --force."
        )

    dest.mkdir(parents=True, exist_ok=True)
    for d in dirs:                                         # drop files the new version no longer has
        shutil.rmtree(dest / d, ignore_errors=True)
        if (src / d).exists():
            shutil.copytree(src / d, dest / d)
    for name in files:
        if (src / name).exists():
            shutil.copy2(src / name, dest / name)
    return True, f"Published to {dest}"