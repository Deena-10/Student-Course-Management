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

TEST_CONTRACT = f"""
TEST CONTRACT (every test file must follow these rules):

GENERAL:
- Use JUnit 5, Mockito and AssertJ only.
- Do not use Spring context or a real database.
- Never use @SpringBootTest, @WebMvcTest, @DataJpaTest or @MockBean.
- The test package must match the class being tested.
- Read the actual source code before writing tests.
- Use actual method names and actual method signatures. Do not invent methods or fields.
- Each test must check one behaviour.
- Imports are checked and completed for you, but still write them.

SERVICE TESTS:
- Use @ExtendWith(MockitoExtension.class).
- Declare repositories using @Mock and the service using @InjectMocks.
- Do not use MockitoAnnotations.openMocks(this).
- Use @MockitoSettings(strictness = Strictness.LENIENT) only if necessary.
- Always stub repository.save when its returned entity is needed:
  when(repository.save(any(X.class))).thenAnswer(invocation -> invocation.getArgument(0)).
- A missing item is a ResponseStatusException. Check it with:
  assertThatThrownBy(...).isInstanceOf(ResponseStatusException.class).hasMessageContaining("not found").
- Follow the actual service implementation for delete operations.
  Do not assume delete() or deleteById() without checking the source.

CONTROLLER TESTS:
- Use @ExtendWith(MockitoExtension.class), @Mock for the service, @InjectMocks for the controller.
- Initialize MockMvc in @BeforeEach: mockMvc = MockMvcBuilders.standaloneSetup(controller).build();
- Write JSON bodies using new ObjectMapper().writeValueAsString(object) with MediaType.APPLICATION_JSON.
- For JSON array size use: .andExpect(jsonPath("$.length()").value(2)). NEVER use jsonPath("$").hasSize(2).
- Use static imports from MockMvcRequestBuilders and MockMvcResultMatchers.

STRICT RULES:
- Use Strictness.LENIENT, never Mock.Strictness.LENIENT.
- Do not use unavailable libraries or methods. Do not change the application code.
- Return the complete Java test file, including package and imports.
"""


def _service_req(entity: str, fields: str) -> str:
    low = entity.lower()
    return (
        f"Class {entity}ServiceTest. Write exactly these 6 tests: "
        f"1) findAll returns the list given by the repository. "
        f"2) findById returns the {low} when the repository has it. "
        f"3) findById throws ResponseStatusException when the repository returns empty. "
        f"4) create saves through the repository and returns the saved {low}. "
        f"5) update copies {fields} onto the existing {low} and returns it. "
        f"6) delete calls the repository deletion method used by the actual service "
        f"implementation. Check the actual source code before writing this test."
    )


