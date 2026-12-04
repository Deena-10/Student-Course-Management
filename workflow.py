from typing import TypedDict
from langgraph.graph import StateGraph, START, END
import ollama

# Shared information between agents
class AgentState(TypedDict):
    task: str
    architecture: str
    development_plan: str
    review: str
    corrections: str
# Architect Agent
def architect_node(state: AgentState):

    print("\nArchitect Agent is working...")

    prompt = f"""
You are a Senior Java Software Architect.

Design a simple Student Course Management System.

Project requirements:
- Java 17
- Spring Boot
- Maven
- PostgreSQL
- Spring Data JPA

Architecture layers:
- Entity
- Repository
- Service
- Controller

Functional requirements:
- Add, view, update and delete students.
- Add, view, update and delete courses.
- Register students for courses.

Strict rules:
- Use PostgreSQL only. Never suggest H2.
- Do not add grades, attendance or unnecessary features.
- Use standard Spring Boot annotations.
- Do not invent class names unrelated to the requirements.
- Do not generate source code.
- Return only a clear technical architecture.

User task: {state['task']}
"""

    response = ollama.chat(
        model="deepseek-r1:7b",
        messages=[
            {
                "role": "user",
                "content": prompt
            }
        ]
    )

    return {
        "architecture": response.message.content
    }

# Developer Agent
def developer_node(state: AgentState):

    print("\nDeveloper Agent is working...")

    prompt = f"""
You are a Senior Java Developer.

Your task is to create an implementation plan
based on the Architect's design.

Project task:
{state['task']}

Architecture:
{state['architecture']}

Requirements:
- Java 17
- Spring Boot
- Maven
- PostgreSQL
- Spring Data JPA
- Controller, Service, Repository and Entity layers.

Rules:
- Follow the provided architecture.
- Keep the implementation simple.
- Do not introduce H2 or other databases.
- Do not add unnecessary features.
- Do not generate source code yet.
- Return an ordered implementation plan.
"""

    response = ollama.chat(
        model="qwen2.5-coder:7b",
        messages=[
            {
                "role": "user",
                "content": prompt
            }
        ]
    )

    return {
        "development_plan": response.message.content
    }

# Reviewer Agent
def reviewer_node(state: AgentState):

    print("\nReviewer Agent is working...")

    prompt = f"""
You are a Senior Java Code Architect and Technical Reviewer.

Review the following project architecture and implementation plan.

PROJECT TASK:
{state['task']}
FIXED PROJECT SCOPE:
- Java 17
- Spring Boot
- Maven
- PostgreSQL
- Spring Data JPA
- Student CRUD operations
- Course CRUD operations
- Student course registration

Only these functionalities are allowed.
Do not treat general industry best practices as project requirements.

ARCHITECTURE:
{state['architecture']}

DEVELOPER PLAN:
{state['development_plan']}

Check for:
1. Does the plan follow Java 17 and Spring Boot?
2. Does it use PostgreSQL only?
3. Does it follow Entity, Repository, Service and Controller layers?
4. Does it satisfy all project requirements?
5. Are there unnecessary technologies or features?
6. Are there technical mistakes?
7. Are there features that were not requested in the original task?

Rules:
- Do not generate Java source code.
- Do not rewrite the entire implementation plan.
- Identify mistakes and suggest corrections.
- Keep feedback simple and practical.
- Do not suggest Ansible, Puppet, Docker, cloud or microservices.
- Do not suggest caching, sharding or advanced scalability.
- Do not suggest features outside the project requirements.
- If the Developer introduces unnecessary technologies,
  mark the review as NEEDS CHANGES.
- Do not approve a plan just because it looks technically good.
- Be strict and verify every requirement.

Return:
- Review Status: APPROVED or NEEDS CHANGES
- Problems Found
- Recommended Corrections

STRICT APPROVAL RULES:
1. Check every requirement in the original task.
2. Reject any feature not requested in the original task.
3. Reject unnecessary technologies or tools.
4. Reject cloud deployment, Docker, microservices,
   monitoring, caching, and advanced scalability features.
5. If even one unnecessary feature exists, status must be NEEDS CHANGES.
6. Approve only when all requirements are satisfied
   and no unnecessary features are included.
7. Do not approve a plan just because it is technically correct.
8. Before approving, verify each item in FIXED PROJECT SCOPE.
9. Mark every unrequested feature as a problem.
10. Give evidence from the architecture or developer plan
    for every problem found.
11. If any checklist item fails, status MUST be NEEDS CHANGES.
12. Never assume a feature is required just because it is
    considered a best practice.
"""

    response = ollama.chat(
        model="deepseek-r1:7b",
        messages=[
            {
                "role": "user",
                "content": prompt
            }
        ]
    )

    return {
        "review": response.message.content
    }

# Debugger Agent
def debugger_node(state: AgentState):

    print("\nDebugger Agent is working...")

    prompt = f"""
You are a Code Correction Agent.

Your ONLY responsibility is to fix specific problems
identified by the Reviewer.

PROJECT TASK:
{state['task']}

ORIGINAL ARCHITECTURE:
{state['architecture']}

ORIGINAL IMPLEMENTATION PLAN:
{state['development_plan']}

REVIEWER FEEDBACK:
{state['review']}

STRICT RULES:
1. Do not rewrite the entire implementation plan.
2. Do not generate Java source code.
3. Do not repeat unchanged sections.
4. Do not add new features.
5. Do not introduce new technologies.
6. Do not add deployment or monitoring suggestions.
7. If the Reviewer says NEEDS CHANGES, you MUST provide corrections.
8. Never ignore any problem listed by the Reviewer.
9. If the Reviewer says APPROVED and identifies no problems,
   return exactly: NO CORRECTIONS REQUIRED.

Return only the corrections.
"""

    response = ollama.chat(
        model="qwen2.5-coder:7b",
        messages=[
            {
                "role": "user",
                "content": prompt
            }
        ]
    )

    return {
        "corrections": response.message.content
    }

# Build LangGraph workflow
# Build LangGraph workflow
graph_builder = StateGraph(AgentState)

graph_builder.add_node("architect", architect_node)
graph_builder.add_node("developer", developer_node)
graph_builder.add_node("reviewer", reviewer_node)
graph_builder.add_node("debugger", debugger_node)

graph_builder.add_edge(START, "architect")
graph_builder.add_edge("architect", "developer")
graph_builder.add_edge("developer", "reviewer")
graph_builder.add_edge("reviewer", "debugger")
graph_builder.add_edge("debugger", END)

workflow = graph_builder.compile()