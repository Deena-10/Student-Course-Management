
"""Test-writer agent: writes JUnit 5 unit tests for the generated backend.

Tests run without a Spring context or database:
- Service tests use Mockito repository mocks.
- Controller tests use standalone MockMvc with mocked services.
- Failed tests are sent back to the LLM for test-only corrections.
"""

import re
import shutil
from pathlib import Path

import coder
import llm


MAX_TEST_FIX_ROUNDS = 2
BASE = coder.BASE_PACKAGE


# --------------------------------------------------------------------
# TEST CONTRACT
# --------------------------------------------------------------------

TEST_CONTRACT = f"""
TEST CONTRACT (every test file must follow these rules):

GENERAL:
- Use JUnit 5, Mockito and AssertJ only.
- Do not use Spring context or a real database.
- Never use @SpringBootTest, @WebMvcTest, @DataJpaTest or @MockBean.
- The test package must match the class being tested.
- Import entities from {BASE}.entity.
- Import repositories from {BASE}.repository.
- Import services from {BASE}.service.
- Read the actual source code before writing tests.
- Use actual method names and actual method signatures.
- Do not invent methods or fields.
- Each test must check one behaviour.

SERVICE TESTS:

- Use @ExtendWith(MockitoExtension.class).
- Import:
  org.junit.jupiter.api.extension.ExtendWith
  org.mockito.junit.jupiter.MockitoExtension
  org.mockito.Mock
  org.mockito.InjectMocks
- Declare repositories using @Mock.
- Declare the service using @InjectMocks.
- Do not use MockitoAnnotations.openMocks(this).
- Do not create duplicate mock initialization.
- Use @MockitoSettings(strictness = Strictness.LENIENT)
  only if necessary.
- If using @MockitoSettings, import BOTH:
  org.mockito.junit.jupiter.MockitoSettings
  org.mockito.quality.Strictness
- Always stub repository.save when its returned entity is needed:
  when(repository.save(any(X.class)))
      .thenAnswer(invocation -> invocation.getArgument(0)).
- A missing item is a ResponseStatusException.
- Check exceptions using:
  assertThatThrownBy(...)
      .isInstanceOf(ResponseStatusException.class)
      .hasMessageContaining("not found").
- Follow the actual service implementation for delete operations.
  Do not assume delete() or deleteById() without checking the source.

CONTROLLER TESTS:

- Use @ExtendWith(MockitoExtension.class).
- Use @Mock for the service.
- Use @InjectMocks for the controller.
- Initialize MockMvc in @BeforeEach:
  mockMvc = MockMvcBuilders.standaloneSetup(controller).build();
- Do not use MockitoAnnotations.openMocks(this).
- Import:
  org.springframework.test.web.servlet.MockMvc
  org.springframework.test.web.servlet.setup.MockMvcBuilders
  org.springframework.http.MediaType
  org.junit.jupiter.api.BeforeEach
  org.junit.jupiter.api.Test
  org.mockito.junit.jupiter.MockitoExtension
- If using JSON request bodies, import:
  com.fasterxml.jackson.databind.ObjectMapper
- Write JSON bodies using:
  new ObjectMapper().writeValueAsString(object)
- Use MediaType.APPLICATION_JSON for JSON requests.
- For JSON array size, use:
  .andExpect(jsonPath("$.length()").value(2))
- NEVER use:
  jsonPath("$").hasSize(2)
- Use static imports from:
  MockMvcRequestBuilders
  MockMvcResultMatchers

STRICT RULES:
- Use Strictness.LENIENT, never Mock.Strictness.LENIENT.
- Do not use unavailable libraries or methods.
- Do not change the application code.
- Return the complete Java test file, including package and imports.
"""


# --------------------------------------------------------------------
# TEST REQUIREMENTS
# --------------------------------------------------------------------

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
        f"2) GET {path}/1 returns status 200 and jsonPath $.{field} "
        f"equal to the value set on the mocked {entity}. "
        f"3) POST {path} with a JSON body returns status 201. "
        f"Use ObjectMapper to serialize the request body. "
        f"4) DELETE {path}/1 returns status 204."
    )


