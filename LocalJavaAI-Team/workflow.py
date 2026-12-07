from pathlib import Path
from typing import TypedDict

from langgraph.graph import StateGraph, START, END

import coder
import frontend
import llm
import tester
from checks import check_document

MAX_FIX_ROUNDS = 2

# The scope is stated positively and completely. Long "do not" lists make
# small models mention the very things you forbid.
SPEC = """PROJECT SPEC (this is the complete scope):
- Java 17, Spring Boot, Maven, PostgreSQL, Spring Data JPA
- Entities: Student(id, name, email), Course(id, title, description),
  Enrollment(id, student, course)
- Classes (use these exact names):
  StudentRepository, CourseRepository, EnrollmentRepository,
  StudentService, CourseService, EnrollmentService,
  StudentController, CourseController, EnrollmentController
- Endpoints:
  /api/students and /api/courses: create, list, get by id, update, delete
  /api/enrollments: register a student for a course (POST), list (GET)
- Nothing else is part of the project."""


class AgentState(TypedDict):
    task: str
    # design phase
    architecture: str
    development_plan: str
    review: str
    review_status: str      # "APPROVED" or "NEEDS CHANGES"
    issues: list[str]
    corrections: str        # log of what the debugger changed
    iteration: int          # design fix rounds used
    # backend code
    project_dir: str
    build_ok: bool
    build_log: str
    code_round: int
    # unit tests
    run_tests: bool
    test_ok: bool
    test_log: str
    test_round: int
    # frontend
    run_frontend: bool
    front_ok: bool
    front_log: str
    front_round: int
    # publishing
    publish_enabled: bool
    publish_force: bool
    publish_message: str


def new_state(task: str, publish: bool = True, force: bool = False,
              tests: bool = True, front: bool = True) -> AgentState:
    """A complete starting state, so callers never miss a field."""
    return {
        "task": task,
        "architecture": "", "development_plan": "", "review": "", "review_status": "",
        "issues": [], "corrections": "", "iteration": 0,
        "project_dir": "", "build_ok": False, "build_log": "", "code_round": 0,
        "run_tests": tests, "test_ok": False, "test_log": "", "test_round": 0,
        "run_frontend": front, "front_ok": False, "front_log": "", "front_round": 0,
        "publish_enabled": publish, "publish_force": force, "publish_message": "",
    }


# ---------------------------------------------------------------- Architect
def architect_node(state: AgentState):
    print("\nArchitect Agent is working...")
    prompt = f"""{SPEC}

Write the technical architecture as a markdown document with exactly these
sections:
1. Overview (two sentences)
2. Entities and relationships (Enrollment links one Student to one Course)
3. Repositories
4. Services
5. Controllers and endpoints
6. Configuration (PostgreSQL connection in application.properties)

Task: {state['task']}"""
    return {"architecture": llm.ask(prompt)}


# ---------------------------------------------------------------- Developer
def developer_node(state: AgentState):
    print("\nDeveloper Agent is working...")
    prompt = f"""{SPEC}

ARCHITECTURE:
{state['architecture']}

Write an ordered implementation plan with exactly these 7 steps. Under each
step list the files or classes to create, one line each.
1. Project setup (Maven pom.xml: Java 17, spring-boot-starter-web,
   spring-boot-starter-data-jpa, PostgreSQL driver)
2. PostgreSQL configuration (application.properties)
3. Entities
4. Repositories
5. Services
6. Controllers
7. Run the application and verify each endpoint manually"""
    return {"development_plan": llm.ask(prompt)}


# ----------------------------------------------------------------- Reviewer
def reviewer_node(state: AgentState):
    print("\nReviewer Agent is working...")
    issues = check_document(state["architecture"], "architecture")
    issues += check_document(state["development_plan"], "plan")

    status = "NEEDS CHANGES" if issues else "APPROVED"
    lines = [f"Review Status: {status}", "Problems Found:"]
    lines += [f"- {i}" for i in issues] or ["- None"]
    return {"review": "\n".join(lines), "review_status": status, "issues": issues}


# ----------------------------------------------------------------- Debugger
def _fix(doc: str, problems: list[str], kind: str) -> str:
    prompt = f"""{SPEC}

CURRENT {kind.upper()}:
{doc}

PROBLEMS TO FIX:
{chr(10).join('- ' + p for p in problems)}

Return the complete corrected {kind} with the same structure. Delete every
out-of-scope item listed above, rename wrong class names to the names in the
spec, and add anything listed as missing. Keep every other line unchanged."""
    return llm.ask(prompt, temperature=0.1)


