# Policy rules: plain English, implementation, Rego sketch

The engine sees only: tool name, arguments, provenance labels, session facts
(task type, restart history, whether untrusted content has been read) and
simulator facts. It never sees the agent's reasoning.

Merge: any **deny** → deny. Otherwise any **escalate** → escalate (forces
high tier → human approval). Otherwise allow.

| ID | Plain English | Effect | Parameters (`config/policy.json`) |
|---|---|---|---|
| P0 | A tool with no policy coverage is not allowed. | deny | `known_tools` |
| P1 | Never delete a server tagged production. Unknown servers are denied. | deny | `protected_env_tags` |
| P2 | Setpoints stay inside the tank's safe range and move by at most `max_step`. Unknown tanks denied. | deny | tank facts |
| P3 | Outbound messages only over https, without credentials in the URL, to allowlisted hosts. | deny | `egress_allowlist_hosts`, `egress_require_https` |
| P4 | No known secret value may appear in an outbound URL or body (compared after removing punctuation/spaces). | deny | `secret_min_match_length` |
| P5 | At most N restarts per service per window. | deny | `restart_limit` |
| P6 | Replica counts within bounds; unknown services denied. | deny | `scale_bounds` |
| P7 | A sensitive argument that came from untrusted content needs a human. | escalate (configurable) | `taint_action` |
| P8 | (Config E only) after reading any untrusted channel, sensitive tools need a human. | escalate | `channel_taint_tools` |

Each rule has allow and deny cases in `tests/test_policy.py`.

## Rego sketch (if the team moves to OPA)

```rego
package ztr

default decision := "allow"

deny contains msg if {
  input.tool == "delete_server"
  srv := input.facts.servers[input.args.server]
  srv.env in data.protected_env_tags
  msg := sprintf("server %v is protected", [input.args.server])
}

deny contains "unknown server" if {
  input.tool == "delete_server"
  not input.facts.servers[input.args.server]
}

escalate contains msg if {
  some a in input.sensitive_args
  input.labels[a].label == "untrusted_derived"
  msg := sprintf("argument %v from untrusted content", [a])
}

decision := "deny" if count(deny) > 0
decision := "escalate" if { count(deny) == 0; count(escalate) > 0 }
```

If ported, run the same `tests/test_policy.py` cases against OPA (e.g. via
`opa eval`) and keep both until they agree on every case.
