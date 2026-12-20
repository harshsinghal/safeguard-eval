#!/bin/sh
# Build the guard models' own Python environments on this machine from the package lists recorded by
# the StepGuard study, and restore that study's data. Nothing is installed system-wide and no model
# runs here. Usage: sh evals/guard_configuration/setup_local.sh [work/guard-configuration]
set -u
ROOT=${1:-work/guard-configuration}
RT=reports/stepguard-native/runtime
mkdir -p "$ROOT/envs" "$ROOT/stepguard-state"
export HF_HUB_DISABLE_PROGRESS_BARS=1 UV_LINK_MODE=copy
status=0
for spec in clefenv:3.12 policyenv:3.12 kevenv:3.12 vllmenv:3.10; do
  env=${spec%%:*}; py=${spec##*:}
  if [ -x "$ROOT/envs/$env/bin/python" ] && [ -f "$ROOT/envs/$env/.complete" ]; then echo "$env: already built"; continue; fi
  echo "== $env (python $py) $(date -Is)"
  uv venv --quiet --python "$py" "$ROOT/envs/$env" &&
  uv pip install --quiet --python "$ROOT/envs/$env/bin/python" --index-strategy unsafe-best-match \
     --extra-index-url https://download.pytorch.org/whl/cu128 -r "$RT/$env-freeze.txt" &&
  touch "$ROOT/envs/$env/.complete" && echo "$env: ok" || { echo "$env: FAILED"; status=1; }
done
# The extra PyTorch index makes uv pick a CUDA 12 build of torchaudio next to a CUDA 13 torch, and the
# server then fails to start. The recorded environment used the plain PyPI build.
[ -x "$ROOT/envs/vllmenv/bin/python" ] && uv pip install --quiet --python "$ROOT/envs/vllmenv/bin/python" \
  --reinstall-package torchaudio --no-deps --default-index https://pypi.org/simple "torchaudio==2.11.0"
echo "== StepGuard data $(date -Is)"
if [ -d "$ROOT/stepguard-state/splits" ] || ls "$ROOT/stepguard-state"/*.jsonl >/dev/null 2>&1; then echo "data: already restored"
else PYTHONPATH=. uvx --quiet --with numpy --with scikit-learn python -m evals.stepguard.data --state "$ROOT/stepguard-state" && echo "data: ok" || { echo "data: FAILED"; status=1; }
fi
echo "== done status=$status $(date -Is)"
exit $status