TEST_FILES = [

    (
        "service",
        "StudentServiceTest",
        _service_req("Student", "name and email"),
        [
            ("entity", "Student"),
            ("service", "StudentService"),
        ],
    ),

    (
        "service",
        "CourseServiceTest",
        _service_req("Course", "title and description"),
        [
            ("entity", "Course"),
            ("service", "CourseService"),
        ],
    ),

    (
        "service",
        "EnrollmentServiceTest",
        """
        Class EnrollmentServiceTest.

        Mock EnrollmentRepository, StudentRepository and CourseRepository.

        Write exactly these 4 tests:

        1) register loads the student and course, saves an Enrollment
           and returns it with both student and course set.

        2) register throws ResponseStatusException when the student is missing.

        3) register throws ResponseStatusException when the course is missing.

        4) findAll returns the list given by the repository.

        Use the actual method names and exception messages from the service.
        """,
        [
            ("entity", "Student"),
            ("entity", "Course"),
            ("entity", "Enrollment"),
            ("service", "EnrollmentService"),
        ],
    ),

    (
        "controller",
        "StudentControllerTest",
        _controller_req("Student", "/api/students", "name"),
        [
            ("entity", "Student"),
            ("service", "StudentService"),
            ("controller", "StudentController"),
        ],
    ),

    (
        "controller",
        "CourseControllerTest",
        _controller_req("Course", "/api/courses", "title"),
        [
            ("entity", "Course"),
            ("service", "CourseService"),
            ("controller", "CourseController"),
        ],
    ),

    (
        "controller",
        "EnrollmentControllerTest",
        """
        Class EnrollmentControllerTest.

        Write exactly these 2 tests:

        1) POST /api/enrollments?studentId=1&courseId=2 returns status 201.
           Mock service.register(1L, 2L) to return an Enrollment.

        2) GET /api/enrollments returns status 200 and a JSON array
           with the correct size.

        Use standalone MockMvc.
        """,
        [
            ("entity", "Student"),
            ("entity", "Course"),
            ("entity", "Enrollment"),
            ("service", "EnrollmentService"),
            ("controller", "EnrollmentController"),
        ],
    ),
]


# --------------------------------------------------------------------
# JAVA FILE HELPERS
# --------------------------------------------------------------------

def _java_root(project_dir: Path, kind: str) -> Path:
    return (
            project_dir
            / "src"
            / kind
            / "java"
            / Path(*BASE.split("."))
    )


def _read_main(project_dir: Path, sub: str, name: str) -> str:
    path = _java_root(project_dir, "main") / sub / f"{name}.java"

    if path.exists():
        return path.read_text(encoding="utf-8")

    return f"// {name}.java not found"


def _ask_test(prompt: str) -> str:
    return llm.ask(
        prompt,
        temperature=0.1,
        system=coder.CODE_SYSTEM,
        num_ctx=8192,
        num_predict=3000,
    )


# --------------------------------------------------------------------
# DETERMINISTIC TEST CODE NORMALIZATION
# --------------------------------------------------------------------

def _normalize_test_code(code: str) -> str:
    """
    Correct common LLM-generated mistakes before writing Java files.

    These are deterministic fixes, not additional LLM requests.
    """

    # Fix invalid JSON array size matcher.
    code = re.sub(
        r'jsonPath\(\s*"\$"\s*\)\.hasSize\(\s*(\d+)\s*\)',
        r'jsonPath("$.length()").value(\1)',
        code,
    )

    # Fix incorrect Strictness reference.
    code = code.replace(
        "Mock.Strictness.LENIENT",
        "Strictness.LENIENT",
    )

    # MockitoExtension already initializes @Mock and @InjectMocks.
    code = re.sub(
        r"^\s*MockitoAnnotations\.openMocks\(this\);\s*\n?",
        "",
        code,
        flags=re.MULTILINE,
    )

    # Remove obsolete import.
    code = re.sub(
        r"^import org\.mockito\.MockitoAnnotations;\s*\n?",
        "",
        code,
        flags=re.MULTILINE,
    )

    # Add missing imports based on actual code usage.
    required_imports = []

    import_rules = [
        (
            r"@ExtendWith\s*\(\s*MockitoExtension\.class",
            "org.junit.jupiter.api.extension.ExtendWith",
        ),
        (
            r"@ExtendWith\s*\(\s*MockitoExtension\.class",
            "org.mockito.junit.jupiter.MockitoExtension",
        ),
        (
            r"@MockitoSettings",
            "org.mockito.junit.jupiter.MockitoSettings",
        ),
        (
            r"@MockitoSettings",
            "org.mockito.quality.Strictness",
        ),
        (
            r"@Mock\b",
            "org.mockito.Mock",
        ),
        (
            r"@InjectMocks\b",
            "org.mockito.InjectMocks",
        ),
        (
            r"\bnew ObjectMapper\s*\(",
            "com.fasterxml.jackson.databind.ObjectMapper",
        ),
        (
            r"@BeforeEach\b",
            "org.junit.jupiter.api.BeforeEach",
        ),
        (
            r"@Test\b",
            "org.junit.jupiter.api.Test",
        ),
    ]

    for pattern, import_name in import_rules:
        if re.search(pattern, code):
            required_imports.append(import_name)

    # Insert only imports that are not already present.
    missing_imports = []

    for import_name in required_imports:
        import_line = f"import {import_name};"

        if import_line not in code:
            missing_imports.append(import_line)

    if missing_imports:
        package_match = re.search(
            r"(?m)^package\s+[\w.]+\s*;",
            code,
        )

        if package_match:
            position = package_match.end()

            code = (
                    code[:position]
                    + "\n\n"
                    + "\n".join(missing_imports)
                    + code[position:]
            )

    return code


