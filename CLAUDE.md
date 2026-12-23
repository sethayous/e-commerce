@AGENTS.md

The required agent workflow is defined in `AGENTS.md`: study the request and
current code, implement the change, test thoroughly, optimize where practical,
review and test security, then open a PR, wait for the required CI checks
(`Backend (Python 3.13)` and `Frontend (Node 24)`), and merge through the CI/CD
pipeline. Never push directly to `main` or bypass required checks. After the
change, keep `README.md` aligned with how to set up, run, test, and demo the
project.

Frontend-specific Next.js 16 rules live in `frontend/AGENTS.md` (also imported
by `frontend/CLAUDE.md`). Production deployment steps are in
`docs/DEPLOYMENT.md`.