def _controller_req(entity: str, path: str, field: str) -> str:
    return (
        f"Class {entity}ControllerTest. Write exactly these 4 tests: "
        f"1) GET {path} returns status 200 and a JSON array with the right size. "
        f"Use jsonPath(\"$.length()\").value(expectedSize). "
        f"2) GET {path}/1 returns status 200 and jsonPath $.{field} equal to the value set on "
        f"the mocked {entity}. 3) POST {path} with a JSON body returns status 201 "
        f"(serialize the body with ObjectMapper). "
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
# ------------------------------------------------------------- import fixer
# Small models forget imports (a very common cause of "cannot find symbol").
# Plain code adds them, based on the names the test really uses.
_CLASS_IMPORTS = {
    **{e: f"{BASE}.entity.{e}" for e in ("Student", "Course", "Enrollment")},
    **{f"{e}Repository": f"{BASE}.repository.{e}Repository" for e in ("Student", "Course", "Enrollment")},
    **{f"{e}Service": f"{BASE}.service.{e}Service" for e in ("Student", "Course", "Enrollment")},
    "ResponseStatusException": "org.springframework.web.server.ResponseStatusException",
    "HttpStatus": "org.springframework.http.HttpStatus",
    "MediaType": "org.springframework.http.MediaType",
    "MockMvc": "org.springframework.test.web.servlet.MockMvc",
    "MockMvcBuilders": "org.springframework.test.web.servlet.setup.MockMvcBuilders",
    "ObjectMapper": "com.fasterxml.jackson.databind.ObjectMapper",
    "ArgumentCaptor": "org.mockito.ArgumentCaptor",
    "Optional": "java.util.Optional",
    "List": "java.util.List",
    "ArrayList": "java.util.ArrayList",
    "Arrays": "java.util.Arrays",
    "Mock": "org.mockito.Mock",
    "InjectMocks": "org.mockito.InjectMocks",
    "ExtendWith": "org.junit.jupiter.api.extension.ExtendWith",
    "MockitoExtension": "org.mockito.junit.jupiter.MockitoExtension",
    "MockitoSettings": "org.mockito.junit.jupiter.MockitoSettings",
    "Strictness": "org.mockito.quality.Strictness",
    "BeforeEach": "org.junit.jupiter.api.BeforeEach",
    "Test": "org.junit.jupiter.api.Test",
}
_STATIC_IMPORTS = {
    **dict.fromkeys(("when", "verify", "times", "never", "mock", "doReturn", "doThrow", "doNothing"),
                    "org.mockito.Mockito"),
    **dict.fromkeys(("any", "eq", "anyLong", "anyString"), "org.mockito.ArgumentMatchers"),
    **dict.fromkeys(("assertThat", "assertThatThrownBy"), "org.assertj.core.api.Assertions"),
    **dict.fromkeys(("get", "post", "put", "delete"),
                    "org.springframework.test.web.servlet.request.MockMvcRequestBuilders"),
    **dict.fromkeys(("status", "jsonPath", "content"),
                    "org.springframework.test.web.servlet.result.MockMvcResultMatchers"),
}


def _add_missing_imports(code: str) -> str:
    """Add every import the code needs but does not have."""
    m = re.search(r"(?m)^package\s+[\w.]+\s*;", code)
    if not m:
        return code
    body = code[m.end():]
    wanted: list[str] = []

    for name, fqcn in _CLASS_IMPORTS.items():
        if not re.search(rf"(?<![\w.]){name}\b", body):
            continue
        if re.search(rf"\b(?:class|interface|enum)\s+{name}\b", body):
            continue                                   # the test declares this name itself
        if re.search(rf"(?m)^import\s+(?:static\s+)?[\w.]+\.{name}\s*;", body):
            continue                                   # already imported
        wanted.append(f"import {fqcn};")

    for name, owner in _STATIC_IMPORTS.items():
        if not re.search(rf"(?<![\w.]){name}\s*\(", body):
            continue
        if re.search(rf"(?m)^import\s+static\s+{re.escape(owner)}\.(?:{name}|\*)\s*;", body):
            continue
        wanted.append(f"import static {owner}.{name};")

    if not wanted:
        return code
    return code[:m.end()] + "\n\n" + "\n".join(wanted) + code[m.end():]


def _java_root(project_dir: Path, kind: str) -> Path:
    return project_dir / "src" / kind / "java" / Path(*BASE.split("."))


def _read_main(project_dir: Path, sub: str, name: str) -> str:
    path = _java_root(project_dir, "main") / sub / f"{name}.java"
    return path.read_text(encoding="utf-8") if path.exists() else f"// {name}.java not found"


def _ask_test(prompt: str) -> str:
    return llm.ask(prompt, temperature=0.1, system=coder.CODE_SYSTEM,
                   num_ctx=8192, num_predict=3000)


def _normalize_test_code(code: str) -> str:
    """Fix common model mistakes with plain code (no extra LLM request)."""
    code = re.sub(r'jsonPath\(\s*"\$"\s*\)\.hasSize\(\s*(\d+)\s*\)',
                  r'jsonPath("$.length()").value(\1)', code)
    code = code.replace("Mock.Strictness.LENIENT", "Strictness.LENIENT")
    # The extension creates the mocks, so drop a plain `MockitoAnnotations.openMocks(this);`
    # statement (also when it sits inside braces). Assignments like `x = openMocks(this)`
    # are left alone, and the import is only removed when nothing uses it any more.
    code = re.sub(r"(^|[;{}]\s*)MockitoAnnotations\.openMocks\(this\)\s*;", r"\1", code,
                  flags=re.MULTILINE)
    if "MockitoAnnotations." not in code:
        code = re.sub(r"^import org\.mockito\.MockitoAnnotations;\s*\n?", "", code, flags=re.MULTILINE)
    code = _ensure_mockito_setup(code)
    return _add_missing_imports(code)


def _ensure_mockito_setup(code: str) -> str:
    """Make sure @Mock fields are really created and unused stubs do not fail tests.

    We remove MockitoAnnotations.openMocks above, so the class MUST have
    @ExtendWith(MockitoExtension.class). Lenient mode stops "unnecessary stubbing"
    and "argument mismatch" errors that small models trigger by accident.
    """
    if not re.search(r"@Mock\b|@InjectMocks\b", code):
        return code
    extra = []
    if "MockitoExtension.class" not in code:
        extra.append("@ExtendWith(MockitoExtension.class)")
    if "@MockitoSettings" not in code:
        extra.append("@MockitoSettings(strictness = Strictness.LENIENT)")
    if not extra:
        return code
    return re.sub(
        r"(?m)^([ \t]*)((?:public\s+)?(?:final\s+)?class\s+\w+)",
        lambda m: "".join(f"{m.group(1)}{a}\n" for a in extra) + m.group(1) + m.group(2),
        code, count=1,
    )


def _generate_test(prompt: str, package: str) -> str:
    return _normalize_test_code(coder.clean_java(_ask_test(prompt), package))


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

Read the code under test carefully. Use its real constructors, method names,
parameters, return types, exception messages and repository methods. Do not guess.

APPLICATION SOURCE CODE:
{context}

Return ONLY the complete Java test file."""
        code = _generate_test(prompt, f"{BASE}.{sub}")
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

    lines = log.splitlines()
    for i, line in enumerate(lines):                               # Surefire failures
        if not line.startswith("[ERROR]"):
            continue
        for cls in set(re.findall(r"\b(\w+Test)\b", line)):
            entry = [line.strip()]
            if "<<<" in line:                                      # add exception + where in the test
                entry += [x.strip() for x in lines[i + 1:i + 6]
                          if x.strip() and (not x.lstrip().startswith("at ") or f"{cls}.java" in x)]
            found.setdefault(f"{cls}.java", []).append("\n".join(entry))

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
        code = _generate_test(prompt, f"{BASE}.{sub}")
        path.write_text(code, encoding="utf-8")
        fixed.append(fname)
    return fixed