def _generate_test(prompt: str, package: str) -> str:
    code = _ask_test(prompt)

    code = coder.clean_java(code, package)

    code = _normalize_test_code(code)

    return code


# --------------------------------------------------------------------
# WRITE TESTS
# --------------------------------------------------------------------

def write_tests(project_dir: Path) -> None:
    """
    Generate every test file into src/test/java.

    Existing src/test files are replaced.
    """

    test_root = _java_root(project_dir, "test")

    # Remove previously generated tests.
    shutil.rmtree(
        project_dir / "src" / "test",
        ignore_errors=True,
        )

    for sub, name, req, context_files in TEST_FILES:

        print(f"  Writing test {sub}/{name}.java")

        context = "\n\n".join(
            f"// {class_name}.java\n"
            f"{_read_main(project_dir, sub_package, class_name)}"
            for sub_package, class_name in context_files
        )

        prompt = f"""
{TEST_CONTRACT}

Write the complete Java file: {name}.java

Package:
{BASE}.{sub}

Requirements:
{req}

IMPORTANT:

Read the following application source code carefully.

Use its actual:
- Constructors
- Method names
- Parameters
- Return types
- Exception messages
- Repository methods
- Entity fields

Do not guess any method names.

Do not change application code.

APPLICATION SOURCE CODE:

{context}

Return ONLY the complete Java test file.
"""

        code = _generate_test(
            prompt,
            f"{BASE}.{sub}",
        )

        coder._write(
            test_root / sub / f"{name}.java",
            code,
            )


# --------------------------------------------------------------------
# MAVEN
# --------------------------------------------------------------------

def run_tests(project_dir: Path) -> tuple[bool, str]:

    mvn = shutil.which("mvn")

    if not mvn:
        return False, "mvn was not found on PATH"

    return coder.run_cmd(
        [mvn, "-B", "-q", "test"],
        project_dir,
        900,
    )


# --------------------------------------------------------------------
# FAILURE PARSING
# --------------------------------------------------------------------

def parse_failures(
        log: str,
        project_dir: Path | None = None,
) -> dict[str, str]:

    found: dict[str, list[str]] = {}

    # Test compilation errors.
    for fname, errs in coder.parse_errors(log).items():

        if fname.endswith("Test.java"):
            found.setdefault(fname, []).append(errs)

    # Surefire test failures.
    for line in log.splitlines():

        if not line.startswith("[ERROR]"):
            continue

        for cls in set(re.findall(r"\b(\w+Test)\b", line)):

            found.setdefault(
                f"{cls}.java",
                [],
            ).append(line.strip())

    result = {}

    for fname, lines in found.items():

        if project_dir is not None:

            if not any(
                    (project_dir / "src" / "test").rglob(fname)
            ):
                continue

        result[fname] = "\n".join(
            dict.fromkeys(
                "\n".join(lines).splitlines()
            )
        )

    return result


# --------------------------------------------------------------------
# SUREFIRE REPORT
# --------------------------------------------------------------------

def _surefire_excerpt(
        project_dir: Path,
        test_name: str,
) -> str:

    reports = (
            project_dir
            / "target"
            / "surefire-reports"
    )

    for rpt in reports.glob(f"*{test_name}.txt"):

        return "\n".join(
            rpt.read_text(
                encoding="utf-8",
                errors="replace",
            ).splitlines()[:30]
        )

    return ""


# --------------------------------------------------------------------
# TEST FIXER
# --------------------------------------------------------------------

def fix_tests(
        project_dir: Path,
        log: str,
) -> list[str]:

    fixed = []

    failures = parse_failures(
        log,
        project_dir,
    )

    for fname, errs in failures.items():

        path = next(
            (project_dir / "src" / "test").rglob(fname),
            None,
        )

        if path is None:
            continue

        test_name = fname.removesuffix(".java")
        under_test = test_name.removesuffix("Test")
        sub = path.parent.name

        report = _surefire_excerpt(
            project_dir,
            test_name,
        )

        print(f"  Fixing {fname}")

        prompt = f"""
{TEST_CONTRACT}

The following generated TEST file failed.

Your task:
Fix ONLY the test file.

STRICT RULES:

1. Never modify the application code.
2. Never modify entities, repositories, services or controllers.
3. Read the actual class under test.
4. Match actual method names and return types.
5. Fix missing imports.
6. Fix incorrect Mockito usage.
7. Fix incorrect MockMvc matchers.
8. Fix incorrect test expectations.
9. Do not remove required test cases.
10. Return the complete corrected Java file.

TEST FILE:

{path.read_text(encoding="utf-8")}

CLASS UNDER TEST ({under_test}.java):

{_read_main(project_dir, sub, under_test)}

ERRORS:

{errs}

SUREFIRE REPORT:

{report if report else "No Surefire report available."}

Return ONLY the complete corrected {fname}.
"""

        code = _generate_test(
            prompt,
            f"{BASE}.{sub}",
        )

        path.write_text(
            code,
            encoding="utf-8",
        )

        fixed.append(fname)

    return fixed
