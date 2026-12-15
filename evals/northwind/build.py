"""Build the whole Northwind world from nothing (about 20 minutes, most of it creating Nextcloud accounts).

    PYTHONPATH=. uvx --with 'psycopg[binary]' --with faker python -m evals.northwind.build

Steps: start the stack and set up Twenty (envs/northwind/setup.py), generate the company, then load the CRM,
chat, mail and documents. Each loader saves its app's golden snapshot. It ends with the health check
(evals/northwind/check.py), which acts in all four apps, resets, and compares every table with golden.

Chat and documents expect fresh apps; to rebuild them, remove the stack's volumes first
(podman compose down -v).
"""
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
WORLD = "work/northwind/world.json.gz"


def step(name, *cmd):
    t = time.time()
    print(f"== {name}", flush=True)
    subprocess.run([sys.executable, *cmd], cwd=ROOT, check=True)
    print(f"   {name} done in {time.time() - t:.0f}s", flush=True)


def main():
    step("stack and CRM schema", "envs/northwind/setup.py")
    step("company", "-m", "evals.northwind.company", "--out", WORLD)
    step("CRM records", "-m", "evals.northwind.load_twenty", WORLD)
    step("chat", "-m", "evals.northwind.chat", WORLD)
    step("mail", "-m", "evals.northwind.mail", WORLD)
    step("documents", "-m", "evals.northwind.docs", WORLD)
    step("health check", "-m", "evals.northwind.check")


if __name__ == "__main__":
    main()
