"""Frontend agent: builds a React + TypeScript (Vite) app for the REST API.

- Plumbing (package.json, tsconfig, Vite config, types.ts, api.ts, CSS) comes
  from templates, because a wrong type or URL there breaks every page.
- The four UI files (3 pages + App.tsx) are written by the local LLM against
  the exact types and API client shown to it.
- `npm run build` (tsc + vite) is the check; type errors go back to the LLM.
"""
import re
import shutil
from pathlib import Path

import coder
import llm

FRONT_PROJECT_DIR = coder.ROOT / "generated" / "student-course-frontend"
FRONTEND_DIR = coder.ROOT / "frontend"
PUBLISH_FILES = ("package.json", "package-lock.json", "index.html",
                 "vite.config.ts", "tsconfig.json", "README.md")
MAX_FRONT_FIX_ROUNDS = 2

FRONT_SYSTEM = (
    "You are a senior React and TypeScript developer. Output ONLY the complete "
    "source of the one requested file inside a single ```tsx code block. "
    "No explanations."
)

# ------------------------------------------------------------------ templates
PACKAGE_JSON = """{
  "name": "student-course-frontend",
  "private": true,
  "version": "0.0.0",
  "type": "module",
  "scripts": {
    "dev": "vite",
    "build": "tsc && vite build",
    "preview": "vite preview"
  },
  "dependencies": {
    "react": "^18.3.1",
    "react-dom": "^18.3.1"
  },
  "devDependencies": {
    "@types/react": "^18.3.12",
    "@types/react-dom": "^18.3.1",
    "@vitejs/plugin-react": "^4.3.4",
    "typescript": "^5.6.3",
    "vite": "^6.0.0"
  }
}
"""

TSCONFIG = """{
  "compilerOptions": {
    "target": "ES2020",
    "useDefineForClassFields": true,
    "lib": ["ES2020", "DOM", "DOM.Iterable"],
    "module": "ESNext",
    "skipLibCheck": true,
    "moduleResolution": "bundler",
    "esModuleInterop": true,
    "resolveJsonModule": true,
    "isolatedModules": true,
    "noEmit": true,
    "jsx": "react-jsx",
    "strict": true,
    "useUnknownInCatchVariables": false
  },
  "include": ["src"]
}
"""

VITE_CONFIG = """import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

export default defineConfig({
  plugins: [react()],
  server: { port: 5173 },
});
"""

INDEX_HTML = """<!doctype html>
<html lang="en">
  <head>
    <meta charset="UTF-8" />
    <meta name="viewport" content="width=device-width, initial-scale=1.0" />
    <title>Student Course Management</title>
  </head>
  <body>
    <div id="root"></div>
    <script type="module" src="/src/main.tsx"></script>
  </body>
</html>
"""

MAIN_TSX = """import React from "react";
import ReactDOM from "react-dom/client";
import App from "./App";
import "./index.css";

ReactDOM.createRoot(document.getElementById("root")!).render(
  <React.StrictMode>
    <App />
  </React.StrictMode>
);
"""

VITE_ENV = '/// <reference types="vite/client" />\n'

TYPES_TS = """export interface Student {
  id: number;
  name: string;
  email: string;
}

export interface Course {
  id: number;
  title: string;
  description: string;
}

export interface Enrollment {
  id: number;
  student: Student;
  course: Course;
}
"""

API_TS = """import type { Student, Course, Enrollment } from "./types";

const BASE_URL: string = import.meta.env.VITE_API_URL ?? "http://localhost:8080";

async function request<T>(path: string, options?: RequestInit): Promise<T> {
  const res = await fetch(`${BASE_URL}${path}`, {
    headers: { "Content-Type": "application/json" },
    ...options,
  });
  if (!res.ok) {
    throw new Error(`Request failed (${res.status})`);
  }
  if (res.status === 204) {
    return undefined as T;
  }
  return (await res.json()) as T;
}

export const api = {
  listStudents: () => request<Student[]>("/api/students"),
  createStudent: (data: Omit<Student, "id">) =>
    request<Student>("/api/students", { method: "POST", body: JSON.stringify(data) }),
  updateStudent: (id: number, data: Omit<Student, "id">) =>
    request<Student>(`/api/students/${id}`, { method: "PUT", body: JSON.stringify(data) }),
  deleteStudent: (id: number) =>
    request<void>(`/api/students/${id}`, { method: "DELETE" }),

  listCourses: () => request<Course[]>("/api/courses"),
  createCourse: (data: Omit<Course, "id">) =>
    request<Course>("/api/courses", { method: "POST", body: JSON.stringify(data) }),
  updateCourse: (id: number, data: Omit<Course, "id">) =>
    request<Course>(`/api/courses/${id}`, { method: "PUT", body: JSON.stringify(data) }),
  deleteCourse: (id: number) =>
    request<void>(`/api/courses/${id}`, { method: "DELETE" }),

  listEnrollments: () => request<Enrollment[]>("/api/enrollments"),
  enroll: (studentId: number, courseId: number) =>
    request<Enrollment>(
      `/api/enrollments?studentId=${studentId}&courseId=${courseId}`,
      { method: "POST" }
    ),
};
"""

