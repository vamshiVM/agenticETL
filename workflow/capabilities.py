"""Tool input capabilities declared by operation rather than by prompt text."""

INPUTS = {
    "profile": ("frames",),
    "inspect_schema": ("frames",),
    "inspect_mapping": ("frames",),
    "inspect_duplicates": ("frames",),
    "inspect_references": ("frames",),
    "inspect_missing": ("profiles",),
    "inspect_types": ("frames",),
    "approve_mapping": ("frames",),
    "inspect_rules": ("prepared",),
    "inspect_updates": ("prepared",),
    "validate": ("prepared",),
    "aggregate": ("prepared",),
    "load": ("prepared",),
    "reconcile": ("prepared", "targets"),
    "report": ("prepared", "targets"),
}


class ScopedInputs:
    def __init__(self, tool, available, on_access):
        self.tool = tool
        self.allowed = frozenset(INPUTS.get(tool, ()))
        self.values = {key: available[key] for key in self.allowed if key in available}
        self.on_access = on_access

    def __getitem__(self, name):
        allowed = name in self.allowed
        self.on_access(name, allowed)
        if not allowed:
            raise PermissionError(f"{self.tool} cannot access {name}")
        if name not in self.values:
            raise ValueError(f"Missing authorized input {name}")
        return self.values[name]

