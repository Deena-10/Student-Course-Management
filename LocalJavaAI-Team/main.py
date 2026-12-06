import sys

import coder
from workflow import workflow

# Optional flags:
#   --no-publish   generate and build, but do not copy into backend/
#   --force        copy into backend/ even if it has uncommitted changes
publish_enabled = "--no-publish" not in sys.argv
publish_force = "--force" in sys.argv

result = workflow.invoke(
    {
        "task": "Create a Student Course Management System",
        "architecture": "",
        "development_plan": "",
        "review": "",
        "review_status": "",
        "issues": [],
        "corrections": "",
        "iteration": 0,
        "project_dir": "",
        "build_ok": False,
        "build_log": "",
        "code_round": 0,
        "publish_enabled": publish_enabled,
        "publish_force": publish_force,
        "publish_message": "",
    },
    {"recursion_limit": 40},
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
]:
    (out / name).write_text(result[key] or "(none)", encoding="utf-8")

print("\n========== FINAL REVIEW ==========")
print(result["review"])
print("\n========== DESIGN CORRECTIONS ==========")
print(result["corrections"] or "None needed")

print("\n========== CODE GENERATION ==========")
if not result["project_dir"]:
    print("Skipped: the design was not approved, so no code was generated.")
else:
    print("Generated in   :", result["project_dir"])
    print("Build result   :", "SUCCESS" if result["build_ok"] else "FAILED")
    print("Code fix rounds:", result["code_round"])
    if result["build_ok"]:
        print("Backend folder :", result["publish_message"])
    else:
        print("Backend folder : not changed (the build failed)")
        print("\nLast build output (full log in output/build_log.txt):")
        print("\n".join(result["build_log"].splitlines()[-25:]))