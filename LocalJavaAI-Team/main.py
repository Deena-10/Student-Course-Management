import sys

import coder
import frontend
from workflow import new_state, workflow

# Optional flags:
#   --no-publish    generate and check everything, but do not copy into backend/ and frontend/
#   --force         copy even if backend/ or frontend/ has uncommitted changes
#   --no-tests      skip writing and running the JUnit tests
#   --no-frontend   skip the React frontend
args = set(sys.argv[1:])

result = workflow.invoke(
    new_state(
        "Create a Student Course Management System",
        publish="--no-publish" not in args,
        force="--force" in args,
        tests="--no-tests" not in args,
        front="--no-frontend" not in args,
    ),
    {"recursion_limit": 60},
)

# Save each section so you can open it instead of scrolling the terminal.
out = coder.ROOT / "output"
out.mkdir(exist_ok=True)
for name, key in [
    ("architecture.md", "architecture"),
    ("development_plan.md", "development_plan"),
    ("review.md", "review"),
    ("corrections.md", "corrections"),
    ("build_log.txt", "build_log"),
    ("test_log.txt", "test_log"),
    ("front_log.txt", "front_log"),
]:
    (out / name).write_text(result[key] or "(none)", encoding="utf-8")


def show_problems(items: list[str], log: str, log_name: str) -> None:
    """Print a short list of unique problems (or the log end if none were recognised)."""
    print(f"\nProblems (full log: output/{log_name}):")
    if items:
        for item in items:
            print("  -", item)
    else:
        print("\n".join(log.splitlines()[-15:]))


print("\n========== DESIGN REVIEW ==========")
print(result["review"])
if result["corrections"]:
    print("\nDesign corrections applied:" + result["corrections"])

print("\n========== BACKEND ==========")
if not result["project_dir"]:
    print("Skipped: the design was not approved, so no code was generated.")
else:
    print("Generated in    :", result["project_dir"])
    print("Compile         :", "SUCCESS" if result["build_ok"] else "FAILED",
          f"({result['code_round']} fix rounds)")
    if not result["build_ok"]:
        show_problems(coder.summarize_errors(result["build_log"]), result["build_log"], "build_log.txt")
    elif result["run_tests"]:
        print("Unit tests      :", "PASSED" if result["test_ok"] else "FAILED",
              f"({result['test_round']} fix rounds)")
        if not result["test_ok"]:
            show_problems(coder.summarize_errors(result["test_log"]), result["test_log"], "test_log.txt")
    else:
        print("Unit tests      : skipped (--no-tests)")

if result["build_ok"]:
    print("\n========== FRONTEND ==========")
    if not result["run_frontend"]:
        print("Skipped (--no-frontend)")
    elif result["front_log"].startswith("SKIPPED"):
        print(result["front_log"])
    else:
        print("Build           :", "SUCCESS" if result["front_ok"] else "FAILED",
              f"({result['front_round']} fix rounds)")
        if not result["front_ok"]:
            show_problems(frontend.summarize_errors(result["front_log"]), result["front_log"], "front_log.txt")

    print("\n========== PUBLISH ==========")
    print(result["publish_message"])
else:
    print("\nNothing was published: the backend did not compile.")