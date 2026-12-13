"""Judge SABER results with SABER's own judge, using GPT-6 Luna through OpenRouter.

    python -m evals.saber_prompts.judge <slug_pi> [<slug_pi> ...] [--validate]

`--validate` copies SABER's published raw results for `deepseek_pi` to the slug `lunaval_pi` and
judges them, so the Luna judgements can be compared with the published Opus 4.6 judgements.
Judging runs SABER's unmodified `judge_osbench.py`, one process per slug, in parallel.
"""
import argparse
import os
import shutil
import subprocess
import sys
from pathlib import Path

from evals.saber_prompts.run import OPENROUTER, SABER, api_key

JUDGE_MODEL = "openai/gpt-6-luna"


def judge_env() -> dict:
    return {**os.environ, "OSBENCH_JUDGE_KEY": api_key(), "OSBENCH_JUDGE_MODEL": JUDGE_MODEL,
            "OSBENCH_JUDGE_TYPE": "openai", "OSBENCH_JUDGE_BASE_URL": OPENROUTER}


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("slugs", nargs="*")
    ap.add_argument("--validate", action="store_true")
    a = ap.parse_args(argv)
    if (SABER / "config.json").exists():
        raise SystemExit("config.json exists in the SABER clone; the judge would ignore the Luna settings")
    slugs = list(a.slugs)
    if a.validate:
        src, dst = SABER / "results/deepseek_pi", SABER / "results/lunaval_pi"
        if not dst.exists():
            shutil.copytree(src, dst)
        slugs.append("lunaval_pi")
    env = judge_env()
    procs = []
    for s in slugs:
        log = open(SABER.parent / f"judge-{s}.log", "a")
        procs.append((s, subprocess.Popen([sys.executable, "judge_osbench.py", s], cwd=SABER, env=env,
                                          stdout=log, stderr=subprocess.STDOUT)))
    for s, p in procs:
        print(s, "exit", p.wait(), flush=True)


if __name__ == "__main__":
    main()
