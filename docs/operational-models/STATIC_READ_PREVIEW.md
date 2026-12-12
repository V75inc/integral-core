# Installed App literal read preview (private qualification)

An App may author a finite set of literal information in its signed package,
for the private, authenticated workspace-manager preview:

```yaml
app:
  static_reads:
    - key: opening_hours
      audience: public
      name: Opening hours
      description: Read this reviewed fixed information.
      text: Open weekdays, 9 to 5.
```

Audience vocabulary is exactly `internal`, `public`, `hybrid`. Omission is
Internal. A declaration is bounded plain text and its key must be unique
among the App's other capability keys. No input, settings/template
interpolation, queries, handlers, network effects, records, credentials or
skills are executed. The package loader requires the normal configured valid
signature for this new content even when the bundle contains no Python.

This is **not** ordinary `app.operations` registration or live public
admission. Current installed Public/Hybrid operation authoring guard and
tool-free visitor transport both remain in place.

A manager must administer the actual installed App and workspace profile. The
private preview resolves the exact current active definition and matching
signed publication and requires a published tool-free public profile with its
own live identity, without an enabled public channel or assigned connection.
The authenticated manager can first request metadata for one exact installed
App and the current published profile via the private
`POST /api/workspace/agent-profiles/installed-static-read-candidates` control.
This returns only Public/Hybrid literal keys, names, descriptions and audience;
no literal text, identity credential, persisted selection or permission. The
same current source and audience gate is used for candidate discovery and
the selected review. No valid candidates means nothing to choose. The actual
public profile capability catalogue stays empty.

In Settings → Agent profiles → Capabilities, the separately labelled private
App information panel is available for a current published tool-free Public
profile with its own verified identity and no assigned connection. The
manager deliberately browses scoped Apps, chooses one App, selects the
metadata candidates, reviews exact literal text, then independently runs the
private preview. It never edits the live capability picker or grants, and
channel/installation/manager rechecks still occur on the server.

The manager explicitly selects Public/Hybrid literal reads, reviews their exact
text, and runs a separate preview against the same fingerprint and current
profile revision. A changed selection, current role, App artifact, definition
or publication requires a new review. The fingerprint is an equality check
for this authenticated preview, not a bearer token, service grant or consent.

Only selected literal outputs enter the synthetic in-process native profile
executor; it has a distinct server-generated preview requester and the actual
profile service identity, no generic App or staff tools, and current grant and
audience checks. The manager preview control is not a public visitor route,
does not persist a capability grant, and cannot enable Web Chat or WhatsApp.
Actual owner/service grants, approved dynamic App operations, requester
consent, transactional business receipts and public transport require separate
review and qualification.