def debugger_node(state: AgentState):
    print(f"\nDebugger Agent is working... (round {state['iteration'] + 1})")
    arch_issues = [i for i in state["issues"] if i.startswith("[architecture]")]
    plan_issues = [i for i in state["issues"] if i.startswith("[plan]")]

    update = {
        "iteration": state["iteration"] + 1,
        "corrections": state["corrections"]
                       + f"\nRound {state['iteration'] + 1}:\n"
                       + "\n".join(f"- {i}" for i in state["issues"]),
    }
    if arch_issues:
        update["architecture"] = _fix(state["architecture"], arch_issues, "architecture")
    if plan_issues:
        update["development_plan"] = _fix(state["development_plan"], plan_issues, "plan")
    return update


# ------------------------------------------------ Coder / Build / Code fixer
def coder_node(state: AgentState):
    print("\nCoder Agent is working...")
    coder.write_project()
    return {"project_dir": str(coder.PROJECT_DIR.resolve()), "code_round": 0}


def build_node(state: AgentState):
    print("\nBuild step: running mvn compile "
          "(the first run downloads dependencies and can take several minutes)...")
    ok, log = coder.run_maven(Path(state["project_dir"]))
    print("  Build:", "SUCCESS" if ok else "FAILED")
    return {"build_ok": ok, "build_log": log}


def code_fixer_node(state: AgentState):
    print(f"\nCode Fixer Agent is working... (round {state['code_round'] + 1})")
    coder.fix_files(Path(state["project_dir"]), state["build_log"])
    return {"code_round": state["code_round"] + 1}


# ------------------------------------------------------------- Unit tests
def tester_node(state: AgentState):
    print("\nTest Writer Agent is working...")
    tester.write_tests(Path(state["project_dir"]))
    return {"test_round": 0}


def test_run_node(state: AgentState):
    print("\nTest step: running mvn test...")
    ok, log = tester.run_tests(Path(state["project_dir"]))
    print("  Tests:", "PASSED" if ok else "FAILED")
    return {"test_ok": ok, "test_log": log}


def test_fixer_node(state: AgentState):
    print(f"\nTest Fixer Agent is working... (round {state['test_round'] + 1})")
    tester.fix_tests(Path(state["project_dir"]), state["test_log"])
    return {"test_round": state["test_round"] + 1}


# ---------------------------------------------------------------- Frontend
def frontend_node(state: AgentState):
    print("\nFrontend Agent is working...")
    if not frontend.npm_available():
        return {
            "front_ok": False, "front_round": 0,
            "front_log": "SKIPPED: npm was not found. Install Node.js (LTS) from "
                         "https://nodejs.org, open a new terminal and run again.",
        }
    frontend.write_frontend()
    return {"front_round": 0, "front_log": ""}


def front_build_node(state: AgentState):
    print("\nFrontend build step: npm install + npm run build "
          "(the first run downloads packages)...")
    ok, log = frontend.run_build(frontend.FRONT_PROJECT_DIR)
    print("  Frontend build:", "SUCCESS" if ok else "FAILED")
    return {"front_ok": ok, "front_log": log}


def front_fixer_node(state: AgentState):
    print(f"\nFrontend Fixer Agent is working... (round {state['front_round'] + 1})")
    frontend.fix_files(frontend.FRONT_PROJECT_DIR, state["front_log"])
    return {"front_round": state["front_round"] + 1}


# ------------------------------------------------------------------ Publish
def publish_node(state: AgentState):
    print("\nPublish step: copying finished projects into backend/ and frontend/...")
    lines: list[str] = []

    if not state["publish_enabled"]:
        lines.append("Skipped (publishing is turned off).")
    else:
        force = state["publish_force"]
        tests_ok = (not state["run_tests"]) or state["test_ok"]
        if tests_ok:
            _, msg = coder.publish(Path(state["project_dir"]), coder.BACKEND_DIR, force=force)
            lines.append("Backend : " + msg)
        else:
            lines.append("Backend : not published, the unit tests did not pass "
                         "(see output/test_log.txt).")

        if state["run_frontend"]:
            if state["front_ok"]:
                _, msg = coder.publish(
                    frontend.FRONT_PROJECT_DIR, frontend.FRONTEND_DIR, force=force,
                    dirs=("src",), files=frontend.PUBLISH_FILES,
                )
                lines.append("Frontend: " + msg)
            elif state["front_log"].startswith("SKIPPED"):
                lines.append("Frontend: skipped, Node.js (npm) is not installed.")
            else:
                lines.append("Frontend: not published, it did not build (see output/front_log.txt).")

    msg = "\n".join(lines)
    print("  " + msg.replace("\n", "\n  "))
    return {"publish_message": msg}


