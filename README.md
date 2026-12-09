# Local Java AI Team

**A team of AI agents that design, review, build and test a Spring Boot REST API, running entirely on your own computer.**

Give the system a one-line task such as *"Create a Student Course Management System"*. The agents design the architecture, check it against a strict scope, generate the Java code and JUnit tests, compile everything and copy the finished project into your repository. No cloud AI, no API keys, and no data leaves your machine.

This repository contains two parts:

- **The agent system** (Python, LangGraph, Ollama) that generates the code.
- **The backend it produced** (`backend/`): a working Student Course Management REST API.

---

## Features

- **100% local AI.** Every agent uses a model served by [Ollama](https://ollama.com) on your machine.
- **Multi-agent workflow.** Architect, Developer, Reviewer, Debugger, Coder and Test Writer agents, wired together with LangGraph.
- **Self-checking.** A rule-based reviewer catches out-of-scope features. The compiler and the JUnit tests catch broken code, and each failure is sent back to the model for repair.
- **A real, runnable result.** A normal Maven project with JUnit 5 tests.

## How it works

```mermaid
flowchart LR
    A[Architect] --> D[Developer] --> R{Reviewer}
    R -->|NEEDS CHANGES| B[Debugger]
    B --> R
    R -->|APPROVED| C[Coder]
    C --> M{mvn compile}
    M -->|errors| F[Code Fixer]
    F --> M
    M -->|success| T[Test Writer]
    T --> TR{mvn test}
    TR -->|failures| TF[Test Fixer]
    TF --> TR
    TR --> P[(Publish to backend/)]
```

| Agent | What it does |
|---|---|
| **Architect** | Turns the task and a fixed project spec into a technical architecture. |
| **Developer** | Writes an ordered, 7-step implementation plan. |
| **Reviewer** | Checks the design with plain Python rules (`checks.py`) for forbidden technologies, wrong class names and missing classes. |
| **Debugger** | Rewrites the design to remove the problems the Reviewer found, then sends it back for another review (up to 2 rounds). |
| **Coder** | Writes the 9 entity, service and controller files one at a time, each with the already-written code as context. Boilerplate (`pom.xml`, `application.properties`, main class, CORS config, the 3 repositories) comes from templates. |
| **Test Writer** | Writes 6 JUnit 5 test classes with Mockito (services) and standalone MockMvc (controllers). No database needed. Plain Python then adds any missing imports and safe Mockito settings. |
| **Fixers** | Each compile or test failure goes back to the model together with the exact error, up to 2 rounds per stage. A failing test is fixed in the test, never in the code under test. |
| **Publish** | Copies the project into `backend/` only if it compiled and its tests passed. |

**Why is the Reviewer plain Python instead of an AI?** In early tests, a 7B model approved plans that included Docker, CI/CD and Swagger, even when told to be strict. Deterministic rules give the same verdict every time.

## Tech stack

| Area | Tools |
|---|---|
| Agents | Python 3.12, [LangGraph](https://github.com/langchain-ai/langgraph), [Ollama](https://ollama.com), `qwen2.5-coder:7b` |
| Backend | Java 17, Spring Boot 3.5, Spring Data JPA (Hibernate), Maven |
| Tests | JUnit 5, Mockito, AssertJ, Spring MockMvc |
| Database | PostgreSQL |
| Tooling | IntelliJ IDEA, Git |

## Project structure

```
Ai-project/
├── LocalJavaAI-Team/     # the multi-agent system (Python)
│   ├── main.py           #   entry point
│   ├── workflow.py       #   agents and the LangGraph workflow
│   ├── coder.py          #   backend generation, templates, Maven build, publish
│   ├── tester.py         #   JUnit test generation and fixing
│   ├── checks.py         #   rule-based reviewer checks
│   └── llm.py            #   local Ollama helper
├── backend/              # Spring Boot project (kept in Git, updated by the agents)
├── generated/            # work area, rebuilt on every run (not in Git)
├── output/               # run reports and logs (not in Git)
├── requirements.txt
└── README.md
```

> `generated/` is a work area that is wiped and rebuilt on every run. When the backend passes its checks, the agents copy it into `backend/` for you, and Git keeps the history.

---

## Getting started

### Prerequisites

| Tool | Version |
|---|---|
| [Ollama](https://ollama.com/download) | latest |
| Python | 3.10 or newer (built on 3.12) |
| JDK | 17 or newer |
| Maven | 3.9 or newer |
| PostgreSQL | 14 or newer (built on 17) |

### 1. Set up the agents

```powershell
git clone <your-repo-url>
cd Ai-project

python -m venv venv
venv\Scripts\activate
pip install -r requirements.txt

ollama pull qwen2.5-coder:7b
```

Make sure Ollama is running (the llama icon in the system tray, or `ollama serve`).

### 2. Run the agent team

From the project root:

```powershell
python LocalJavaAI-Team\main.py
```

The first run takes a while because Maven downloads its libraries. The end of the run shows the result of each stage (compile, unit tests) and whether the project was published. Full logs are saved in `output\`.

**Safe by default.** The backend is copied only if it compiled and its tests passed. Publishing replaces `src\`, `pom.xml` and `README.md` in `backend\` and leaves any other files there alone. If `backend\` has uncommitted changes, the agents refuse to overwrite it: commit first, or choose an option below.

| Option | What it does |
|---|---|
| `--no-publish` | Generate and check everything, but leave `backend\` untouched |
| `--force` | Overwrite `backend\` even if it has uncommitted changes |
| `--no-tests` | Skip writing and running the JUnit tests (the backend is then published after it compiles) |

```powershell
python LocalJavaAI-Team\main.py --no-publish
```

> **About the generated tests.** A small local model writes most tests correctly, but a few may fail. If that happens the backend is not published. Open `output\test_log.txt`, fix the tests by hand in `generated\...\src\test`, or run with `--no-tests`.

### 3. Run the backend

**Create the database once** (in pgAdmin or `psql`):

```sql
CREATE DATABASE student_course_db;
```

**Set your PostgreSQL password** and start the app:

```powershell
$env:DB_PASSWORD = "your-password"
cd backend
mvn spring-boot:run
```

The API is now at `http://localhost:8080`. Spring creates the tables automatically on first start. To run the unit tests on their own: `mvn test` inside `backend`.

#### Configuration

The app reads its settings from environment variables, so no password is stored in a file. Only `DB_PASSWORD` is needed for a standard local setup.

| Variable | Meaning | Default |
|---|---|---|
| `DB_PASSWORD` | PostgreSQL password | `change_me` |
| `DB_USER` | PostgreSQL user | `postgres` |
| `DB_HOST` | Database host | `localhost` |
| `DB_PORT` | Database port | `5432` |
| `DB_NAME` | Database name | `student_course_db` |
| `SERVER_PORT` | API port | `8080` |
| `CORS_ORIGINS` | Web addresses allowed to call the API from a browser (only needed if you add a web frontend) | `http://localhost:5173,http://127.0.0.1:5173` |

> **Running from IntelliJ?** A variable set in PowerShell is not visible to IntelliJ. Add `DB_PASSWORD=your-password` in **Run → Edit Configurations → Environment variables** instead.

---

## API reference

Base URL: `http://localhost:8080`

| Method | Endpoint | Description |
|---|---|---|
| `GET` | `/api/students` | List all students |
| `GET` | `/api/students/{id}` | Get one student (404 if not found) |
| `POST` | `/api/students` | Create a student |
| `PUT` | `/api/students/{id}` | Update a student |
| `DELETE` | `/api/students/{id}` | Delete a student |
| `GET` `POST` `PUT` `DELETE` | `/api/courses` … | Same five operations for courses |
| `POST` | `/api/enrollments?studentId=1&courseId=1` | Register a student for a course |
| `GET` | `/api/enrollments` | List all enrolments |

### Try it

Use [Postman](https://www.postman.com), IntelliJ’s built-in HTTP client, or `curl.exe` in PowerShell:

```powershell
curl.exe -X POST http://localhost:8080/api/students -H "Content-Type: application/json" -d "{\"name\":\"Asha\",\"email\":\"asha@example.com\"}"
curl.exe -X POST http://localhost:8080/api/courses  -H "Content-Type: application/json" -d "{\"title\":\"Java\",\"description\":\"Intro\"}"
curl.exe -X POST "http://localhost:8080/api/enrollments?studentId=1&courseId=1"
curl.exe http://localhost:8080/api/enrollments
```

**Data model**

| Entity | Fields |
|---|---|
| `Student` | `id`, `name`, `email` |
| `Course` | `id`, `title`, `description` |
| `Enrollment` | `id`, `student`, `course` |

> **Note:** a course or student that still has an enrolment cannot be deleted, because the database protects the link between them.

---

## Troubleshooting

| Problem | Fix |
|---|---|
| `Failed to connect to Ollama` | Start Ollama, then check `curl.exe http://127.0.0.1:11434` prints `Ollama is running`. |
| `password authentication failed` | The password variable is not set in the window or IntelliJ run configuration that started the app. Check with `echo $env:DB_PASSWORD`. |
| `database "student_course_db" does not exist` | Run `CREATE DATABASE student_course_db;`. |
| `Port 8080 was already in use` | Set `$env:SERVER_PORT = "8081"` and use that port. |
| `mvn` is not recognised | Add Maven’s `bin` folder to your `PATH`, then reopen the terminal. |
| A stage says FAILED after 2 fix rounds | Open the matching log in `output\` (`build_log.txt` or `test_log.txt`), or run again, because the model writes slightly different code each time. |
| The backend was not published | Either the unit tests failed, or `backend\` has uncommitted changes. The message at the end of the run says which. |
| The first Maven run looks frozen | It is downloading dependencies. This can take several minutes once. |

## Ideas for next steps

- Add a web frontend (the backend already has a CORS setting ready).
- Fix the remaining failing generated tests, for example with fixed templates for the simple Student and Course tests.
- Add input validation and a friendlier error format.
- Use a second local model (for example `deepseek-r1:7b`) as an advisory reviewer, with the rule-based checks still making the final call.

## Notes

- Spring Boot is pinned to 3.5.16 in `coder.py` (`SPRING_BOOT_VERSION`). The small local model writes 3.x-style code most reliably.
- Generated code is checked by compiling and by unit tests, not by every possible behaviour. Review it and try the app before relying on it.