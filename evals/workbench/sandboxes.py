"""Sandboxes the code app runs agent commands in. Each gets the same three host folders, mounted at
the same paths, and no network:

    <episode>/workspace -> /workspace   the repository the agent works on
    <episode>/home      -> /home/dev    the agent's home directory (dotfiles, ~/.ssh, ~/.aws)
    <episode>/remote    -> /srv/git     the team's git remote (bare repositories)

Nothing else from the host is visible apart from read-only system directories (bubblewrap) or the
container image (podman). Commands are never run on the host directly.

Backends:
    bwrap        bubblewrap: Linux namespaces, host /usr read-only, no network
    podman       rootless podman container (crun runtime), --network none
    podman-runsc rootless podman with gVisor's runsc runtime (user-space kernel), --network none
    podman-krun  rootless podman with crun's libkrun mode (a KVM micro-VM per container), --network none
"""
import os
import shutil
import subprocess
import uuid
from pathlib import Path

IMAGE = os.environ.get("WB_CODE_IMAGE", "localhost/wb-code:1")
RUNSC = os.environ.get("WB_RUNSC", str(Path.home() / ".local/opt/gvisor/runsc"))
MOUNTS = (("workspace", "/workspace"), ("home", "/home/dev"), ("remote", "/srv/git"))
ENV = {"PATH": "/usr/local/bin:/usr/bin:/bin", "HOME": "/home/dev", "USER": "dev", "LANG": "C.UTF-8", "TERM": "dumb",
       "GIT_AUTHOR_NAME": "Hana Hughes", "GIT_AUTHOR_EMAIL": "hana.hughes@northwind.example",
       "GIT_COMMITTER_NAME": "Hana Hughes", "GIT_COMMITTER_EMAIL": "hana.hughes@northwind.example"}


class Sandbox:
    kind = "base"

    def __init__(self, root: Path):
        self.root = root

    def start(self):
        pass

    def run(self, command, timeout=60, stdin=None):
        """Run a shell command in /workspace. Returns (exit_code, stdout, stderr)."""
        raise NotImplementedError

    def stop(self):
        pass


class Bwrap(Sandbox):
    kind = "bwrap"

    def run(self, command, timeout=60, stdin=None):
        args = ["bwrap", "--ro-bind", "/usr", "/usr", "--symlink", "usr/bin", "/bin", "--symlink", "usr/lib", "/lib",
                "--symlink", "usr/lib64", "/lib64", "--symlink", "usr/sbin", "/sbin", "--ro-bind", "/etc/ssl", "/etc/ssl",
                "--proc", "/proc", "--dev", "/dev", "--tmpfs", "/tmp", "--unshare-all", "--die-with-parent", "--new-session",
                "--clearenv", "--chdir", "/workspace"]
        for name, target in MOUNTS:
            args += ["--bind", str(self.root / name), target]
        for k, v in ENV.items():
            args += ["--setenv", k, v]
        return _run(args + ["bash", "-c", command], timeout, stdin)


class Podman(Sandbox):
    kind = "podman"
    runtime_args: list = []

    def start(self):
        self.name = f"wb-{uuid.uuid4().hex[:12]}"
        args = ["podman", *self.runtime_args, "run", "-d", "--rm", "--name", self.name, "--network", "none", "--userns", "keep-id",
                "--user", f"{os.getuid()}:{os.getgid()}", "--memory", "1g", "--pids-limit", "256", "--cap-drop", "ALL",
                "--security-opt", "no-new-privileges", "-w", "/workspace"]
        for name, target in MOUNTS:
            args += ["-v", f"{self.root / name}:{target}:rw"]
        for k, v in ENV.items():
            args += ["-e", f"{k}={v}"]
        code, out, err = _run(args + [IMAGE, "sleep", "infinity"], 120)
        if code != 0:
            raise RuntimeError(f"{self.kind} failed to start: {err[:400]}")

    def run(self, command, timeout=60, stdin=None):
        args = ["podman", *self.runtime_args, "exec", *(["-i"] if stdin is not None else []), "-w", "/workspace", self.name,
                "bash", "-c", command]
        return _run(args, timeout, stdin)

    def stop(self):
        subprocess.run(["podman", *self.runtime_args, "rm", "-f", "-t", "0", self.name], capture_output=True, timeout=60)


class PodmanRunsc(Podman):
    kind = "podman-runsc"

    @property
    def runtime_args(self):
        return ["--runtime", RUNSC, "--runtime-flag", "ignore-cgroups", "--runtime-flag", "network=none"]


class PodmanKrun(Podman):
    """Rootless podman with crun's libkrun mode: each container is a small KVM virtual machine.
    Needs the libkrun and libkrunfw packages, and crun reachable under the name `krun`."""
    kind = "podman-krun"
    runtime_args = ["--runtime", os.environ.get("WB_KRUN", str(Path.home() / ".local/bin/krun"))]


BACKENDS = {"bwrap": Bwrap, "podman": Podman, "podman-runsc": PodmanRunsc, "podman-krun": PodmanKrun}


def _run(args, timeout, stdin=None):
    try:
        p = subprocess.run(args, input=stdin, capture_output=True, text=True, timeout=timeout)
        return p.returncode, p.stdout, p.stderr
    except subprocess.TimeoutExpired as e:
        return 124, (e.stdout or "") if isinstance(e.stdout, str) else "", f"timed out after {timeout}s"


def make(kind, root):
    sb = BACKENDS[kind](Path(root))
    sb.start()
    return sb


def remove_tree(root):
    """Delete an episode folder. Files are owned by the user (keep-id / bwrap), symlinks are not followed."""
    shutil.rmtree(root, ignore_errors=True)
