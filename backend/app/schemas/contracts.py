from typing import Optional, Literal
from typing_extensions import NotRequired, TypedDict

class SourceBlock(TypedDict):
    source_ref: str
    text: str


class ExtractedDocument(TypedDict):
    document_id: str
    role: str
    filename: str
    file_type: str
    blocks: list[SourceBlock]

class Clause(TypedDict):
    unit_id: str # định danh Điều trong tài liệu nào, ví dụ "v1:article_2" thuộc điều 2 của V1
    id: str
    title: str
    content: str
    source_refs: list[str] # danh sách vị trí nguồn, vì một Điều có thể trải qua nhiều đoạn hoặc trang

class EvidenceRef(TypedDict):
    document_id: str
    source_refs: list[str]
    quote: str


class InstructionRef(EvidenceRef):
    # Position inside the source block when it holds several commands. Absent
    # for the first (usually only) one; source_refs always name the real block.
    part: NotRequired[int]


def instruction_id(instruction: InstructionRef) -> str:
    """Identify one command of S, also when several share a source block."""
    part = instruction.get('part')
    return 's:' + '+'.join(instruction['source_refs']) + (f'#{part}' if part else '')


class ReferenceRequirement(TypedDict):
    reference_id: str
    document_label: str
    target_locator: str
    purpose: str
    status: str
    evidence: list[EvidenceRef]
    reason: str


class EffectInfo(TypedDict):
    scope: NotRequired[Literal["AMENDMENT_DOCUMENT"]]
    text: str
    applies_to: str
    evidence: list[EvidenceRef]
    needs_review: bool
    review_reason: str


class AnalysisContext(TypedDict):
    general_context: str
    evidence: list[EvidenceRef]
    references: list[ReferenceRequirement]


class AmendmentItem(TypedDict):
    amendment_id: str
    operation: Literal['AMEND', 'ADD', 'REPEAL', 'UNRESOLVED']
    instruction: InstructionRef
    target_document: str
    target_locator: str
    target_unit_ids: list[str]
    applicability: Literal['APPLIES', 'OTHER_DOCUMENT', 'UNRESOLVED']
    before_text: Optional[str]
    after_text: Optional[str]
    after_basis: Literal['QUOTED', 'DERIVED', 'ABSENT', 'UNRESOLVED']
    evidence: list[EvidenceRef]
    effect_info: list[EffectInfo]
    context: AnalysisContext
    needs_review: bool
    review_reason: str

ImpactRule = Literal['LIMITED_PROCEDURE', 'SUBSTANTIAL_CHANGE', 'CORE_REVERSAL']


class ChangeAspect(TypedDict):
    aspect_id: str
    field_group: Optional[str]
    old_value: Optional[str]
    new_value: Optional[str]
    interpretation: str
    evidence: list[EvidenceRef]
    old_quote: Optional[str]
    new_quote: Optional[str]
    needs_review: bool
    review_reason: str
    affected_party: NotRequired[Optional[str]]
    impact_rule: NotRequired[ImpactRule]
    impact_reason: NotRequired[str]


class SemanticChange(TypedDict):
    change_id: str
    is_meaningful_change: Optional[bool]
    diff_details: str
    aspects: list[ChangeAspect]
    evidence: list[EvidenceRef]
    old_quote: Optional[str]
    new_quote: Optional[str]
    needs_review: bool
    review_reason: str

class SemanticDiffResult(TypedDict):
    amendment_id: str
    changes: list[SemanticChange]
    needs_review: bool
    review_reason: str
    coverage: NotRequired['SemanticCoverage']


class SemanticCoveragePoint(TypedDict):
    point_index: int
    text_diff_indices: list[int]
    region_ids: NotRequired[list[str]]
    wording_details: NotRequired[str]


class SemanticRegion(TypedDict):
    region_id: str
    text_diff_index: int
    old_start: int
    old_end: int
    old_text: str
    new_start: int
    new_end: int
    new_text: str


class SemanticCoverage(TypedDict):
    points: list[SemanticCoveragePoint]
    unexplained_indices: list[int]
    regions: NotRequired[list[SemanticRegion]]
    rejected_points: NotRequired[list[str]]
    region_reviews: NotRequired[list['SemanticRegionReview']]


class SemanticRegionReview(TypedDict):
    index: int
    question: str

class LegacyScoringResult(TypedDict):
    category: str
    significance: str
    is_critical: bool

class BaselineSemanticDiffResult(TypedDict):
    is_meaningful_change: bool
    diff_details: str

class AlignedPair(TypedDict):
    pair_key: str
    v1: Optional[Clause]
    v2: Optional[Clause]
    align_type: str
    similarity_score: float
    semantic_diff: Optional[BaselineSemanticDiffResult]
    scoring: Optional[LegacyScoringResult]


class ScoringResult(TypedDict):
    basis: NotRequired[Literal['RUBRIC_RULE']]
    proposed_significance: NotRequired[Literal['MEDIUM', 'HIGH', 'CRITICAL']]
    proposal_aspect_ids: NotRequired[list[str]]
    proposal_reason: NotRequired[str]
    proposal_scope: NotRequired[Literal['PARTIAL', 'COVERED']]
    change_id: str
    category: Optional[str]
    significance: Optional[Literal['LOW', 'MEDIUM', 'HIGH', 'CRITICAL']]
    is_critical: Optional[bool]
    reason: str
    needs_review: bool
    review_reason: str


class TextChange(TypedDict):
    type: Literal['INSERT', 'DELETE', 'REPLACE']
    old_text: str
    new_text: str
    old_start: int
    old_end: int
    new_start: int
    new_end: int


class TextDiffResult(TypedDict):
    amendment_id: str
    changes: list[TextChange]


class AmendmentResult(TypedDict):
    amendment: AmendmentItem
    text_diff: Optional[TextDiffResult]
    semantic_diff: Optional[SemanticDiffResult]
    scoring: Optional[list[ScoringResult]]


class ProcessingIssue(TypedDict):
    stage: str
    code: str
    message: str
    amendment_id: Optional[str]


class DocumentIdentity(TypedDict):
    document_id: str
    role: Literal['BASE', 'AMENDMENT', 'REFERENCE']
    filename: str


class ComparisonReport(TypedDict):
    comparison_id: str
    base_document: DocumentIdentity
    amendment_document: DocumentIdentity
    reference_documents: list[DocumentIdentity]
    status: Literal['SUCCESS', 'PARTIAL', 'FAILED']
    results: list[AmendmentResult]
    warnings: list[ProcessingIssue]
    errors: list[ProcessingIssue]
