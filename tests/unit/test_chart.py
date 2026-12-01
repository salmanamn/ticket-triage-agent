"""The Helm chart (D30): what it may never render, read from its templates (the chart job renders them)."""

import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
CHART = ROOT / "deploy" / "chart" / "ticket-triage"
TEMPLATES = {p.name: p.read_text() for p in (CHART / "templates").iterdir()}


@pytest.mark.parametrize("name", sorted(TEMPLATES))
def test_the_chart_never_renders_a_secret_or_a_reachable_service(name):
    text = TEMPLATES[name]
    assert not re.search(r"^kind: Secret\b", text, re.M), "secrets are the platform's (D30)"
    assert "type: NodePort" not in text and "type: LoadBalancer" not in text


def test_every_pod_uses_the_image_by_digest_and_no_api_token():
    helpers = TEMPLATES["_helpers.tpl"]
    assert "{{ .Values.image.repository }}@{{ $digest }}" in helpers
    assert 'regexMatch "^sha256:[0-9a-f]{64}$"' in helpers
    assert "automountServiceAccountToken: false" in helpers
    images = [
        m for name, text in TEMPLATES.items() for m in re.findall(r"image: (.+)", text) if name != "lab-mailpit.yaml"
    ]
    assert images and set(images) == {'{{ include "ticket-triage.image" $root }}'}
    mailpit = TEMPLATES["lab-mailpit.yaml"]
    assert re.findall(r"image: (.+)", mailpit) == ["{{ $image }}"]
    assert 'regexMatch "@sha256:[0-9a-f]{64}$" $image' in mailpit, "Mailpit by digest only (D32)"


def test_the_worker_has_no_replica_count():
    """KEDA owns it: a replicas field would reset the worker on every apply."""
    worker = TEMPLATES["deployment-worker.yaml"]
    deployment = worker.split("---")[0]
    assert "replicas:" not in deployment


def test_the_lab_stub_sends_the_event_grid_system_key():
    """A Functions host in a container checks the webhook key (func start doesn't): the stub sends it, D30."""
    lab = TEMPLATES["lab.yaml"]
    assert '"keyEnv": "NOTIFY_WEBHOOK_KEY"' in lab and "key: host.systemKey.eventgrid_extension" in lab


def test_functions_hosts_have_a_read_only_root_and_a_writable_tmp():
    """D32: the platform's M7 probe ran both hosts with only /tmp writable."""
    helpers = TEMPLATES["_helpers.tpl"]
    pod = helpers[helpers.index('define "ticket-triage.functionsPod"') :]
    assert "readOnlyRootFilesystem: true" in pod
    assert "mountPath: /tmp" in pod and "emptyDir:" in pod and "sizeLimit: {{ $root.Values.tmp.sizeLimit }}" in pod


def test_azure_mode_uses_the_platforms_service_account_and_never_makes_one():
    """D32: the platform creates and annotates the service account (its D41); the chart only names it."""
    for name, text in TEMPLATES.items():
        assert not re.search(r"^kind: ServiceAccount\b", text, re.M), name
    helpers = TEMPLATES["_helpers.tpl"]
    assert "serviceAccountName: {{ $root.Values.azure.serviceAccount }}" in helpers
    assert "automountServiceAccountToken: false" in helpers  # the identity's token is the webhook's own volume
    for name in ("deployment-http.yaml", "deployment-worker.yaml"):
        assert 'azure.workload.identity/use: "true"' in TEMPLATES[name]


def test_key_vault_names_and_aliases():
    """Each key file and setting is read by its vault name (. and _ as -) and keeps its own name as the alias."""
    helpers = TEMPLATES["_helpers.tpl"]
    assert '{{- regexReplaceAll "[._]" . "-" -}}' in helpers
    vault = TEMPLATES["keyvault.yaml"]
    assert vault.count('usePodIdentity: "false"') == 2
    assert vault.count('objectName: {{ include "ticket-triage.vaultName" . }}') == 2
    assert vault.count("objectAlias: {{ . }}") == 2


def test_azure_mode_reaches_only_named_hosts_on_443():
    policies = TEMPLATES["networkpolicies.yaml"]
    cilium = policies[policies.index("kind: CiliumNetworkPolicy") :]
    assert "- matchName: {{ . | quote }}" in cilium and "matchPattern" not in cilium.split("toFQDNs")[1]
    assert cilium.split("toFQDNs")[1].count('port: "443"') == 1


def test_azure_mode_scales_on_the_queue_with_keda_identity():
    worker = TEMPLATES["deployment-worker.yaml"]
    assert "type: azure-servicebus" in worker and "kind: ClusterTriggerAuthentication" in worker
    assert "connectionFromEnv" not in worker and "connection:" not in worker  # no connection string anywhere
