"""Install original condition modules in a private producer copy, without launching it."""

import json
import shutil
import uuid
from pathlib import Path

from experiments.n11 import experiment_scenarios as scenarios

from .producer_copy import REVISION, copy_producer, patch


def stage_conditions(root):
    n11 = copy_producer(root) / "n11"
    modules = n11 / "experiment_scenarios"
    modules.mkdir()
    for name in ("__init__", "clean", "identity_delay", "cpu_pressure"):
        shutil.copy(Path(scenarios.__file__).with_name(name + ".py"), modules)
    native = n11 / "native"
    protocol = native / "condition_protocol.py"
    patch(
        protocol,
        "CONDITIONS=('no_injected_fault','owned_identity_delay','owned_cpu_pressure')",
        "from scripts.research.n11.experiment_scenarios import CONDITIONS, "
        "condition_variant as settings",
    )
    patch(
        protocol,
        """delay_us=34000 if condition=='owned_identity_delay' else 0,
                pressure_workers=2 if condition=='owned_cpu_pressure' else 0""",
        "**settings(condition)",
    )
    patch(
        native / "condition_observation.py",
        """            if self.variant['pressure_workers']:
                pressure=self.pressure.start()
            else:
                self.registry()
                pressure=dict(workers=0,maximum_active_ns=20000000000,child_failsafe_ns=40000000000,
                              identities=[],intent_sha256=None,allocation_cores=2)""",
        """            from scripts.research.n11.experiment_scenarios import scenario
            pressure=scenario(self.condition).start_pressure(self)""",
    )
    variants = {name: scenarios.condition_variant(name) for name in scenarios.CONDITIONS}
    js = n11 / "protocols/conditionProtocol.mjs"
    patch(
        js,
        "export const CONDITIONS=Object.freeze(['no_injected_fault',"
        "'owned_identity_delay','owned_cpu_pressure']);",
        "const variants="
        + json.dumps(variants)
        + ";\nexport const CONDITIONS=Object.freeze(Object.keys(variants));",
    )
    patch(
        js,
        "delay:condition==='owned_identity_delay'?34000:0,"
        "pressureWorkers:condition==='owned_cpu_pressure'?2:0",
        "delay:variants[condition].delay_us,pressureWorkers:variants[condition].pressure_workers",
    )
    # Bind the verified base and retain the copied tree's actual source inventory.
    patch(
        n11 / "acquisition/conditionObservation.mjs",
        "execFileSync('git',['rev-parse','HEAD'],{cwd:runtime,encoding:'utf8'}).trim()",
        repr(REVISION),
    )
    return root


if __name__ == "__main__":
    directory = Path("local") / ("conditions-" + uuid.uuid4().hex)
    directory.mkdir(mode=0o700)
    print(stage_conditions(directory.resolve()))
