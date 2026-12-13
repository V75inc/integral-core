# Review an App's proposed profile capabilities

This is an offline authoring check. Use the App's own operational model. Run
from `backend` in the project environment.

```sh
python -m scripts.review_profile_capabilities /path/to/operational-model.yaml --context public
python -m scripts.review_profile_capabilities /path/to/operational-model.yaml --context public --select options --select choose
```

The second command assumes a query named `options` and a skill named `choose`.
Start with an empty selection. Each dependency must be explicitly selected.
The report lists the audience, keys, dependencies and invocation modes. The
selection digest covers the YAML bytes (including the package version),
context and requested set. Recheck after edits. This digest covers neither
other bundle files nor current installation, requester or grant state.

## What to declare

Use the [App extension contract](../platform/extension-contract-v1.md) for
the underlying App. In a proposed authoring copy only, declare the audience
on the operation or query **and** its exact App tool. The tool must cover
every intended context. Legacy omissions mean internal. Internal profiles
may select Internal and Hybrid. Public profiles may select Public and Hybrid.
A raw tool is never a standalone selectable operation.

- Use matching closed object inputs on operation and tool, a closed result,
  a declared policy action and a concrete App handler. The check accepts a
  conservative subset of schemas. It does not certify handler behaviour,
  public data suitability or complete schema correctness.
- For commands declare App action authorization and idempotency support.
  The command defaults to staged review. An explicit `agent_invocation: direct`
  requests unattended invocation subject to all applicable Core controls.
  It cannot override a policy review requirement or confer an actor grant.
- Use a visible declarative skill with a template and explicit dependency
  lists, including empty lists where appropriate. For example, given a
  Hybrid query named `options` and its compatible tool, this public skill
  requires the query to remain selected and authorized.

```yaml
key: choose
audience: public
kind: declarative
prompt_template: skills/choose/SKILL.md
required_operations: [options]
required_skills: []
```

Unknown, cyclic, ambiguous and incompatible dependencies fail review.
The shared selection rule intersects current eligibility, selections and
omissions and then checks the dependency tree. The existing typed read host
also checks fresh grants before disclosure and invocation. It accepts only
a read contract and refuses an offline plan.

## Where this stops

The report always returns `activation_supported: false`. The check performs
no registration, package installation, signing, grant or handler invocation.
The normal compiler still refuses explicit executable audience metadata.
The [signed static read picker](STATIC_READ_PREVIEW.md) is private. The
settings API identifies the current public mode as `text_only`.

A future execution path requires an independently reviewed profile-bound
principal, narrowly delegable current operation authority, verified requester
and resource binding, scoped confirmation where required, and Core checks
at effect and result release. Recheck every nested call, record attribution
and deduplicate retries with a durable safe receipt. Keep existing approval,
screening, channel and retention requirements. A workspace administrator
cannot activate this by editing a description or selecting a direct command.
