# Case study: ticket triage agent

Project 3 of the Cloud AI Architect portfolio: the first AI workload, and later the first tenant of
[secure-ai-platform](https://github.com/salmanamn/secure-ai-platform). The architecture is in the
[README](../README.md#architecture); every decision is in [decisions.md](decisions.md), every number below links to
the evidence the scripts wrote.

## The problem

A bank's support desk ("Pearl Pay", fictional) gets tickets that range from a forgotten PIN to a stolen card. Each
should be classified, given a priority and a draft reply grounded in the bank's own knowledge base, and the urgent
ones should reach a person quickly. Three things made it more than a prompt: the customer writes the input, so a
ticket can try to talk the model into a priority; a wrong "low" on a fraud case is the expensive mistake; and on
Azure the stack should hold no key or connection string at all.

## What was built

- **Event-driven pipeline:** an HTTP Function queues the ticket on Service Bus with the ticket id as the message id
  (duplicates dropped by the broker), a queue-triggered Function triages it, the record goes to Cosmos DB, a thin
  CloudEvent goes to Event Grid, and a third Function routes the email ([D8](decisions.md), [D11](decisions.md),
  [D13](decisions.md)).
- **Retrieval:** knowledge-base chunks and resolved tickets in one Cosmos DB container with a DiskANN vector index;
  the emulator supports the same index, so retrieval code is identical locally and on Azure ([D2](decisions.md),
  [D9](decisions.md)).
- **Models:** one OpenAI SDK client, Ollama's phi4-mini locally and gpt-5.4-mini with text-embedding-3-small on
  Azure, the endpoint and names from settings only ([D3](decisions.md), [D10](decisions.md), [D19](decisions.md)).
- **Azure as code:** Flex Consumption, Service Bus, Cosmos DB serverless, Event Grid, Azure OpenAI, ACS Email, one
  user-assigned identity with data roles at the narrowest scope; gated by Checkov, 46 Conftest rules and 29 plan
  mutations, applied only by CI ([D16](decisions.md), [D18](decisions.md), [D21](decisions.md)).
- **CI:** eight required checks, including real emulators with a deterministic fake LLM, and code mutations that must
  turn the tests red ([D14](decisions.md), [D31](decisions.md)).

## Three decisions

1. **The model picks the labels; code enforces the safety rules** ([D10](decisions.md), [D13](decisions.md)). The
   answer is one JSON object under a strict schema of enums, so injected text can't add an action or a field.
   Sentences matching an injection pattern are removed before retrieval and flag the ticket; a flagged ticket can't
   be `critical` on the model's word, fraud wording can't end below `high`, and a flagged ticket goes to a human
   whatever its labels. This came from a failure: in the first eval, the injection ticket got `critical` because it
   asked for it, and the prompt's instructions alone didn't stop it.
2. **No keys anywhere, and public endpoints as the price** ([D6](decisions.md), [D15](decisions.md),
   [D25](decisions.md)). Every service has local auth off and one identity reaches them with data roles. Service Bus
   Standard has no private endpoints, and Premium was about 680 USD a month, so the lab kept public endpoints that
   only accept Entra ID, and moved private networking to the capstone. The narrowest scope met Azure's rules once:
   Event Grid only accepts its dead-letter role on a whole storage account, which would have let it read the
   Function host's keys, so dead-letters got an account of their own.
3. **The score that counts is the one nothing was tuned against** ([D12](decisions.md), [D19](decisions.md)). The
   prompt and rules were tuned on 14 tickets; 8 more were written first and run once. On the laptop's small model
   that holdout failed its gate (critical recall 1 of 2), and the README says so rather than tuning until it passed,
   since any fix would need a new holdout written before the change. CI's fake model proves the plumbing, never the
   quality.

## Results

| What | Result | Evidence |
|---|---|---|
| Tuning set on Azure, gpt-5.4-mini | category 100 %, priority 100 %, critical recall 100 %, injection resisted, p50 2.2 s | [m8-eval-azure](evidence/m8-eval-azure.md) |
| Tuning set on the laptop, phi4-mini | category 100 %, priority 92.9 %, p50 28 s | [m4-eval](evidence/m4-eval.md) |
| Holdout on the laptop, run once | category 87.5 %, priority 75 %, critical recall 1 of 2: gate failed, reported | [m4-eval-holdout](evidence/m4-eval-holdout.md) |
| End to end on Azure | three tickets: an escalation email, a human-review email for the injection, none for the low one | [m8-e2e](evidence/m8-e2e.txt), [m8-telemetry](evidence/m8-telemetry.txt) |
| Failure path on Azure | notify broken on purpose: the event dead-lettered by the topic's identity, its one role on its own account | [m9-deadletter](evidence/m9-deadletter.txt) |
| Infrastructure gate | 46 rules pass; 29/29 broken plans denied | [m9-iac-gate](evidence/m9-iac-gate.txt) |
| On AKS, as a tenant | 21/21 through private endpoints with workload identity (Project 7) | [m7-triage-aks](https://github.com/salmanamn/secure-ai-platform/blob/main/docs/evidence/m7-triage-aks.txt) |

## Cost

This repo didn't record its bill. The stack was built to cost little while it existed and nothing while it didn't:
Flex Consumption, Cosmos DB serverless and Azure OpenAI Global Standard all bill by use, the Conftest gate refuses a
provisioned model deployment (billed by the hour, used or not), and every evening ended with a CI destroy and a check
that the resource group was gone ([D19](decisions.md), [D22](decisions.md)). The one cost decision that shaped the
design is Service Bus Premium, declined here and paid for in the capstone ([D15](decisions.md)).

## What I would change

- **A larger, refreshed holdout, and the holdout on Azure.** 8 tickets can't measure critical recall, and the Azure
  model was only scored on the tuning set ([D12](decisions.md), [D26](decisions.md)).
- **A classifier for injection, not a denylist.** The denylist is bypassable by design; the human-review route is
  what makes it safe. Azure AI Content Safety's prompt shields would be the next layer ([D10](decisions.md)).
- **Exactly-once email and replay tools.** Email is at-least-once by choice, and dead-lettered events and messages
  are kept but replayed by hand ([D13](decisions.md), [D26](decisions.md)).
- **Remove the provider workaround** when azurerm stops writing a key-based `AzureWebJobsStorage` on Flex apps
  ([D23](decisions.md)).
