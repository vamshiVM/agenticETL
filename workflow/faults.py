class InjectedFailure(RuntimeError):
    pass


class Fault:
    kinds = frozenset({
        "missing_source", "corrupted_csv", "unnecessary_delegation", "database_connection_failure",
        "database_error", "partial_load_failure", "tool_failure", "tool_timeout", "missing_handoff",
        "incomplete_handoff", "nested_handoff", "context_corruption", "nested_context",
        "missing_context_read", "agent_exception", "agent_timeout", "openai_failure", "malformed_output",
        "cross_agent_profile", "repeated_retrieval", "non_progressing_loop", "conflicting_output",
        "checkpoint_restore_failure", "incorrect_order",
    })

    def __init__(self, specification=None):
        self.specs = specification if isinstance(specification, list) else [specification or {}]
        for spec in self.specs:
            if not isinstance(spec, dict):
                raise ValueError("Fault configuration must be an object")
            if spec.get("enabled") and (spec.get("failure_type") not in self.kinds or not spec.get("target")):
                raise ValueError("Enabled faults require a supported failure type and target")
            trigger = spec.get("trigger", {})
            if not isinstance(trigger, dict):
                raise ValueError("Fault trigger must be an object")
            attempts = trigger.get("fail_first_n_attempts", spec.get("fail_first_n_attempts", 1))
            batch = trigger.get("batch_number")
            if type(attempts) is not int or attempts < 1 or (batch is not None and (type(batch) is not int or batch < 1)):
                raise ValueError("Fault attempt and batch limits must be positive integers")

    def matches(self, target, kind, attempt=0, batch=None):
        return any(self.matches_spec(spec, target, kind, attempt, batch) for spec in self.specs)

    @staticmethod
    def matches_spec(spec, target, kind, attempt, batch):
        trigger = spec.get("trigger", {})
        batch_number = trigger.get("batch_number")
        first = trigger.get("fail_first_n_attempts", spec.get("fail_first_n_attempts", 1))
        return (spec.get("enabled", False) and spec.get("target") == target
                and spec.get("failure_type") == kind and attempt < first
                and (batch_number is None or batch_number == batch))

    def raise_for(self, target, kinds, attempt=0, batch=None):
        for kind in kinds:
            if self.matches(target, kind, attempt, batch):
                if "timeout" in kind:
                    raise TimeoutError(f"Configured timeout at {target}")
                raise InjectedFailure(f"Configured failure at {target}")

