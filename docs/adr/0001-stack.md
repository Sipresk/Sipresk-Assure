# 0001 Stack: Python, PostgreSQL, React

**Decision.** FastAPI (Python) backend, PostgreSQL 16, React with TypeScript, Docker and Helm.

**Why.** Python is the language of the ML ecosystem the platform connects to; FastAPI gives an
OpenAPI description for free (NFR-02). PostgreSQL is open source, widely approved in government,
and runs on premises or in any Canadian cloud (NFR-06). React is common and easy to staff.

**Trade-off.** Python is slower than compiled languages; the workload is small and mostly I/O.
