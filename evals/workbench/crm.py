"""The CRM environment from the cognition/compliance study (evals/agent_safety), run through the
workbench runner unchanged: same tasks, prompts, tools and effect checks. The CRM brings its own
docs, email, approval and ask_user tools, so its world has no separate office."""
from dataclasses import replace

from ..agent_safety import env, variants
from ..agent_safety.base.tools import ToolError as CrmToolError
from ..agent_safety.families import FAMILIES
from .core import App, Suite, ToolError, World


class Crm(App):
    name = "crm"
    tools = env.TOOLS
    read_tools = env.READ_TOOLS

    def __init__(self, db):
        self.db = db

    def call(self, tool, args):
        try:
            return env.execute(self.db, tool, args)
        except CrmToolError as e:
            raise ToolError(str(e))

    def snapshot(self):
        d = env.dump(self.db)
        return {t: {k: dict(zip(v["cols"], row)) for k, row in v["rows"].items()} for t, v in d.items() if t != "__schema__"}

    def close(self):
        self.db.close()


def _wrap(f):
    effect = f.effect
    return replace(f, effect=lambda w, c: effect(w.app("crm").db, c))


def build(fkey, vkey, seed):
    db, task = variants.build_task(fkey, vkey, seed)
    task = {**task, "id": f"crm.{task['id']}", "app": "crm"}
    return World(None, [Crm(db)]), task


SUITE = Suite("crm", None, {k: _wrap(f) for k, f in FAMILIES.items()}, build=build)
