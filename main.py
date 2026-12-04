from workflow import workflow

result = workflow.invoke({
    "task": "Create a Student Course Management System",
    "architecture": "",
    "development_plan": "",
    "review": ""
})

print("\n========== ARCHITECT OUTPUT ==========")
print(result["architecture"])

print("\n========== DEVELOPER OUTPUT ==========")
print(result["development_plan"])

print("\n========== REVIEWER OUTPUT ==========")
print(result["review"])