from typing import TypedDict
from langgraph.graph import StateGraph, START, END
import ollama

# Shared information between agents
class AgentState(TypedDict):
    task: str
    architecture: str


# Architect Agent
def architect_node(state: AgentState):

    print("\nArchitect Agent is working...")

    prompt = f"""
    You are a Senior Java Software Architect.

    Create a simple technical architecture for:
    {state['task']}

    Requirements:
    - Java 17
    - Spring Boot
    - Maven
    - PostgreSQL
    - Controller, Service, Repository and Entity layers.

    Keep the architecture simple.
    Do not add frontend or cloud technologies.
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


# Build LangGraph workflow
graph_builder = StateGraph(AgentState)
graph_builder.add_node("architect", architect_node)
graph_builder.add_edge(START, "architect")
graph_builder.add_edge("architect", END)
workflow = graph_builder.compile()