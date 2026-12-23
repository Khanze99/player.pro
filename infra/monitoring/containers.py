"""Host cron job. Exports an allowlist of numbers only, without sharing the Docker socket."""

import json
import os
import subprocess
import time
from pathlib import Path
from tempfile import NamedTemporaryFile

SERVICES = {"api", "worker", "beat", "admin", "nginx", "postgres", "redis", "collector"}


def docker(*args):
    return subprocess.check_output(
        ["docker", *args], timeout=12, text=True
    ).splitlines()


def snapshot(project):
    ids = docker("ps", "-aq", "--filter", f"label=com.docker.compose.project={project}")
    if not ids:
        raise SystemExit("No containers for this Compose project")
    fields = '{{.Id}} {{index .Config.Labels "com.docker.compose.service"}} {{.State.Status}} {{.RestartCount}}'
    rows = {}
    running = {}
    for line in docker("inspect", "--format", fields, *ids):
        identity, service, live, restarts = line.split()
        if service not in SERVICES:
            continue
        rows[service] = {"running": int(live == "running"), "restarts": int(restarts)}
        if live == "running":
            running[identity] = service
    if running:
        for line in docker(
            "stats",
            "--no-stream",
            "--no-trunc",
            "--format",
            "{{.ID}} {{.CPUPerc}} {{.MemPerc}}",
            *running,
        ):
            identity, cpu, memory = line.split()
            if identity in running:
                rows[running[identity]].update(
                    cpu=float(cpu.rstrip("%")), memory=float(memory.rstrip("%"))
                )
    return {"timestamp": time.time(), "services": rows}


if __name__ == "__main__":
    data = snapshot(os.environ.get("COMPOSE_PROJECT_NAME", "playerpro-stand"))
    directory = Path(__file__).parent / "runtime"
    directory.mkdir(exist_ok=True)
    with NamedTemporaryFile(dir=directory, mode="w", delete=False) as out:
        json.dump(data, out)
        temporary = Path(out.name)
    temporary.chmod(0o644)
    temporary.replace(directory / "containers.json")
