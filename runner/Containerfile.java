# Isolated runner for Maven projects. Dependencies must be resolvable offline
# (the container has no network): pre-fetch with `mvn dependency:go-offline` on the host
# and add `-v $HOME/.m2:/home/runner/.m2:ro` via [runner] extra args, or bake them in here.
#   podman build -t localhost/codeagent-runner:jdk21 -f runner/Containerfile.java runner/
FROM docker.io/library/maven:3.9-eclipse-temurin-21
RUN useradd -m -u 1001 runner
USER runner
WORKDIR /work
