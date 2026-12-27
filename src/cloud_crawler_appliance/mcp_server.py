"""The appliance's MCP server: the tool catalogue of the website proposal, section 16, minus the Full-only tools.

Tool names use the `namespace_action` style Azure MCP uses in `all` mode so a client's allow-list treats both
servers alike. Every tool returns `structuredContent` (a pydantic model) and a concise text `content`, mirroring
Azure MCP's compact structured-output mode. Tool metadata carries `callsAzure: false` (the lab edition's security
suite reads the tool list over the protocol and fails if any tool says otherwise) and `caller`, the caller class.
Every refusal is a `ToolError` whose text starts with a content-free code (`not_found`, `invalid_request`,
`invalid_state`, or an ingestion code) so the caller gets the code and the log gets only the code:

- `model`: tools a chat model may call. Reads, drafts, evidence and proposals. `adr_create` creates `draft` or
  `proposed` decisions only.
- `human`: tools that change an authoritative record and need a person's explicit action (`adr_accept`,
  `review_decide`, and the Full-only `collection_run_azure`). They store only the hash of the actor's object id.
  With sign-in off (the lab default) the caller supplies `actorId`, as before. With Microsoft Entra sign-in on
  (`CC_AUTH_MODE=entra`, ADR 0004) the actor is the `oid` of the validated token: the tool needs a delegated token
  of a person (carrying the configured scope), an app-only token is refused, a typed `actorId` is optional and
  must equal the token's `oid`, and a different one is refused. This server records who acted, never why.

`collection_run_azure` is the one tool with `meta.callsAzure: true`: it drives the Azure MCP host through the
standard read-only sequence and ingests every result. It exists only when a host is configured (`CC_AZMCP_MODE`),
so the lab edition, which never has one, never lists it.
"""

from __future__ import annotations

import asyncio
import json
from contextlib import nullcontext
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any, Literal

import mcp_types as types
from cloud_crawler_core import __version__ as engine_version
from cloud_crawler_core.detectors import DETECTORS, Detector, get_detector
from cloud_crawler_core.drift import evaluate_decision, summarise
from cloud_crawler_core.hashing import sha256_of, sha256_text
from cloud_crawler_core.ids import new_id
from cloud_crawler_core.ingest import ingest
from cloud_crawler_core.ledger import InMemoryLedger, NotFound
from cloud_crawler_core.models import (
    Alternative,
    Approval,
    ApprovalDecision,
    Claim,
    CollectionRun,
    Contradiction,
    DecisionRecord,
    DecisionScope,
    DecisionStatus,
    DriftFinding,
    DriftResult,
    DriftSummary,
    Evaluation,
    Evidence,
    EvidenceClass,
    EvidenceKind,
    EvidenceRequirement,
    Expectation,
    ProposalKind,
    ProposalStatus,
    RecommendedAction,
    ReviewProposal,
    Selector,
    Severity,
    SourceProvenance,
    SourceType,
    Subject,
    Verdict,
)
from cloud_crawler_core.normalize import IngestionError
from cloud_crawler_core.normalize.terraform import check_json_bounds
from cloud_crawler_core.report import bundle
from mcp.server.mcpserver import Context, MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from pydantic import BaseModel, ConfigDict, Field

from cloud_crawler_appliance import __version__
from cloud_crawler_appliance.config import DEFAULT_HUMAN_SCOPE
from cloud_crawler_appliance.mcp_host import RUN_FAILURE_TEXT, AzureMcpHost, HostError, collect
from cloud_crawler_appliance.mcp_host.errors import OVERLOADED
from cloud_crawler_appliance.records import Records
from cloud_crawler_appliance.security import logging as logs
from cloud_crawler_appliance.security.entra import principal_of

INSTRUCTIONS = (
    "Cloud Crawler keeps architecture decisions, claims and evidence, and evaluates drift deterministically. "
    "Create a decision with claims (adr_create), hand in evidence (evidence_ingest), then evaluate (drift_evaluate); "
    "browse with evidence_list, drift_list, contradiction_list and review_list. Verdicts come from detectors, never "
    "from a model; unknown lowers coverage, never score. adr_accept and review_decide need a person. Not an audit."
)

MAX_LIMIT = 200
IN_USE = (DecisionStatus.DRAFT, DecisionStatus.PROPOSED, DecisionStatus.ACCEPTED)
Caller = Literal["model", "human"]