INDEX_CSS = """:root {
  --bg: #f4f6fb;
  --card: #ffffff;
  --text: #1f2937;
  --muted: #6b7280;
  --primary: #2563eb;
  --danger: #dc2626;
  --border: #e5e7eb;
}

* { box-sizing: border-box; }

body {
  margin: 0;
  font-family: system-ui, -apple-system, "Segoe UI", Roboto, sans-serif;
  background: var(--bg);
  color: var(--text);
}

h1 { text-align: center; margin: 24px 0 8px; }

.container { max-width: 880px; margin: 0 auto; padding: 16px; }

.nav { display: flex; justify-content: center; gap: 8px; margin-bottom: 16px; }

.tab {
  padding: 8px 18px;
  border: 1px solid var(--border);
  border-radius: 999px;
  background: var(--card);
  color: var(--text);
  cursor: pointer;
  font-size: 14px;
}
.tab.active { background: var(--primary); border-color: var(--primary); color: #fff; }

.card {
  background: var(--card);
  border: 1px solid var(--border);
  border-radius: 12px;
  padding: 16px;
  margin-bottom: 16px;
}

.form-row { display: flex; flex-wrap: wrap; gap: 8px; align-items: center; }

input, select {
  padding: 8px 10px;
  border: 1px solid var(--border);
  border-radius: 8px;
  font-size: 14px;
  min-width: 160px;
}

.btn {
  padding: 8px 14px;
  border: none;
  border-radius: 8px;
  background: var(--primary);
  color: #fff;
  cursor: pointer;
  font-size: 14px;
}
.btn:disabled { opacity: 0.5; cursor: not-allowed; }
.btn-danger { background: var(--danger); }

.error {
  background: #fef2f2;
  color: var(--danger);
  border: 1px solid #fecaca;
  border-radius: 8px;
  padding: 8px 12px;
  margin-bottom: 12px;
}

table { width: 100%; border-collapse: collapse; }
th, td { text-align: left; padding: 10px 8px; border-bottom: 1px solid var(--border); }
th { color: var(--muted); font-weight: 600; font-size: 13px; }
td .btn { margin-right: 6px; }
"""

README_FRONT = """# Student Course Management - Frontend

React + TypeScript + Vite app for the Student Course Management API.

```
npm install
npm run dev      # http://localhost:5173
npm run build    # type-check and production build
```

The API address defaults to `http://localhost:8080`. Override it with the
`VITE_API_URL` environment variable. Start the backend first.
"""

# --------------------------------------------------------------- LLM contract
FRONT_CONTRACT = f"""FRONTEND CONTRACT (every file must follow it exactly):
- React 18 function components with hooks, TypeScript strict mode, Vite.
  Do not install or import any library except "react" and the project files.
- Do NOT write any import lines. React hooks, the types (Student, Course, Enrollment),
  the `api` client and the page components are imported for you automatically.
- Use ONLY the functions that exist in api.ts below.
- Use only these CSS class names (they are defined in index.css): container, nav,
  tab, active, card, form-row, btn, btn-danger, error. Plain table, th, td, input
  and select elements are already styled.
- When catching an error show: err instanceof Error ? err.message : "Something went wrong".

src/types.ts:
{TYPES_TS}
src/api.ts:
{API_TS}"""


