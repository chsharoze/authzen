# Single-use approvals: draft wording and tests

Joint draft for openid/authzen#737, for discussion. First text by @chsharoze, for joint work with @Dimchik1990, who has not reviewed it yet. It is not a working group document.

Built on the three rules by @Dimchik1990 and the December test results in that thread. It can sit in the base profile or in a companion (#740). All names are provisional. Section 8 lists what goes beyond the thread.

Drafted with AI assistance; reviewed and edited by @chsharoze.

## 1. What it does

A single-use approval supports at most one approval-dependent permit. Single use is a count, not a scope: Approval Scope still decides which evaluations the approval covers. It limits what the PDP permits. It does not promise one execution at the resource.

A permit **rests on** an approval when the PDP would deny the same request without it.

An **attempt** is one intended use of one approval. A repeat of the same request in the same attempt can get its permit again, for example after a lost response, and still counts as the one use. The PDP cannot tell such a repeat from a PEP that runs the operation twice under one attempt.

Sections 2 and 5 are the extension. Sections 3 and 4 say how the Access Request and Approval Profile uses it.

## 2. Members

| Member | Location | Direction | Processing |
|---|---|---|---|
| extension identifier | request `context.supported_mandatory_extensions` | PEP to PDP | the opt-in |
| `approval_attempt` | request `context` | PEP to PDP | Sections 4 and 5 |
| `single_use` | `context.approval` of a permit | PDP to PEP | mandatory-to-understand |
| `single_use` | `approval` in the Approval Result | service to PEP | advisory |
| `prior_approval` | `context` of an Access Request submission | PEP to service | Section 3 |

`single_use` has the value `true`. An adopting PEP treats a permit with any other value as a denial. On a denial the member is ignored. A permit without it does not rest on a single-use approval. In the Approval Result it only informs the PEP.

`approval_attempt` is a non-empty string. It sits beside `context.approval`, not inside it, because the PEP has to return the `approval` object unchanged. It is not authorization-relevant Context.

`prior_approval` is an object with `id`, the earlier `approval.id`, and `outcome`: `unknown`, `completed` or `not_executed`.

In a batch, a per-evaluation `context` replaces the default one, so it carries its own opt-in and attempt identifier.

The opt-in, the attempt identifier and the response MUST be authenticated and integrity-protected, as the transport binding provides.

A permit can carry `single_use` together with members of other extensions, such as obligations. The PEP honors it only if it can follow all of them. If it cannot, it treats the permit as a denial, and the approval stays consumed for this attempt.

## 3. Access Request Service

**Issuing.** The service MUST NOT issue a single-use approval unless every PDP that is meant to accept it enforces Section 5 against the same record of use. The record of use MUST exist, as unused, before the Approval Result is returned. The Approval Result MUST carry `single_use`.

The effect of a single-use approval MUST NOT be a grant or entitlement that lets the PDP permit without the approval. Otherwise nothing would be used up. A backing grant is allowed where policy requires both the grant and the approval.

**Repeated requests.** The service MUST give `prior_approval`, and a consumed `approval.id` that the PDP bound into the denial, to whoever decides the new request. It MUST present the outcome as an unverified statement by the PEP. A missing or unrecognized `outcome` means `unknown`.

## 4. PEP

By listing the extension identifier, the PEP commits to this section.

1. It MUST create the attempt identifier before the first evaluation that presents the approval for that use, and store it durably with the operation. It MUST NOT take the identifier from a PDP response, which can be lost, or derive it from the request content alone, because two approved uses can have identical content.
2. It MUST send the opt-in and an attempt identifier with every evaluation that presents an approval.
3. When it evaluates again for the same use, also after a restart or a handoff, it MUST send the same identifier. It MUST use a new one for each other use and each other approval, also within a batch.
4. A handoff MUST pass on the attempt identifier, the `approval.id` and what is known about the outcome. A worker that receives an operation without them treats the outcome as unknown and creates a new identifier.
5. It MUST NOT present an approval that is marked `single_use` to a PDP unless it knows, from the PDP's metadata or by configuration, that the PDP enforces this extension. An older PDP would ignore the restriction and keep permitting.
6. A permit marked `single_use` is a decision for that attempt only. The PEP MUST NOT cache it or apply it to another operation.
7. A repeated permit recovers the decision. It MUST NOT be treated as permission for a second execution. Section 6 describes how to continue safely.
8. When it submits a new Access Request for an operation that it may already have executed under a single-use approval, it MUST include `prior_approval`. If it does not know the outcome, it says `unknown`. This also applies when a denial told it to use `request`, and when the earlier approval has expired and is no longer presented.

## 5. PDP

The PDP MUST take the single-use property from trusted state or integrity-protected approval material. A request member, or its absence, never changes it.

The rejection rules of Approval Verification apply first. If the PDP then permits without the approval, it returns an ordinary permit and nothing is consumed. Otherwise, for a single-use approval, the first row that matches applies. The PDP MUST send the `next_action` shown.

| # | Case | Result | `next_action` |
|---|---|---|---|
| 1 | The approval has expired, or was revoked, cancelled or superseded | deny, `approval_expired` | `request` |
| 2 | The request is outside the approval scope | deny, `out_of_scope` | `request` |
| 3 | Only the backing grant is missing | deny, `grant_pending` | `retry` |
| 4 | Current policy denies even with the approval | deny, `policy_denied` | `none` |
| 5 | The PEP has not opted in, or sent no valid attempt identifier, or the PDP has no record of use to enforce with | plain core DENY | not sent |
| 6 | The record of use is missing or cannot be reached, or its state is not certain | deny, `approval_state_unavailable` | `retry` |
| 7 | The approval was consumed by another attempt, or by this attempt for a different request | deny, `approval_consumed` | `request` |
| 8 | The approval is unused | consume it, permit with `single_use` | |
| 9 | The approval was consumed by this attempt for the same request | permit with `single_use`, nothing new is consumed | |

- With `request`, the denial carries a fresh `context.access_request`. If the access is not eligible for a new request, the PDP sends `none` without it.
- With `retry`, it carries `retry_after`. The PEP retries with the same attempt identifier and stops when the approval expires.
- The plain core DENY of row 5 carries no reason code, no member of this extension and no `context.access_request`. Otherwise the PEP could ask for a new approval again and again.
- When a requestable denial concerns an approval that was consumed, whatever the reason code, the PDP SHOULD bind the consumed `approval.id` into the denial-binding material. The approver then sees the earlier use even if the PEP leaves it out.

**One atomic step.** Rows 6 to 9, together with a second check of row 1, are one atomic step against one durable record per approval, shared by every PDP that can accept it. The record holds the winning attempt and its request. The result MUST be the same as if all evaluations and all revocations of that approval happened one at a time. A revocation therefore has to be written to the same record, or be ordered with the step by the same lock. If it commits before the step does, the step denies, for a first use and for a repeat. The consumption MUST be durable before the permit is returned.

Reading the status first and recording the use later does not meet this rule. A serializable transaction alone may not meet it either: if the revocation is written elsewhere, the database can order the permit before it.

**Same request.** Two requests are the same when their Subject, Resource, Action and authorization-relevant Context are equal under Structural Comparison, applied as for exact-match scope.

**What consumes.** Only row 8 consumes. If the consume step ends with an unknown result, the PDP answers as in row 6, and the approval may already be consumed. A retry with the same attempt identifier resolves it either way. The approval stays consumed if the response is lost. A Search MUST NOT rely on a single-use approval. The PDP MUST NOT answer from a decision cache with a permit that rests on one.

**Keeping the record.** The PDP MUST be able to recognize a consumed approval, its attempt and its request at least until the authoritative expiry plus the largest clock skew the deployment allows. A missing record is never read as unused. After a restore from a copy, the PDP MUST answer as in row 6 until the deployment has established that no consumption is missing. The PDP cannot detect an old copy by itself.

## 6. Executing safely (guidance, no requirements)

The PDP cannot see whether an operation ran. These points extend the security consideration in #759.

- After a repeated permit, run the operation only if the resource treats the repeat as the same operation, or if no earlier execution was sent and no earlier worker can still send one. An idempotency key that stays the same for one attempt and differs between attempts gives the first.
- Two workers can hold a permit for the same attempt. Let a worker claim the execution in one atomic and durable step before it runs. If work can move to another worker, the resource or provider has to check the current owner when it accepts the operation.
- An unknown outcome belongs to the operation. It stays when the task, the attempt, the approval or the worker changes. No visible effect yet does not resolve it.
- A new approval does not resolve it either. It records that someone accepted the risk of a second effect, knowingly if they were told.

## 7. Registrations and open decisions elsewhere

To register: the extension identifier; `single_use`, `approval_attempt` and `prior_approval`; the reason codes `approval_consumed` and `approval_state_unavailable`; and a PDP capability that says Section 5 is enforced.

- **#740:** base or companion, and whether `single_use` shares the response-side `approval` object with the per-decision expiry. The base profile treats members of that object as advisory today, so it has to allow a mandatory one.
- **#802:** the general plain-DENY rule and the registry for member names. Until it lands, row 5 states the rule itself.
- **Opt-in and scope matching:** Obligations Core says that a binding such as `binding_hash` covers `supported_mandatory_extensions`. If a PEP adds the opt-in only after the approval, exact match can then fail. Until this is settled, a PEP that adopts this extension should send the same opt-in on the evaluation that is first denied and on every one after it.
- **#742:** makes `next_action` required, removes the defaults of the reason codes, and adds `approval_revoked`. The table already states each `next_action`. Row 1 and tests A7 to A9 then use `approval_revoked` for revocation.
- **#756:** makes the actor part of the comparison. A handoff to another agent is then outside exact-match scope and needs a new approval and a new attempt identifier.

## 8. Beyond the thread

These are proposals that #737 has not discussed in this form:

1. the members `approval_attempt` and `prior_approval`, with the three outcome values;
2. the rule that a grant may not let the PDP permit without the approval;
3. the PEP's check that the PDP enforces the extension;
4. the order of the rows in Section 5;
5. binding the consumed `approval.id` into the denial, although carrying it on the new request was agreed;
6. the rules on Search, decision caches and restored copies.

Open questions:

1. Should a repeated permit say that it is a repeat? A worker that lost its own record would then know that a permit was given before.
2. If the earlier outcome is unknown, may a policy approve the new request, or must a person decide?
3. @Dimchik1990 wrote that a new attempt needs a new approval, also after the provider has excluded the old worker. This text lets the same attempt continue under its approval. Is that what the group wants?

## 9. Tests

**Status.** The PDP tests A1 to A30 pass on a small model that was written together with this text, so they show that the rules and the tests agree, not that an independent implementation works. The model has no real Search or decision cache, so A27 and A30 are weak. A search through every order of events, and races on PostgreSQL, found no order that breaks the atomic step, and they do catch planted mistakes. The code is in [`model/`](model/). The tests in part B have not been run.

Where they apply, check three things: how many effects landed, which identifier came back and which writer committed (@kkrlstrm). Unless a test says otherwise, the approval is valid and unused, the request is in scope, policy permits with the approval, and the PEP has opted in.

### A. PDP

| # | Case | Expected |
|---|---|---|
| A1 | One attempt, one evaluation | permit with `single_use`, one consumption |
| A2 | Same attempt, same request again | permit again, still one consumption |
| A3 | Two attempts race on one approval, on two PDP replicas (extends @suirindo's local race) | one permit, one `approval_consumed` with `request` and a fresh `access_request` |
| A4 | Same attempt, changed request, exact-match scope | `out_of_scope` |
| A5 | Same attempt, changed request, both inside a broader scope | `approval_consumed` |
| A6 | Two approvals for two identical purchases, two attempts, then a repeat of the first (@kkrlstrm, @suirindo) | each approval is consumed once; the repeat gets the first one's permit |
| A7 | Pause after the status is read, commit a revocation, continue; first use and repeat (@jw-ond) | no permit |
| A8 | As A7, but the revocation has to wait for the step to end | permit; the next repeat gets `approval_expired` |
| A9 | Revoked after the permit, then repeat | `approval_expired` |
| A10 | Policy changes to deny after the permit, then repeat | `policy_denied` |
| A11 | Consumed by another attempt, and policy denies | `policy_denied`, not `approval_consumed` |
| A12 | The PDP's expiry is earlier than the PEP's `approved_until`; repeat in between | `approval_expired` |
| A13 | Record of use unreachable, later reachable | `approval_state_unavailable`, then a permit for the same attempt |
| A14 | The consume step times out, once with and once without a commit; same attempt again | `approval_state_unavailable`, then a permit; one consumption in both runs |
| A15 | A replica fails right after its permit; another attempt on another replica | `approval_consumed` |
| A16 | The record of use is missing | `approval_state_unavailable`, no permit |
| A17 | The record of use was restored from a copy, and nobody has confirmed that it is complete | `approval_state_unavailable`, no permit |
| A18 | Consumed; another attempt after the expiry, inside the allowed skew | `approval_expired` or `approval_consumed`, never a permit |
| A19 | No opt-in | plain core DENY without `access_request`; approval unused |
| A20 | The attempt identifier is missing, empty or not a string | as in A19 |
| A21 | No opt-in, approval expired | `approval_expired` |
| A22 | Policy permits without the approval | permit without `single_use`; nothing consumed |
| A23 | The same attempt identifier with two approvals | each approval is decided on its own |
| A24 | The request says that the approval is reusable, or leaves the property out | no effect, still single use |
| A25 | A PDP that recognizes the property but is configured without a record of use | plain core DENY |
| A26 | A batch with two attempts on one approval, each with its own `context` | one permit, one `approval_consumed` |
| A27 | A Search that only the approval would satisfy | not in the results; approval unused |
| A28 | Consumed by another attempt; the access is not eligible for a new request | `approval_consumed`, `none`, no `access_request` |
| A29 | Policy requires the approval and a grant; the grant is missing, then present | `grant_pending` with `retry` and nothing consumed; then a permit |
| A30 | A decision cache is on; the same request comes from another attempt | `approval_consumed` |

### B. PEP, service and deployment

| # | Case | Expected |
|---|---|---|
| B1 | A permit was used; the same operation is wanted again later | the PEP does not reuse the permit |
| B2 | `single_use` with a value other than `true` | the PEP treats the permit as a denial |
| B3 | Outcome unknown, then a denial with `request` (@Dimchik1990) | the new Access Request has `prior_approval` with `unknown`, and whoever decides sees it |
| B4 | Outcome unknown, and `approved_until` passes at the PEP | the PEP no longer presents the approval; after a fresh requestable denial, the new Access Request is as in B3 |
| B5 | `prior_approval` without `outcome`; or with `not_executed` | shown as `unknown`; shown as the PEP's unverified statement |
| B6 | The PEP leaves `prior_approval` out, but the denial binds the consumed `approval.id` | whoever decides still sees the earlier approval |
| B7 | `approval_state_unavailable` until the approval expires | same attempt identifier on each retry; the PEP stops at expiry |
| B8 | An approval marked `single_use`, and a PDP that does not advertise the extension | the PEP does not present the approval |
| B9 | Restart or handoff after the permit | the same attempt identifier, and the outcome is `unknown` unless it is known |
| B10 | A permit with `single_use` and an obligation that the PEP cannot follow | treated as a denial; the approval stays consumed for this attempt |
| B11 | An approval whose grant alone would let the PDP permit | the service does not issue it as single-use |
| B12 | A6 against a resource that takes the attempt identifier as its idempotency key | two effects; results 1, 2, 1 |
| B13 | Handoff while the old worker can still act, with a provider that checks the owner (@Poke-nushi, @suirindo) | at most one effect. If the old worker committed before the handoff, its effect stands; otherwise only the new worker writes |
| B14 | Two workers hold a permit for the same attempt and use an atomic claim | one claim succeeds, at most one effect |