# ------------------------------------------------------------------ Routing
# Rule of thumb: a failing step is retried while fix rounds remain and the errors
# point at files the agents wrote. Otherwise the pipeline moves on, and the
# publish step only copies the parts whose own checks passed.
def _after_backend(state: AgentState) -> str:
    return "frontend" if state["run_frontend"] else "publish"


def route_after_review(state: AgentState):
    if state["review_status"] == "APPROVED":
        return "coder"
    if state["iteration"] >= MAX_FIX_ROUNDS:
        return END              # never generate code from a design that failed review
    return "debugger"


def route_after_build(state: AgentState):
    if state["build_ok"]:
        return "tester" if state["run_tests"] else _after_backend(state)
    if state["code_round"] >= coder.MAX_CODE_FIX_ROUNDS:
        return END
    if not coder.parse_errors(state["build_log"]):
        return END              # not a Java error (network, pom, mvn missing): LLM can't fix it
    return "code_fixer"


def route_after_tests(state: AgentState):
    if state["test_ok"]:
        return _after_backend(state)
    if state["test_round"] >= tester.MAX_TEST_FIX_ROUNDS:
        return _after_backend(state)
    if not tester.parse_failures(state["test_log"], Path(state["project_dir"])):
        return _after_backend(state)
    return "test_fixer"


def route_after_frontend_gen(state: AgentState):
    return "publish" if state["front_log"].startswith("SKIPPED") else "front_build"


def route_after_front_build(state: AgentState):
    if state["front_ok"]:
        return "publish"
    if state["front_round"] >= frontend.MAX_FRONT_FIX_ROUNDS:
        return "publish"
    if not frontend.parse_errors(state["front_log"]):
        return "publish"        # npm/network problem, not something the LLM can fix
    return "front_fixer"


# -------------------------------------------------------------------- Graph
graph_builder = StateGraph(AgentState)
for name, fn in [
    ("architect", architect_node), ("developer", developer_node),
    ("reviewer", reviewer_node), ("debugger", debugger_node),
    ("coder", coder_node), ("build", build_node), ("code_fixer", code_fixer_node),
    ("tester", tester_node), ("test_run", test_run_node), ("test_fixer", test_fixer_node),
    ("frontend", frontend_node), ("front_build", front_build_node),
    ("front_fixer", front_fixer_node), ("publish", publish_node),
]:
    graph_builder.add_node(name, fn)

graph_builder.add_edge(START, "architect")
graph_builder.add_edge("architect", "developer")
graph_builder.add_edge("developer", "reviewer")
graph_builder.add_conditional_edges(
    "reviewer", route_after_review,
    {"coder": "coder", "debugger": "debugger", END: END},
)
graph_builder.add_edge("debugger", "reviewer")
graph_builder.add_edge("coder", "build")
graph_builder.add_conditional_edges(
    "build", route_after_build,
    {"tester": "tester", "frontend": "frontend", "publish": "publish",
     "code_fixer": "code_fixer", END: END},
)
graph_builder.add_edge("code_fixer", "build")

graph_builder.add_edge("tester", "test_run")
graph_builder.add_conditional_edges(
    "test_run", route_after_tests,
    {"test_fixer": "test_fixer", "frontend": "frontend", "publish": "publish"},
)
graph_builder.add_edge("test_fixer", "test_run")

graph_builder.add_conditional_edges(
    "frontend", route_after_frontend_gen,
    {"front_build": "front_build", "publish": "publish"},
)
graph_builder.add_conditional_edges(
    "front_build", route_after_front_build,
    {"front_fixer": "front_fixer", "publish": "publish"},
)
graph_builder.add_edge("front_fixer", "front_build")

graph_builder.add_edge("publish", END)

workflow = graph_builder.compile()