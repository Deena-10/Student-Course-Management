"""Test-writer agent: writes JUnit 5 unit tests for the generated backend.

The tests need no Spring context and no database, so they are fast and stable:
- service tests use Mockito mocks of the repositories
- controller tests use MockMvc in "standalone" mode with a mocked service

`mvn test` runs them. Failures go back to the LLM, which fixes the TEST
(never the code under test).
"""
import re
import shutil
from pathlib import Path

import coder
import llm

MAX_TEST_FIX_ROUNDS = 2
BASE = coder.BASE_PACKAGE

TEST_CONTRACT = f"""TEST CONTRACT (every test file must follow it exactly):
- JUnit 5 (org.junit.jupiter.api.Test), Mockito and AssertJ are available. Use no other
  library. No Spring context and no database: never use @SpringBootTest, @WebMvcTest,
  @DataJpaTest or @MockBean.
- The package of a test is the same as the class it tests. Import entities from
  {BASE}.entity, repositories from {BASE}.repository and services from {BASE}.service.
- Entities have a public no-argument constructor and setters for every field (setId, ...).
- Service tests: annotate the class with @ExtendWith(MockitoExtension.class) and
  @MockitoSettings(strictness = Strictness.LENIENT)
  (org.mockito.junit.jupiter.MockitoSettings, org.mockito.quality.Strictness).
  Declare the repositories with @Mock and the service with @InjectMocks.
  A mocked repository.save returns null unless stubbed, so stub it with
  when(repository.save(any(X.class))).thenAnswer(invocation -> invocation.getArgument(0)).
  A missing item is a ResponseStatusException (org.springframework.web.server.ResponseStatusException);
  check it with assertThatThrownBy(...).isInstanceOf(ResponseStatusException.class).
- Controller tests: service = Mockito.mock(XService.class) and
  mockMvc = MockMvcBuilders.standaloneSetup(new XController(service)).build()
  inside a @BeforeEach method. Write JSON bodies with a new ObjectMapper().writeValueAsString(...)
  and send them with .contentType(MediaType.APPLICATION_JSON). Use static imports from
  MockMvcRequestBuilders and MockMvcResultMatchers (status(), jsonPath()).
- Each test method has @Test, a short descriptive name and checks one behaviour."""


def _service_req(entity: str, fields: str) -> str:
    low = entity.lower()
    return (
        f"Class {entity}ServiceTest. Write exactly these 6 tests: "
        f"1) findAll returns the list given by the repository. "
        f"2) findById returns the {low} when the repository has it. "
        f"3) findById throws ResponseStatusException when the repository returns empty. "
        f"4) create saves through the repository and returns the saved {low}. "
        f"5) update copies {fields} onto the existing {low} and returns it. "
        f"6) delete calls repository.delete with the existing {low}."
    )


def _controller_req(entity: str, path: str, field: str) -> str:
    return (
        f"Class {entity}ControllerTest. Write exactly these 4 tests: "
        f"1) GET {path} returns status 200 and a JSON array with the right size. "
        f"2) GET {path}/1 returns status 200 and jsonPath $.{field} equal to the value set on "
        f"the mocked {entity}. 3) POST {path} with a JSON body returns status 201. "
        f"4) DELETE {path}/1 returns status 204."
    )


# (sub-package, test class, requirements, main classes shown as context: (sub-package, name))
TEST_FILES = [
    ("service", "StudentServiceTest", _service_req("Student", "name and email"),
     [("entity", "Student"), ("service", "StudentService")]),
    ("service", "CourseServiceTest", _service_req("Course", "title and description"),
     [("entity", "Course"), ("service", "CourseService")]),
    ("service", "EnrollmentServiceTest",
     "Class EnrollmentServiceTest. Mock EnrollmentRepository, StudentRepository and "
     "CourseRepository. Write exactly these 4 tests: "
     "1) register loads the student and the course, saves an Enrollment and returns it with "
     "both set. 2) register throws ResponseStatusException when the student is missing. "
     "3) register throws ResponseStatusException when the course is missing. "
     "4) findAll returns the list given by the repository.",
     [("entity", "Student"), ("entity", "Course"), ("entity", "Enrollment"),
      ("service", "EnrollmentService")]),
    ("controller", "StudentControllerTest", _controller_req("Student", "/api/students", "name"),
     [("entity", "Student"), ("service", "StudentService"), ("controller", "StudentController")]),
    ("controller", "CourseControllerTest", _controller_req("Course", "/api/courses", "title"),
     [("entity", "Course"), ("service", "CourseService"), ("controller", "CourseController")]),
    ("controller", "EnrollmentControllerTest",
     "Class EnrollmentControllerTest. Write exactly these 2 tests: "
     "1) POST /api/enrollments?studentId=1&courseId=2 returns status 201 (the mocked "
     "service.register(1L, 2L) returns an Enrollment). "
     "2) GET /api/enrollments returns status 200 and a JSON array with the right size.",
     [("entity", "Student"), ("entity", "Course"), ("entity", "Enrollment"),
      ("service", "EnrollmentService"), ("controller", "EnrollmentController")]),
]


