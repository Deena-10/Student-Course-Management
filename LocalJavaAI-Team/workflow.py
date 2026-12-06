from pathlib import Path
from typing import TypedDict

from langgraph.graph import StateGraph, START, END

import coder
import llm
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
    architecture: str
    development_plan: str
    review: str
    review_status: str      # "APPROVED" or "NEEDS CHANGES"
    issues: list[str]
    corrections: str        # log of what the debugger changed
    iteration: int          # design fix rounds used
    project_dir: str        # where the Maven project was generated
    build_ok: bool
    build_log: str
    code_round: int         # code fix rounds used
    publish_enabled: bool   # copy a successful build into backend/
    publish_force: bool     # overwrite backend/ even with uncommitted changes
    publish_message: str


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


# -------------------------------------------------- Coder / Build / Code fixer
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


def publish_node(state: AgentState):
    print("\nPublish step: copying the project into backend/...")
    if not state["publish_enabled"]:
        msg = "Skipped (publishing is turned off)."
    else:
        _, msg = coder.publish(
            Path(state["project_dir"]), coder.BACKEND_DIR, force=state["publish_force"]
        )
    print("  " + msg)
    return {"publish_message": msg}


# ------------------------------------------------------------------ Routing
def route_after_review(state: AgentState):
    if state["review_status"] == "APPROVED":
        return "coder"
    if state["iteration"] >= MAX_FIX_ROUNDS:
        return END              # never generate code from a design that failed review
    return "debugger"


def route_after_build(state: AgentState):
    if state["build_ok"]:
        return "publish"
    if state["code_round"] >= coder.MAX_CODE_FIX_ROUNDS:
        return END
    if not coder.parse_errors(state["build_log"]):
        return END              # not a Java error (network, pom, mvn missing): LLM can't fix it
    return "code_fixer"


# -------------------------------------------------------------------- Graph
graph_builder = StateGraph(AgentState)
graph_builder.add_node("architect", architect_node)
graph_builder.add_node("developer", developer_node)
graph_builder.add_node("reviewer", reviewer_node)
graph_builder.add_node("debugger", debugger_node)
graph_builder.add_node("coder", coder_node)
graph_builder.add_node("build", build_node)
graph_builder.add_node("code_fixer", code_fixer_node)
graph_builder.add_node("publish", publish_node)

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
    {"publish": "publish", "code_fixer": "code_fixer", END: END},
)
graph_builder.add_edge("publish", END)
graph_builder.add_edge("code_fixer", "build")

workflow = graph_builder.compile()