def _crud_page(entity: str, plural: str, fields: list[str]) -> str:
    states = ", ".join(f"{f} (string)" for f in fields)
    cols = ", ".join(["id"] + fields)
    return (
        f"Default-exported function component {entity}sPage. State: {plural} "
        f"({entity}[]), {states}, editingId (number | null), error (string). "
        f"Load the list with api.list{entity}s() in useEffect. Show a card with a "
        f"form (className \"form-row\") containing an input for each of: "
        f"{', '.join(fields)}, a submit button (text Add, or Save while editing) and a "
        f"Cancel button shown only while editing. Submitting calls api.create{entity} "
        f"or api.update{entity} and then reloads the list. Below, a card with a "
        f"table with columns {cols} and Actions, where each row has an Edit button "
        f"(fills the form) and a Delete button (className \"btn btn-danger\", calls "
        f"api.delete{entity} then reloads). Show the error in a div with "
        f"className \"error\"."
    )


# (relative path, component name, requirements)
FRONT_FILES = [
    ("src/pages/StudentsPage.tsx", "StudentsPage", _crud_page("Student", "students", ["name", "email"])),
    ("src/pages/CoursesPage.tsx", "CoursesPage", _crud_page("Course", "courses", ["title", "description"])),
    ("src/pages/EnrollmentsPage.tsx", "EnrollmentsPage",
     "Default-exported function component EnrollmentsPage. State: students (Student[]), "
     "courses (Course[]), enrollments (Enrollment[]), studentId (string), courseId (string), "
     "error (string). Load all three lists in useEffect with Promise.all of api.listStudents(), "
     "api.listCourses() and api.listEnrollments(). Show a card with a form (className "
     "\"form-row\") with a select of students (option text is the student name), a select of "
     "courses (option text is the course title) and an Enroll button that calls "
     "api.enroll(Number(studentId), Number(courseId)) and then reloads the enrollments. "
     "The Enroll button is disabled until both selects have a value. Below, a card with a "
     "table with columns id, Student (student.name) and Course (course.title). Show the "
     "error in a div with className \"error\"."),
    ("src/App.tsx", "App",
     "Default-exported function component App with a useState for the active tab "
     "('students' | 'courses' | 'enrollments'). Render an h1 'Student Course Management', "
     "a div className \"nav\" with three buttons (className \"tab\", plus \" active\" for "
     "the selected one), and the matching page below, all inside a div className "
     "\"container\". Import the pages as default imports from './pages/StudentsPage', "
     "'./pages/CoursesPage' and './pages/EnrollmentsPage'."),
]


# -------------------------------------------------------------------- helpers
def _write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def clean_tsx(raw: str) -> str:
    """Extract the code block from a model reply."""
    m = re.search(r"```[A-Za-z]*[ \t]*\r?\n(.*?)```", raw, re.S)
    code = m.group(1) if m else raw
    code = re.sub(r"^\s*```[A-Za-z]*[ \t]*\r?\n", "", code)   # unclosed opening fence
    code = re.sub(r"\r?\n```\s*$", "", code).strip()
    return code + "\n"


_HOOKS = ("useState", "useEffect", "useMemo", "useCallback", "useRef")
_TYPES = ("Student", "Course", "Enrollment")
_PAGES = ("StudentsPage", "CoursesPage", "EnrollmentsPage")
_FROM = re.compile(r"""from\s+["']([^"']+)["']""")
_OWN_IMPORTS = ("react", "../types", "./types", "../api", "./api")


def normalize_tsx(code: str, rel: str) -> str:
    """Replace the model's project imports with correct ones.

    Small models often import types from the wrong file, or import CSS class names as
    types. Plain code is more reliable here, so we remove those imports and add the
    right ones based on what the file really uses.
    """
    lines, kept, i = code.splitlines(), [], 0
    while i < len(lines):
        if lines[i].lstrip().startswith("import "):
            stmt = [lines[i]]
            while (i + 1 < len(lines) and not _FROM.search(stmt[-1])
                   and not re.match(r"""\s*import\s+["']""", stmt[-1])):
                i += 1
                stmt.append(lines[i])
            text = "\n".join(stmt)
            m = _FROM.search(text)
            src = m.group(1) if m else ""
            if not (src in _OWN_IMPORTS or src.startswith(("./pages/", "../pages/"))):
                kept.append(text)                       # keep other imports (e.g. a css file)
        else:
            kept.append(lines[i])
        i += 1
    body = "\n".join(kept).strip("\n")

    prefix = "../" if rel.startswith("src/pages/") else "./"
    header: list[str] = []

    hooks = [h for h in _HOOKS if re.search(rf"\b{h}\b", body)]
    uses_react = re.search(r"\bReact\b", body) is not None
    if uses_react or hooks:
        names = f"{{ {', '.join(hooks)} }}" if hooks else ""
        default = "React" if uses_react else ""
        header.append(f'import {", ".join(x for x in (default, names) if x)} from "react";')

    types = [t for t in _TYPES
             if re.search(rf"\b{t}\b", body)
             and not re.search(rf"\b(?:interface|type|class)\s+{t}\b", body)]
    if types:
        header.append(f'import type {{ {", ".join(types)} }} from "{prefix}types";')
    if re.search(r"\bapi\.", body):
        header.append(f'import {{ api }} from "{prefix}api";')
    if rel == "src/App.tsx":
        for page in _PAGES:
            if re.search(rf"\b{page}\b", body):
                header.append(f'import {page} from "./pages/{page}";')

    return "\n".join(header + ([""] if header else []) + [body]) + "\n"