# -------------------------------------------------------------------- helpers
def _java_root(project_dir: Path, kind: str) -> Path:
    return project_dir / "src" / kind / "java" / Path(*BASE.split("."))


def _read_main(project_dir: Path, sub: str, name: str) -> str:
    path = _java_root(project_dir, "main") / sub / f"{name}.java"
    return path.read_text(encoding="utf-8") if path.exists() else f"// {name}.java not found"


def _ask_test(prompt: str) -> str:
    return llm.ask(prompt, temperature=0.1, system=coder.CODE_SYSTEM,
                   num_ctx=8192, num_predict=1800)


def write_tests(project_dir: Path) -> None:
    """Generate every test file into src/test/java (existing tests are replaced)."""
    test_root = _java_root(project_dir, "test")
    shutil.rmtree(project_dir / "src" / "test", ignore_errors=True)

    for sub, name, req, context_files in TEST_FILES:
        print(f"  Writing test {sub}/{name}.java")
        context = "\n\n".join(
            f"// {c}.java\n{_read_main(project_dir, s, c)}" for s, c in context_files
        )
        prompt = f"""{TEST_CONTRACT}

Write the complete file {name}.java.
Package: {BASE}.{sub}
Requirements: {req}

The code under test (read it so the tests match the real method names and types):
{context}"""
        code = coder.clean_java(_ask_test(prompt), f"{BASE}.{sub}")
        coder._write(test_root / sub / f"{name}.java", code)


# ---------------------------------------------------------------------- maven
def run_tests(project_dir: Path) -> tuple[bool, str]:
    mvn = shutil.which("mvn")
    if not mvn:
        return False, "mvn was not found on PATH"
    return coder.run_cmd([mvn, "-B", "-q", "test"], project_dir, 900)


def parse_failures(log: str, project_dir: Path | None = None) -> dict[str, str]:
    """Map failing TEST file names to the error lines about them.

    Handles compile errors in a test file and Surefire failure lines such as
    `[ERROR]   StudentServiceTest.findAll:42 expected ...`.
    """
    found: dict[str, list[str]] = {}

    for fname, errs in coder.parse_errors(log).items():          # test compile errors
        if fname.endswith("Test.java"):
            found.setdefault(fname, []).append(errs)

    for line in log.splitlines():                                  # Surefire failures
        if not line.startswith("[ERROR]"):
            continue
        for cls in set(re.findall(r"\b(\w+Test)\b", line)):
            found.setdefault(f"{cls}.java", []).append(line.strip())

    result = {}
    for fname, lines in found.items():
        if project_dir is not None and not any(
                (project_dir / "src" / "test").rglob(fname)
        ):
            continue
        result[fname] = "\n".join(dict.fromkeys("\n".join(lines).splitlines()))
    return result


def _surefire_excerpt(project_dir: Path, test_name: str) -> str:
    """First lines of the Surefire report for one test class (stack trace + message)."""
    for rpt in (project_dir / "target" / "surefire-reports").glob(f"*{test_name}.txt"):
        return "\n".join(rpt.read_text(encoding="utf-8", errors="replace").splitlines()[:25])
    return ""


def fix_tests(project_dir: Path, log: str) -> list[str]:
    fixed = []
    for fname, errs in parse_failures(log, project_dir).items():
        path = next((project_dir / "src" / "test").rglob(fname), None)
        if path is None:
            continue
        test_name = fname.removesuffix(".java")
        under_test = test_name.removesuffix("Test")
        sub = path.parent.name
        report = _surefire_excerpt(project_dir, test_name)
        print(f"  Fixing {fname}")
        prompt = f"""{TEST_CONTRACT}

This test file fails. Fix the TEST so it matches how the class under test really behaves.
Do not change the class under test.

TEST FILE {fname}:
{path.read_text(encoding="utf-8")}

CLASS UNDER TEST ({under_test}.java):
{_read_main(project_dir, sub, under_test)}

ERRORS:
{errs}
{('SUREFIRE REPORT:' + chr(10) + report) if report else ''}

Return the complete corrected {fname}."""
        code = coder.clean_java(_ask_test(prompt), f"{BASE}.{sub}")
        path.write_text(code, encoding="utf-8")
        fixed.append(fname)
    return fixed