class StrictInput(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ClaimInput(StrictInput):
    statement: str = Field(description="The claim in the architect's words")
    detectorId: str = Field(description="A registered detector id, for example zone-redundancy")
    expectation: Expectation
    parameters: dict[str, Any] = Field(default_factory=dict)
    selector: Selector = Field(default_factory=Selector)
    severity: Severity = Severity.HIGH
    required: bool = True
    maxAgeHours: int = Field(default=24, ge=1)


class DecisionInput(StrictInput):
    title: str
    context: str = ""
    decision: str = ""
    decisionDrivers: list[str] = Field(default_factory=list)
    consequences: list[str] = Field(default_factory=list)
    constraints: list[str] = Field(default_factory=list)
    assumptions: list[str] = Field(default_factory=list)
    risks: list[str] = Field(default_factory=list)
    openQuestions: list[str] = Field(default_factory=list)
    alternatives: list[Alternative] = Field(default_factory=list)
    claims: list[ClaimInput] = Field(default_factory=list)
    scope: DecisionScope = Field(default_factory=DecisionScope)
    supersedes: list[str] = Field(
        default_factory=list, max_length=20, description="The decisions this one replaces from the day it is accepted"
    )
    status: Literal[DecisionStatus.DRAFT, DecisionStatus.PROPOSED] = Field(
        default=DecisionStatus.DRAFT, description="draft or proposed; adr_accept (a person) makes it accepted"
    )
    sourceType: SourceType = SourceType.HUMAN
    actorId: str | None = Field(
        default=None,
        description="The author's object id; stored only as a sha256. When the server requires sign-in it comes "
        "from the token, and a value given here must match it",
    )


class DecisionCreated(BaseModel):
    decisionId: str
    version: int
    status: DecisionStatus
    claimIds: list[str]


class DecisionAccepted(BaseModel):
    decisionId: str
    version: int
    status: DecisionStatus
    acceptedBy: str
    acceptedAt: datetime


class DecisionSummary(BaseModel):
    decisionId: str
    title: str
    status: DecisionStatus
    version: int
    claimCount: int
    createdAt: datetime
    acceptedAt: datetime | None


class DecisionClosed(BaseModel):
    decisionId: str
    version: int
    status: DecisionStatus


class RuleKind(BaseModel):
    """One kind of rule a claim can be: its detector, and what it can be asked."""

    detectorId: str
    question: str
    readsAzure: bool = Field(description="True when what this appliance reads from Azure by itself can answer it")
    compares: bool = Field(description="True: the expectation compares a value; false: it is a yes or a no")
    resourceTypes: list[str] = Field(description="The types it can answer for; * is any, empty is not about types")
    parameters: list[str]


class RuleKindList(BaseModel):
    detectors: list[RuleKind]


class History(BaseModel):
    decisionId: str
    evaluations: list[Evaluation] = Field(description="Oldest first")
    total: int


class ReportFiles(BaseModel):
    decisionId: str
    evaluatedAt: datetime
    files: dict[str, str] = Field(description="File name to content")


class DecisionList(BaseModel):
    decisions: list[DecisionSummary]
    total: int


class EvidenceIngested(BaseModel):
    evidenceId: str
    evidenceClass: EvidenceClass
    kind: EvidenceKind
    payloadHash: str
    resourceCount: int
    redactedCount: int
    confidence: float
    retrievedAt: datetime
    expiresAt: datetime | None


class EvidenceSummary(BaseModel):
    """Everything about a record but its payload: what a table on the lab page shows."""

    evidenceId: str
    evidenceClass: EvidenceClass
    kind: EvidenceKind
    sourceType: SourceType
    tool: str | None
    subjectScope: str
    subscriptionId: str | None
    resourceCount: int
    payloadHash: str
    redactedCount: int
    confidence: float
    retrievedAt: datetime
    expiresAt: datetime | None
    collectionRunId: str | None


class EvidenceList(BaseModel):
    evidence: list[EvidenceSummary]
    total: int


class EvidenceRecord(BaseModel):
    evidence: Evidence


class DriftEvaluation(BaseModel):
    result: DriftResult
    engineVersion: str


class FindingList(BaseModel):
    findings: list[DriftFinding]
    total: int
    evaluatedAt: datetime | None = Field(default=None, description="When the decision was last evaluated")
    summary: DriftSummary | None = Field(default=None, description="Score and coverage of that last evaluation")
    byClaim: dict[str, DriftSummary] = Field(
        default_factory=dict, description="The same for each claim, counted over every finding, listed here or not"
    )
    countsUntil: dict[str, datetime] = Field(
        default_factory=dict,
        description="For each claim, when the first of the evidence it was judged on stops counting",
    )


class ContradictionList(BaseModel):
    contradictions: list[Contradiction]
    total: int


class ProposalList(BaseModel):
    proposals: list[ReviewProposal]
    total: int


class ProposalRecord(BaseModel):
    proposal: ReviewProposal
    approvals: list[Approval]


class Decided(BaseModel):
    proposalId: str
    status: ProposalStatus
    approval: Approval


class ProposalInput(StrictInput):
    kind: ProposalKind
    title: str
    rationale: str = ""
    decisionId: str | None = None
    claimIds: list[str] = Field(default_factory=list)
    evidenceIds: list[str] = Field(default_factory=list)
    impactedResourceIds: list[str] = Field(default_factory=list)
    migrationConsiderations: list[str] = Field(default_factory=list)
    recommendedActions: list[RecommendedAction] = Field(default_factory=list)
    dueBy: datetime | None = None


class ProposalCreated(BaseModel):
    proposalId: str
    kind: ProposalKind
    status: ProposalStatus


class CollectionRunResult(BaseModel):
    run: CollectionRun
    azureConnectivity: str


def _annotations(*, read_only: bool, idempotent: bool) -> types.ToolAnnotations:
    return types.ToolAnnotations(
        readOnlyHint=read_only, destructiveHint=False, idempotentHint=idempotent, openWorldHint=False
    )


def _page(items: list, limit: int) -> list:
    return items[: max(1, min(limit, MAX_LIMIT))]


@dataclass(frozen=True)
class AuthPolicy:
    """What the tools require of the caller's identity. `required` is true when Entra sign-in is on."""

    required: bool = False
    human_scope: str = DEFAULT_HUMAN_SCOPE


def _actor(actor_id: str) -> str:
    if not actor_id or not actor_id.strip():
        raise ToolError("invalid_request: actorId is required for a human-class tool")
    return sha256_text(actor_id.strip())


def _acting_hash(ctx: Context, supplied: str | None, policy: AuthPolicy, *, human: bool) -> str | None:
    """The hash recorded as the actor for this call.

    Sign-in on: the identity is the validated token's `oid`. A human-class tool needs a person (a delegated token
    with the configured scope); `supplied` is optional and, when present, must name that same object id, so a typed
    `actorId` can never stand in for someone else. Sign-in off: the caller's own `actorId`, required for a
    human-class tool and optional elsewhere (None). Neither branch ever puts an identifier in a message or a log.
    """
    try:
        request = ctx.request_context.request
    except ValueError:  # no request context (called outside a request)
        request = None
    principal = principal_of(request)
    if principal is None:
        if policy.required:
            raise ToolError("unauthenticated: this tool needs a signed-in caller")
        if human:
            return _actor(supplied or "")
        return sha256_text(supplied) if supplied else None
    if human and not principal.is_person(policy.human_scope):
        raise ToolError("forbidden: this tool needs a signed-in person, not a service or an agent")
    if supplied and supplied.strip() and supplied.strip().lower() != principal.object_id:
        raise ToolError("forbidden: actorId does not match the signed-in identity")
    return sha256_text(principal.object_id)


def _human_hash(ctx: Context, supplied: str | None, policy: AuthPolicy) -> str:
    actor = _acting_hash(ctx, supplied, policy, human=True)
    if actor is None:  # unreachable today: a human-class call always yields a hash or raises
        raise ToolError("invalid_request: actorId is required for a human-class tool")
    return actor


def _refuse_what_cannot_be_kept(record: DecisionRecord) -> None:
    """A claim's parameters and expected value may be any JSON. One that is nested too deep, or that cannot be written
    and read back, would later stop every save for everyone."""
    try:
        check_json_bounds([[c.parameters, c.expectation.value] for c in record.claims], max_depth=20)
        DecisionRecord.model_validate_json(json.dumps(record.model_dump(mode="json")))
    except IngestionError, ValueError, RecursionError:
        raise ToolError(
            "invalid_request: a claim's parameters or expected value are nested too deep, or are not plain JSON"
        ) from None


def _counts_until(
    ledger: InMemoryLedger, decision: DecisionRecord, findings: list[DriftFinding]
) -> dict[str, datetime]:
    ages = {r.claimId: timedelta(hours=r.maxAgeHours) for r in decision.evidenceRequirements}
    until: dict[str, datetime] = {}
    for claim_id, evidence_id in {(f.claimId, i) for f in findings for i in f.evidenceIds}:
        record = ledger.evidence.get(evidence_id)
        if record is None:  # dropped since, so it was long expired
            until[claim_id] = min(f.evaluatedAt for f in findings)
            continue
        ends = record.retrievedAt + ages.get(claim_id, timedelta(hours=24))
        ends = min(ends, record.expiresAt or ends)
        until[claim_id] = min(ends, until.get(claim_id, ends))
    return until


def evaluate(ledger: InMemoryLedger, decision: DecisionRecord) -> DriftResult:
    """Check one decision against the evidence in the ledger, and record the result."""
    now = datetime.now(UTC)
    result = ledger.record(evaluate_decision(decision, ledger.evidence_for(decision, now=now), now=now))
    logs.log_event(
        "drift_evaluated",
        findings=len(result.findings),
        contradicted=result.summary.contradicted,
        unknown=result.summary.unknown,
        proposals=len(result.proposals),
    )
    return result


NOT_SAVED = (
    "Not saved yet: this was done, but the place the records are kept in did not take it. The appliance keeps trying; "
    "until it succeeds, a restart would lose it."
)


class _SavingServer(MCPServer):
    """Keeps the records after every tool that is not read-only: the one place a tool call leads to a save."""

    records: Records
    changing_tools: set[str]

    async def call_tool(self, name: str, arguments: dict[str, Any], context: Any = None) -> Any:
        if name not in self.changing_tools:
            return await super().call_tool(name, arguments, context)
        # A collection run takes minutes, so it does not hold the others up; it only ever adds evidence.
        async with nullcontext() if name == "collection_run_azure" else self.records.changing:
            result = await super().call_tool(name, arguments, context)
        await self.records.save()
        if self.records.save_failed and isinstance(result, types.CallToolResult) and not result.is_error:
            result.content.append(types.TextContent(type="text", text=NOT_SAVED))
        return result


def build_mcp_server(
    ledger: InMemoryLedger,
    *,
    max_rows: int = 5_000,
    host: AzureMcpHost | None = None,
    observed_ttl: timedelta | None = None,
    partly_read: tuple[str, ...] = (),
    auth: AuthPolicy | None = None,
    records: Records | None = None,
    reading: asyncio.Lock | None = None,
) -> MCPServer:
    """`observed_ttl` is the configured time to live of observed evidence (`CC_EVIDENCE_TTL_HOURS`); other classes
    keep the engine's defaults, as the setting's documentation says. `auth` says whether the tools take the actor from
    a validated Entra token (see `_acting_hash`); None is the lab default, where the caller supplies it. `records` is
    where the ledger is kept (None: memory only), and `reading` is held while Azure is being read, by hand or on the
    timer."""
    policy = auth or AuthPolicy()
    reading = reading or asyncio.Lock()
    server = _SavingServer(
        "cloud-crawler",
        title="Cloud Crawler",
        version=__version__,
        instructions=INSTRUCTIONS,
        website_url="https://github.com/saulpatinojr/HCW-CloudCrawler_App",
    )
    server.records = records or Records(ledger)
    server.changing_tools = set()

    def meta(caller: Caller, *, calls_azure: bool = False) -> dict[str, Any]:
        return {"callsAzure": calls_azure, "engineVersion": engine_version, "caller": caller}

    def tool(
        name: str,
        title: str,
        description: str,
        *,
        caller: Caller,
        read_only: bool,
        idempotent: bool,
        calls_azure: bool = False,
    ):
        if not read_only:
            server.changing_tools.add(name)
        return server.tool(
            name=name,
            title=title,
            description=description,
            annotations=_annotations(read_only=read_only, idempotent=idempotent),
            meta=meta(caller, calls_azure=calls_azure),
        )

    def decision_or_error(decision_id: str) -> DecisionRecord:
        try:
            return ledger.get_decision(decision_id)
        except NotFound:
            raise ToolError("not_found: no such decision") from None

    # ----------------------------------------------------------------------------------------------- decisions

    @tool(
        "adr_create",
        "Create a decision record",
        "Create an architecture decision record with its claims, as a draft (or proposed). Returns the decision and "
        "claim ids. Acceptance is a separate, human step (adr_accept). supersedes names decisions it replaces: they "
        "stay in force until this one is accepted.",
        caller="model",
        read_only=False,
        idempotent=False,
    )
    def adr_create(decision: DecisionInput, ctx: Context) -> DecisionCreated:
        created_by = _acting_hash(ctx, decision.actorId, policy, human=False)
        for replaced in decision.supersedes:
            decision_or_error(replaced)
        now = datetime.now(UTC)
        decision_id = new_id("decision")
        claims: list[Claim] = []
        requirements: list[EvidenceRequirement] = []
        for item in decision.claims:
            claim_id = new_id("claim")
            claim = Claim(
                claimId=claim_id,
                decisionId=decision_id,
                statement=item.statement,
                detectorId=item.detectorId,
                parameters=item.parameters,
                selector=item.selector,
                severity=item.severity,
                required=item.required,
                expectation=item.expectation,
            )
            # a claim its detector cannot evaluate is refused here, not at the first drift_evaluate
            try:
                get_detector(claim.detectorId).validate_claim(claim)
            except KeyError:
                raise ToolError("invalid_request: unknown detector") from None
            except ValueError as exc:
                raise ToolError(f"invalid_request: {exc}") from None
            claims.append(claim)
            requirements.append(EvidenceRequirement(claimId=claim_id, maxAgeHours=item.maxAgeHours))
        record = DecisionRecord(
            decisionId=decision_id,
            status=decision.status,
            title=decision.title,
            context=decision.context,
            decisionDrivers=decision.decisionDrivers,
            decision=decision.decision,
            consequences=decision.consequences,
            openQuestions=decision.openQuestions,
            constraints=decision.constraints,
            assumptions=decision.assumptions,
            risks=decision.risks,
            alternatives=decision.alternatives,
            claims=claims,
            scope=decision.scope,
            evidenceRequirements=requirements,
            supersedes=decision.supersedes,
            provenance=SourceProvenance(sourceType=decision.sourceType),
            createdBy=created_by,
            createdAt=now,
        )
        _refuse_what_cannot_be_kept(record)
        ledger.add_decision(record)
        logs.log_event("decision_created", claims=len(claims), status=record.status.value)
        return DecisionCreated(
            decisionId=decision_id, version=record.version, status=record.status, claimIds=[c.claimId for c in claims]
        )

    @tool(
        "adr_accept",
        "Accept a decision record",
        "Mark a draft or proposed decision as accepted on behalf of a person. actorId is the person's object id and "
        "is stored only as a hash; when the server requires sign-in it comes from the token and a typed value must "
        "match it. Accepting an accepted decision again changes nothing. The decisions it supersedes stop being "
        "checked, and their open reviews are closed.",
        caller="human",
        read_only=False,
        idempotent=True,
    )
    def adr_accept(decisionId: str, actorId: str = "", comment: str = "", *, ctx: Context) -> DecisionAccepted:
        actor = _human_hash(ctx, actorId, policy)
        record = decision_or_error(decisionId)
        if record.status is DecisionStatus.ACCEPTED:
            if record.acceptedBy is None or record.acceptedAt is None:
                raise ToolError("invalid_state: the decision is accepted but carries no acceptance record")
            return DecisionAccepted(
                decisionId=record.decisionId,
                version=record.version,
                status=record.status,
                acceptedBy=record.acceptedBy,
                acceptedAt=record.acceptedAt,
            )
        if record.status not in (DecisionStatus.DRAFT, DecisionStatus.PROPOSED):
            raise ToolError(f"invalid_state: a {record.status.value} decision cannot be accepted")
        now = datetime.now(UTC)
        updated = record.model_copy(
            update={
                "status": DecisionStatus.ACCEPTED,
                "version": record.version + 1,
                "acceptedBy": actor,
                "acceptedAt": now,
            }
        )
        ledger.update_decision(updated)
        for replaced in record.supersedes:
            if ledger.get_decision(replaced).status in IN_USE:
                ledger.close_decision(replaced, DecisionStatus.SUPERSEDED, now=now, superseded_by=record.decisionId)
        logs.log_event("decision_accepted", version=updated.version, commented=bool(comment))
        return DecisionAccepted(
            decisionId=updated.decisionId,
            version=updated.version,
            status=updated.status,
            acceptedBy=actor,
            acceptedAt=now,
        )

    @tool(
        "adr_retire",
        "Take a decision out of use",
        "Stop using a decision on behalf of a person: an accepted one becomes deprecated, a draft or proposed one "
        "rejected. It is kept, no longer checked, and its open reviews are closed. actorId as for adr_accept.",
        caller="human",
        read_only=False,
        idempotent=False,
    )
    def adr_retire(decisionId: str, actorId: str = "", *, ctx: Context) -> DecisionClosed:
        _human_hash(ctx, actorId, policy)
        record = decision_or_error(decisionId)
        if record.status not in IN_USE:
            raise ToolError(f"invalid_state: the decision is already {record.status.value}")
        status = DecisionStatus.DEPRECATED if record.status is DecisionStatus.ACCEPTED else DecisionStatus.REJECTED
        closed = ledger.close_decision(decisionId, status, now=datetime.now(UTC))
        logs.log_event("decision_retired", status=closed.status.value)
        return DecisionClosed(decisionId=decisionId, version=closed.version, status=closed.status)

    @tool(
        "adr_get",
        "Read a decision record",
        "Return one decision record with its claims, scope and evidence requirements.",
        caller="model",
        read_only=True,
        idempotent=True,
    )
    def adr_get(decisionId: str) -> DecisionRecord:
        return decision_or_error(decisionId)

    @tool(
        "adr_list",
        "List decision records",
        "List decision records (id, title, status, version, claim count), optionally by status, newest first.",
        caller="model",
        read_only=True,
        idempotent=True,
    )
    def adr_list(status: DecisionStatus | None = None, limit: int = 50) -> DecisionList:
        records = sorted(ledger.list_decisions(status=status.value if status else None), key=lambda d: d.createdAt)
        records.reverse()
        return DecisionList(
            decisions=[
                DecisionSummary(
                    decisionId=d.decisionId,
                    title=d.title,
                    status=d.status,
                    version=d.version,
                    claimCount=len(d.claims),
                    createdAt=d.createdAt,
                    acceptedAt=d.acceptedAt,
                )
                for d in _page(records, limit)
            ],
            total=len(records),
        )

    @tool(
        "detector_list",
        "List the kinds of rule",
        "List the detectors a claim can name: the question each answers, whether what this appliance reads from Azure "
        "can answer it or an uploaded export is needed, its resource types and its parameters.",
        caller="model",
        read_only=True,
        idempotent=True,
    )
    def detector_list() -> RuleKindList:
        return RuleKindList(
            detectors=[
                RuleKind(
                    detectorId=d.detector_id,
                    question=d.question,
                    readsAzure=d.from_list if isinstance(d, Detector) else True,
                    compares=isinstance(d, Detector) and d.valued,
                    resourceTypes=list(d.resource_types) if isinstance(d, Detector) else [],
                    parameters=list(d.parameters),
                )
                for d in DETECTORS.values()
            ]
        )

    # ------------------------------------------------------------------------------------------------ evidence

    @tool(
        "evidence_ingest",
        "Ingest evidence",
        "Validate, hash, redact, normalise and store an artifact or an Azure MCP result with provenance. "
        "kind arg-export takes a Resource Graph JSON export (an array, or an object with a data array), tf-state a "
        "Terraform state file (version 4) and tf-plan the JSON of a Terraform plan (`terraform show -json`, "
        "format_version 1.x), each as imported evidence. Terraform values marked sensitive are never stored.",
        caller="model",
        read_only=False,
        idempotent=False,
    )
    def evidence_ingest(
        kind: EvidenceKind,
        evidenceClass: EvidenceClass,
        payload: Any,
        subject: Subject,
        provenance: SourceProvenance,
    ) -> EvidenceIngested:
        try:
            record = ingest(
                kind=kind,
                evidence_class=evidenceClass,
                payload=payload,
                subject=subject,
                provenance=provenance,
                # The caller's word is not an identity: whatever the provenance claims, evidence handed in through
                # this tool is unauthenticated and capped at 0.74. Only the appliance's own collection run (which
                # made the Azure call itself) stores authenticated evidence.
                authenticated=False,
                max_rows=max_rows,
                ttl_override=observed_ttl if evidenceClass is EvidenceClass.OBSERVED else None,
            )
        except IngestionError as exc:
            logs.log_event("evidence_rejected", code=exc.code, kind=kind.value)
            raise ToolError(f"{exc.code}: {exc}") from None
        ledger.add_evidence(record)
        resource_count = len(record.correlations)
        logs.log_event(
            "evidence_ingested", kind=kind.value, resources=resource_count, redacted=record.redaction.removedCount
        )
        return EvidenceIngested(
            evidenceId=record.evidenceId,
            evidenceClass=record.evidenceClass,
            kind=record.kind,
            payloadHash=record.payloadHash,
            resourceCount=resource_count,
            redactedCount=record.redaction.removedCount,
            confidence=record.confidence,
            retrievedAt=record.retrievedAt,
            expiresAt=record.expiresAt,
        )

    @tool(
        "evidence_list",
        "List evidence",
        "List evidence records without their payloads: class, kind, source, subject, resource count, hash, "
        "confidence, retrieval and expiry; optionally by kind or class; newest first.",
        caller="model",
        read_only=True,
        idempotent=True,
    )
    def evidence_list(
        kind: EvidenceKind | None = None, evidenceClass: EvidenceClass | None = None, limit: int = 50
    ) -> EvidenceList:
        records = sorted(
            ledger.list_evidence(
                kind=kind.value if kind else None, evidence_class=evidenceClass.value if evidenceClass else None
            ),
            key=lambda e: e.retrievedAt,
            reverse=True,
        )
        return EvidenceList(
            evidence=[
                EvidenceSummary(
                    evidenceId=e.evidenceId,
                    evidenceClass=e.evidenceClass,
                    kind=e.kind,
                    sourceType=e.provenance.sourceType,
                    tool=e.provenance.tool,
                    subjectScope=e.subject.scope.value,
                    subscriptionId=e.subject.subscriptionId,
                    resourceCount=len(e.correlations),
                    payloadHash=e.payloadHash,
                    redactedCount=e.redaction.removedCount,
                    confidence=e.confidence,
                    retrievedAt=e.retrievedAt,
                    expiresAt=e.expiresAt,
                    collectionRunId=e.collectionRunId,
                )
                for e in _page(records, limit)
            ],
            total=len(records),
        )

    @tool(
        "evidence_get",
        "Read an evidence record",
        "Return one evidence record with its redacted, normalised payload and provenance.",
        caller="model",
        read_only=True,
        idempotent=True,
    )
    def evidence_get(evidenceId: str) -> EvidenceRecord:
        try:
            return EvidenceRecord(evidence=ledger.get_evidence(evidenceId))
        except NotFound:
            raise ToolError("not_found: no such evidence") from None

    # --------------------------------------------------------------------------------------------------- drift

    @tool(
        "drift_evaluate",
        "Evaluate drift",
        "Run every claim's detector of one decision against the evidence in the ledger. Returns findings, open "
        "contradictions, review proposals, the severity-weighted score and the coverage.",
        caller="model",
        read_only=False,
        idempotent=False,
    )
    def drift_evaluate(decisionId: str) -> DriftEvaluation:
        decision = decision_or_error(decisionId)
        if decision.status not in IN_USE:
            raise ToolError(f"invalid_state: a {decision.status.value} decision is no longer checked")
        return DriftEvaluation(result=evaluate(ledger, decision), engineVersion=engine_version)

    @tool(
        "drift_list",
        "List drift findings",
        "List the findings recorded for one decision, optionally by verdict (supported, contradicted, unknown, "
        "not-applicable), newest evaluation first and what is contradicted before the rest. latestOnly keeps the last "
        "evaluation's findings; summary and byClaim are always that evaluation's score and coverage.",
        caller="model",
        read_only=True,
        idempotent=True,
    )
    def drift_list(
        decisionId: str, verdict: Verdict | None = None, limit: int = 50, latestOnly: bool = False
    ) -> FindingList:
        decision = decision_or_error(decisionId)
        recorded = ledger.findings_for(decisionId)
        evaluated_at = max((f.evaluatedAt for f in recorded), default=None)
        latest = [f for f in recorded if f.evaluatedAt == evaluated_at]
        findings = [f for f in (latest if latestOnly else recorded) if verdict is None or f.verdict is verdict]
        findings.sort(key=lambda f: (f.evaluatedAt, f.verdict is Verdict.CONTRADICTED), reverse=True)
        return FindingList(
            findings=_page(findings, limit),
            total=len(findings),
            evaluatedAt=evaluated_at,
            summary=summarise(decision, latest) if latest else None,
            byClaim={
                c: summarise(decision, [f for f in latest if f.claimId == c]) for c in {f.claimId for f in latest}
            },
            countsUntil=_counts_until(ledger, decision, latest),
        )

    @tool(
        "drift_history",
        "List past evaluations",
        "List when a decision was evaluated and how each evaluation came out (counts, score, coverage), oldest first; "
        "limit keeps the newest ones.",
        caller="model",
        read_only=True,
        idempotent=True,
    )
    def drift_history(decisionId: str, limit: int = 50) -> History:
        decision_or_error(decisionId)
        past = ledger.evaluations.get(decisionId, [])
        return History(decisionId=decisionId, evaluations=past[-max(1, min(limit, MAX_LIMIT)) :], total=len(past))

    @tool(
        "report_bundle",
        "Write a report",
        "The last evaluation of one decision as files, in text: report.md, report.json, findings.csv and "
        "NOT-AN-AUDIT.md.",
        caller="model",
        read_only=True,
        idempotent=True,
    )
    def report_bundle(decisionId: str) -> ReportFiles:
        decision = decision_or_error(decisionId)
        recorded = ledger.findings_for(decisionId)
        if not recorded:
            raise ToolError("invalid_state: the decision has not been checked yet, so there is nothing to report")
        at = max(f.evaluatedAt for f in recorded)
        latest = [f for f in recorded if f.evaluatedAt == at]
        result = DriftResult(
            decisionId=decisionId,
            evaluatedAt=at,
            findings=latest,
            contradictions=ledger.open_contradictions(decisionId),
            proposals=ledger.open_proposals(decisionId),
            summary=summarise(decision, latest),
        )
        return ReportFiles(decisionId=decisionId, evaluatedAt=at, files=bundle(decision, result))

    @tool(
        "contradiction_list",
        "List open contradictions",
        "List the open contradictions, for one decision or for every decision in the ledger.",
        caller="model",
        read_only=True,
        idempotent=True,
    )
    def contradiction_list(decisionId: str | None = None, limit: int = 50) -> ContradictionList:
        if decisionId is not None:
            decision_or_error(decisionId)
        items = sorted(ledger.open_contradictions(decisionId), key=lambda c: c.firstSeenAt)
        return ContradictionList(contradictions=_page(items, limit), total=len(items))

    # -------------------------------------------------------------------------------------------------- reviews

    @tool(
        "review_list",
        "List review proposals",
        "List review proposals, for one decision or all, by status (default open), newest first: what the architects "
        "are asked to decide.",
        caller="model",
        read_only=True,
        idempotent=True,
    )
    def review_list(
        decisionId: str | None = None, status: ProposalStatus | None = ProposalStatus.OPEN, limit: int = 50
    ) -> ProposalList:
        if decisionId is not None:
            decision_or_error(decisionId)
        items = sorted(
            ledger.list_proposals(decisionId, status=status.value if status else None),
            key=lambda p: p.createdAt,
            reverse=True,
        )
        return ProposalList(proposals=_page(items, limit), total=len(items))

    @tool(
        "review_get",
        "Read a review proposal",
        "Return one review proposal with its approval trail.",
        caller="model",
        read_only=True,
        idempotent=True,
    )
    def review_get(proposalId: str) -> ProposalRecord:
        try:
            proposal = ledger.get_proposal(proposalId)
        except NotFound:
            raise ToolError("not_found: no such proposal") from None
        return ProposalRecord(proposal=proposal, approvals=ledger.approvals_for(proposalId))

    @tool(
        "review_propose",
        "Propose a review",
        "Open a review proposal (retirement, contradiction, advisor, cost, expiry or supersession) for the architects "
        "to decide: what is impacted, why, the recommended actions and the migration considerations. The drift engine "
        "opens contradiction and retirement proposals itself; this tool is for what a collector or a model noticed.",
        caller="model",
        read_only=False,
        idempotent=False,
    )
    def review_propose(proposal: ProposalInput) -> ProposalCreated:
        if proposal.decisionId is not None:
            decision_or_error(proposal.decisionId)
        for evidence_id in proposal.evidenceIds:
            try:
                ledger.get_evidence(evidence_id)
            except NotFound:
                raise ToolError("not_found: no such evidence") from None
        record = ReviewProposal(
            proposalId=new_id("proposal"),
            kind=proposal.kind,
            decisionId=proposal.decisionId,
            claimIds=proposal.claimIds,
            evidenceIds=proposal.evidenceIds,
            impactedResourceIds=proposal.impactedResourceIds,
            title=proposal.title,
            rationale=proposal.rationale,
            migrationConsiderations=proposal.migrationConsiderations,
            recommendedActions=proposal.recommendedActions,
            dueBy=proposal.dueBy,
            createdAt=datetime.now(UTC),
        )
        ledger.proposals[record.proposalId] = record
        logs.log_event("proposal_created", kind=record.kind.value, resources=len(record.impactedResourceIds))
        return ProposalCreated(proposalId=record.proposalId, kind=record.kind, status=record.status)

    @tool(
        "review_decide",
        "Decide a review proposal",
        "Approve or reject an open review proposal on behalf of a person. actorId is the person's object id and is "
        "stored only as a hash; when the server requires sign-in it comes from the token and a typed value must "
        "match it. The approval records the hash of the evidence the proposal rested on. A later check can bring an "
        "open proposal up to date: pass seenEvidenceIds, the evidenceIds the person was shown, and the answer is "
        "refused when they are no longer the proposal's.",
        caller="human",
        read_only=False,
        idempotent=False,
    )
    def review_decide(
        proposalId: str,
        decision: ApprovalDecision,
        actorId: str = "",
        comment: str = "",
        actorRole: str = "architect",
        seenEvidenceIds: list[str] | None = None,
        *,
        ctx: Context,
    ) -> Decided:
        actor = _human_hash(ctx, actorId, policy)
        try:
            proposal = ledger.get_proposal(proposalId)
        except NotFound:
            raise ToolError("not_found: no such proposal") from None
        if proposal.status is not ProposalStatus.OPEN:
            raise ToolError(f"invalid_state: the proposal is {proposal.status.value}, not open")
        if seenEvidenceIds is not None and set(seenEvidenceIds) != set(proposal.evidenceIds):
            raise ToolError("conflict: this review changed after it was shown. Read it again, then answer")
        now = datetime.now(UTC)
        hashes = []
        for evidence_id in proposal.evidenceIds:
            try:
                hashes.append(ledger.get_evidence(evidence_id).payloadHash)
            except NotFound:
                hashes.append("missing")
        approval = Approval(
            approvalId=new_id("approval"),
            proposalId=proposalId,
            decision=decision,
            comment=comment,
            actorId=actor,
            actorRole=actorRole,
            at=now,
            evidenceSnapshotHash=sha256_of(sorted(hashes)),
        )
        ledger.add_approval(approval)
        status = ProposalStatus.APPROVED if decision is ApprovalDecision.APPROVE else ProposalStatus.REJECTED
        updated = ledger.update_proposal(proposal.model_copy(update={"status": status}))
        logs.log_event("review_decided", decision=decision.value, kind=proposal.kind.value, commented=bool(comment))
        return Decided(proposalId=proposalId, status=updated.status, approval=approval)

    # ------------------------------------------------------------------------------------ collection (Full only)

    if host is not None:

        @tool(
            "collection_run_azure",
            "Collect from Azure through Azure MCP",
            "Drive the Azure MCP host through the standard read-only sequence (subscriptions, resource groups and what "
            "is in them, the open Advisor recommendations of every category, service retirements within two years, "
            "policy assignments) for one subscription and "
            "ingest every result as observed evidence under one collection run. An operator's "
            "act: actorId is the person's object id, stored only as a hash (from the token when sign-in is required). "
            "Every Azure call is read-only.",
            caller="human",
            read_only=False,
            idempotent=False,
            calls_azure=True,
        )
        async def collection_run_azure(subscriptionId: str, actorId: str = "", *, ctx: Context) -> CollectionRunResult:
            actor = _human_hash(ctx, actorId, policy)
            if not subscriptionId.strip():
                raise ToolError("invalid_request: subscriptionId is required")
            if reading.locked():
                raise ToolError(f"{OVERLOADED}: {RUN_FAILURE_TEXT[OVERLOADED]}")
            try:
                async with reading, host:
                    run = await collect(
                        host,
                        ledger,
                        subscription_id=subscriptionId.strip(),
                        actor_hash=actor,
                        max_rows=max_rows,
                        observed_ttl=observed_ttl,
                        partly_read=partly_read,
                    )
            except HostError as exc:
                # The run could not start. Nothing was written: no evidence, no run, no finding. The answer is the
                # fixed code and a sentence for a person; an observation that was not made is never filled in.
                logs.log_event("collection_run", status=logs.word(exc.code))
                raise ToolError(f"{exc.code}: {RUN_FAILURE_TEXT.get(exc.code, 'the host refused the run')}") from None
            logs.log_event(
                "collection_run",
                evidence=run.summary.get("evidence", 0),
                rows=run.summary.get("rows", 0),
                errors=len(run.errors),
                mode=logs.word(host.mode),
            )
            return CollectionRunResult(run=run, azureConnectivity=host.mode)

    return server
