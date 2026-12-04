# Student Course Management System

1. Create the database: `CREATE DATABASE student_course_db;`
2. Set your PostgreSQL password for this terminal session (PowerShell):
   `$env:DB_PASSWORD = "your-password"`
   Optional: DB_USER (default postgres), DB_HOST (localhost), DB_PORT (5432),
   DB_NAME (student_course_db), SERVER_PORT (8080).
3. Run: `mvn spring-boot:run`
4. Try it (PowerShell: use `curl.exe`, not `curl`):

```
curl.exe -X POST http://localhost:8080/api/students -H "Content-Type: application/json" -d "{\"name\":\"Asha\",\"email\":\"asha@example.com\"}"
curl.exe -X POST http://localhost:8080/api/courses -H "Content-Type: application/json" -d "{\"title\":\"Java\",\"description\":\"Intro\"}"
curl.exe -X POST "http://localhost:8080/api/enrollments?studentId=1&courseId=1"
curl.exe http://localhost:8080/api/enrollments
```
