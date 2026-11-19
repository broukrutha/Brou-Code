---
name: infrastructure-as-code
description: Write Dockerfiles, compose files and CI pipelines that are reproducible, small and safe.
---
# Infrastructure as code

- Dockerfile: pin the base image version, install dependencies before copying source (layer caching), run as a non-root user, no secrets in the image, small final stage.
- Compose: one service per process, named volumes for data, health checks, env from a .env file that is not committed.
- CI (e.g. GitHub Actions): pin action versions, cache dependencies, run lint + tests on pull requests, fail fast, least-privilege permissions.
- Never print or commit credentials; read them from the platform's secret store.
- Make every pipeline step runnable locally with the same command.
