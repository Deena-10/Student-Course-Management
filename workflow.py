from typing import TypedDict
from langgraph.graph import StateGraph, START, END
import ollama

# Shared information between agents
class AgentState(TypedDict):
    task: str
    architecture: str
    development_plan: str
    review: str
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

# Build LangGraph workflow
graph_builder = StateGraph(AgentState)

graph_builder.add_node("architect", architect_node)
graph_builder.add_node("developer", developer_node)
graph_builder.add_node("reviewer", reviewer_node)

graph_builder.add_edge(START, "architect")
graph_builder.add_edge("architect", "developer")
graph_builder.add_edge("developer", "reviewer")
graph_builder.add_edge("reviewer", END)

workflow = graph_builder.compile()