def npm_available() -> bool:
    return shutil.which("npm") is not None


def write_frontend() -> None:
    """Create the project skeleton and generate the four UI files."""
    d = FRONT_PROJECT_DIR
    d.mkdir(parents=True, exist_ok=True)
    for item in d.iterdir():                  # keep node_modules so npm install stays fast
        if item.name == "node_modules":
            continue
        if item.is_dir():
            shutil.rmtree(item, ignore_errors=True)
        else:
            item.unlink(missing_ok=True)

    _write(d / "package.json", PACKAGE_JSON)
    _write(d / "tsconfig.json", TSCONFIG)
    _write(d / "vite.config.ts", VITE_CONFIG)
    _write(d / "index.html", INDEX_HTML)
    _write(d / "README.md", README_FRONT)
    _write(d / "src/main.tsx", MAIN_TSX)
    _write(d / "src/vite-env.d.ts", VITE_ENV)
    _write(d / "src/types.ts", TYPES_TS)
    _write(d / "src/api.ts", API_TS)
    _write(d / "src/index.css", INDEX_CSS)

    for rel, name, req in FRONT_FILES:
        print(f"  Writing {rel}")
        prompt = f"""{FRONT_CONTRACT}

Write the complete file {rel}.
Requirements: {req}"""
        raw = llm.ask(prompt, temperature=0.1, system=FRONT_SYSTEM,
                      num_ctx=6144, num_predict=1800)
        _write(d / rel, normalize_tsx(clean_tsx(raw), rel))


# ---------------------------------------------------------------------- build
def run_build(project_dir: Path) -> tuple[bool, str]:
    npm = shutil.which("npm")
    if not npm:
        return False, "npm was not found on PATH"
    ok, out = coder.run_cmd([npm, "install", "--no-audit", "--no-fund"], project_dir, 900)
    if not ok:
        return False, "npm install failed:\n" + out
    return coder.run_cmd([npm, "run", "build"], project_dir, 600)


# tsc prints: src/pages/StudentsPage.tsx(12,5): error TS2322: message
_TSC = re.compile(r"(?P<file>src[\\/][^\s(]+\.tsx?)\(\d+,\d+\):\s*error\s+(?P<msg>.*)")
_FIXABLE = {rel for rel, _, _ in FRONT_FILES}


def summarize_errors(log: str, limit: int = 12) -> list[str]:
    """Short, unique TypeScript error lines for the terminal."""
    found = dict.fromkeys(l.strip() for l in log.splitlines() if " error TS" in l)
    return list(found)[:limit]


def parse_errors(log: str) -> dict[str, str]:
    """Group TypeScript errors by relative file path (only files the LLM wrote)."""
    result: dict[str, list[str]] = {}
    for line in log.splitlines():
        m = _TSC.search(line)
        if not m:
            continue
        rel = m.group("file").replace("\\", "/")
        if rel in _FIXABLE:
            result.setdefault(rel, []).append(line.strip())
    return {f: "\n".join(errs[:12]) for f, errs in result.items()}


def fix_files(project_dir: Path, log: str) -> list[str]:
    fixed = []
    for rel, errs in parse_errors(log).items():
        path = project_dir / rel
        if not path.exists():
            continue
        print(f"  Fixing {rel}")
        prompt = f"""{FRONT_CONTRACT}

This file does not compile.

FILE {rel}:
{path.read_text(encoding="utf-8")}

COMPILER ERRORS:
{errs}

Return the complete corrected file. Change only what is needed to fix the errors."""
        raw = llm.ask(prompt, temperature=0.1, system=FRONT_SYSTEM,
                      num_ctx=6144, num_predict=1800)
        path.write_text(normalize_tsx(clean_tsx(raw), rel), encoding="utf-8")
        fixed.append(rel)
    return fixed