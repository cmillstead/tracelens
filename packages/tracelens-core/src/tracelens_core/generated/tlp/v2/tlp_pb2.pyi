import datetime

from google.protobuf import timestamp_pb2 as _timestamp_pb2
from google.protobuf.internal import containers as _containers
from google.protobuf.internal import enum_type_wrapper as _enum_type_wrapper
from google.protobuf import descriptor as _descriptor
from google.protobuf import message as _message
from collections.abc import Iterable as _Iterable, Mapping as _Mapping
from typing import ClassVar as _ClassVar, Optional as _Optional, Union as _Union

DESCRIPTOR: _descriptor.FileDescriptor

class Determinism(int, metaclass=_enum_type_wrapper.EnumTypeWrapper):
    __slots__ = ()
    DETERMINISM_UNSPECIFIED: _ClassVar[Determinism]
    DETERMINISTIC: _ClassVar[Determinism]
    SEEDED: _ClassVar[Determinism]
    NONDETERMINISTIC: _ClassVar[Determinism]

class Effect(int, metaclass=_enum_type_wrapper.EnumTypeWrapper):
    __slots__ = ()
    EFFECT_UNSPECIFIED: _ClassVar[Effect]
    PURE: _ClassVar[Effect]
    READ: _ClassVar[Effect]
    WRITE: _ClassVar[Effect]
    EXTERNAL: _ClassVar[Effect]

class Phase(int, metaclass=_enum_type_wrapper.EnumTypeWrapper):
    __slots__ = ()
    POINT: _ClassVar[Phase]
    START: _ClassVar[Phase]
    END: _ClassVar[Phase]

class CaptureMode(int, metaclass=_enum_type_wrapper.EnumTypeWrapper):
    __slots__ = ()
    OBSERVE: _ClassVar[CaptureMode]
    RECORD: _ClassVar[CaptureMode]

class Status(int, metaclass=_enum_type_wrapper.EnumTypeWrapper):
    __slots__ = ()
    STATUS_UNSPECIFIED: _ClassVar[Status]
    SUCCESS: _ClassVar[Status]
    ERROR: _ClassVar[Status]
    TIMEOUT: _ClassVar[Status]
    CANCELLED: _ClassVar[Status]
    RATE_LIMITED: _ClassVar[Status]
    CONTENT_FILTERED: _ClassVar[Status]
    EMPTY: _ClassVar[Status]
DETERMINISM_UNSPECIFIED: Determinism
DETERMINISTIC: Determinism
SEEDED: Determinism
NONDETERMINISTIC: Determinism
EFFECT_UNSPECIFIED: Effect
PURE: Effect
READ: Effect
WRITE: Effect
EXTERNAL: Effect
POINT: Phase
START: Phase
END: Phase
OBSERVE: CaptureMode
RECORD: CaptureMode
STATUS_UNSPECIFIED: Status
SUCCESS: Status
ERROR: Status
TIMEOUT: Status
CANCELLED: Status
RATE_LIMITED: Status
CONTENT_FILTERED: Status
EMPTY: Status

class Event(_message.Message):
    __slots__ = ("event_id", "trace_id", "span_id", "parent_span_id", "actor_id", "project_id", "session_id", "wall_time", "lamport", "seq", "phase", "determinism", "effect", "capture_mode", "attributes", "sdk", "replay", "workflow_start", "workflow_end", "model_request", "model_response", "tool_start", "tool_end", "retrieval_start", "retrieval_end", "memory_op", "state_change", "cache_op", "router", "validation", "clock_read", "random_draw", "uuid_gen", "env_read", "input_await", "input", "step_start", "step_end", "error", "log", "sync", "checkpoint", "register_boundary", "model_stream_chunk", "raw_body", "uninstrumented_io")
    class AttributesEntry(_message.Message):
        __slots__ = ("key", "value")
        KEY_FIELD_NUMBER: _ClassVar[int]
        VALUE_FIELD_NUMBER: _ClassVar[int]
        key: str
        value: AttrValue
        def __init__(self, key: _Optional[str] = ..., value: _Optional[_Union[AttrValue, _Mapping]] = ...) -> None: ...
    EVENT_ID_FIELD_NUMBER: _ClassVar[int]
    TRACE_ID_FIELD_NUMBER: _ClassVar[int]
    SPAN_ID_FIELD_NUMBER: _ClassVar[int]
    PARENT_SPAN_ID_FIELD_NUMBER: _ClassVar[int]
    ACTOR_ID_FIELD_NUMBER: _ClassVar[int]
    PROJECT_ID_FIELD_NUMBER: _ClassVar[int]
    SESSION_ID_FIELD_NUMBER: _ClassVar[int]
    WALL_TIME_FIELD_NUMBER: _ClassVar[int]
    LAMPORT_FIELD_NUMBER: _ClassVar[int]
    SEQ_FIELD_NUMBER: _ClassVar[int]
    PHASE_FIELD_NUMBER: _ClassVar[int]
    DETERMINISM_FIELD_NUMBER: _ClassVar[int]
    EFFECT_FIELD_NUMBER: _ClassVar[int]
    CAPTURE_MODE_FIELD_NUMBER: _ClassVar[int]
    ATTRIBUTES_FIELD_NUMBER: _ClassVar[int]
    SDK_FIELD_NUMBER: _ClassVar[int]
    REPLAY_FIELD_NUMBER: _ClassVar[int]
    WORKFLOW_START_FIELD_NUMBER: _ClassVar[int]
    WORKFLOW_END_FIELD_NUMBER: _ClassVar[int]
    MODEL_REQUEST_FIELD_NUMBER: _ClassVar[int]
    MODEL_RESPONSE_FIELD_NUMBER: _ClassVar[int]
    TOOL_START_FIELD_NUMBER: _ClassVar[int]
    TOOL_END_FIELD_NUMBER: _ClassVar[int]
    RETRIEVAL_START_FIELD_NUMBER: _ClassVar[int]
    RETRIEVAL_END_FIELD_NUMBER: _ClassVar[int]
    MEMORY_OP_FIELD_NUMBER: _ClassVar[int]
    STATE_CHANGE_FIELD_NUMBER: _ClassVar[int]
    CACHE_OP_FIELD_NUMBER: _ClassVar[int]
    ROUTER_FIELD_NUMBER: _ClassVar[int]
    VALIDATION_FIELD_NUMBER: _ClassVar[int]
    CLOCK_READ_FIELD_NUMBER: _ClassVar[int]
    RANDOM_DRAW_FIELD_NUMBER: _ClassVar[int]
    UUID_GEN_FIELD_NUMBER: _ClassVar[int]
    ENV_READ_FIELD_NUMBER: _ClassVar[int]
    INPUT_AWAIT_FIELD_NUMBER: _ClassVar[int]
    INPUT_FIELD_NUMBER: _ClassVar[int]
    STEP_START_FIELD_NUMBER: _ClassVar[int]
    STEP_END_FIELD_NUMBER: _ClassVar[int]
    ERROR_FIELD_NUMBER: _ClassVar[int]
    LOG_FIELD_NUMBER: _ClassVar[int]
    SYNC_FIELD_NUMBER: _ClassVar[int]
    CHECKPOINT_FIELD_NUMBER: _ClassVar[int]
    REGISTER_BOUNDARY_FIELD_NUMBER: _ClassVar[int]
    MODEL_STREAM_CHUNK_FIELD_NUMBER: _ClassVar[int]
    RAW_BODY_FIELD_NUMBER: _ClassVar[int]
    UNINSTRUMENTED_IO_FIELD_NUMBER: _ClassVar[int]
    event_id: str
    trace_id: str
    span_id: str
    parent_span_id: str
    actor_id: str
    project_id: str
    session_id: str
    wall_time: _timestamp_pb2.Timestamp
    lamport: int
    seq: int
    phase: Phase
    determinism: Determinism
    effect: Effect
    capture_mode: CaptureMode
    attributes: _containers.MessageMap[str, AttrValue]
    sdk: Sdk
    replay: ReplayInfo
    workflow_start: WorkflowStart
    workflow_end: WorkflowEnd
    model_request: ModelRequest
    model_response: ModelResponse
    tool_start: ToolStart
    tool_end: ToolEnd
    retrieval_start: RetrievalStart
    retrieval_end: RetrievalEnd
    memory_op: MemoryOp
    state_change: StateChange
    cache_op: CacheOp
    router: RouterDecision
    validation: Validation
    clock_read: ClockRead
    random_draw: RandomDraw
    uuid_gen: UuidGen
    env_read: EnvRead
    input_await: ExternalInputAwait
    input: ExternalInput
    step_start: StepStart
    step_end: StepEnd
    error: ErrorRaised
    log: Log
    sync: SyncPoint
    checkpoint: CheckpointRef
    register_boundary: RegisterBoundary
    model_stream_chunk: ModelStreamChunk
    raw_body: RawBody
    uninstrumented_io: UninstrumentedIO
    def __init__(self, event_id: _Optional[str] = ..., trace_id: _Optional[str] = ..., span_id: _Optional[str] = ..., parent_span_id: _Optional[str] = ..., actor_id: _Optional[str] = ..., project_id: _Optional[str] = ..., session_id: _Optional[str] = ..., wall_time: _Optional[_Union[datetime.datetime, _timestamp_pb2.Timestamp, _Mapping]] = ..., lamport: _Optional[int] = ..., seq: _Optional[int] = ..., phase: _Optional[_Union[Phase, str]] = ..., determinism: _Optional[_Union[Determinism, str]] = ..., effect: _Optional[_Union[Effect, str]] = ..., capture_mode: _Optional[_Union[CaptureMode, str]] = ..., attributes: _Optional[_Mapping[str, AttrValue]] = ..., sdk: _Optional[_Union[Sdk, _Mapping]] = ..., replay: _Optional[_Union[ReplayInfo, _Mapping]] = ..., workflow_start: _Optional[_Union[WorkflowStart, _Mapping]] = ..., workflow_end: _Optional[_Union[WorkflowEnd, _Mapping]] = ..., model_request: _Optional[_Union[ModelRequest, _Mapping]] = ..., model_response: _Optional[_Union[ModelResponse, _Mapping]] = ..., tool_start: _Optional[_Union[ToolStart, _Mapping]] = ..., tool_end: _Optional[_Union[ToolEnd, _Mapping]] = ..., retrieval_start: _Optional[_Union[RetrievalStart, _Mapping]] = ..., retrieval_end: _Optional[_Union[RetrievalEnd, _Mapping]] = ..., memory_op: _Optional[_Union[MemoryOp, _Mapping]] = ..., state_change: _Optional[_Union[StateChange, _Mapping]] = ..., cache_op: _Optional[_Union[CacheOp, _Mapping]] = ..., router: _Optional[_Union[RouterDecision, _Mapping]] = ..., validation: _Optional[_Union[Validation, _Mapping]] = ..., clock_read: _Optional[_Union[ClockRead, _Mapping]] = ..., random_draw: _Optional[_Union[RandomDraw, _Mapping]] = ..., uuid_gen: _Optional[_Union[UuidGen, _Mapping]] = ..., env_read: _Optional[_Union[EnvRead, _Mapping]] = ..., input_await: _Optional[_Union[ExternalInputAwait, _Mapping]] = ..., input: _Optional[_Union[ExternalInput, _Mapping]] = ..., step_start: _Optional[_Union[StepStart, _Mapping]] = ..., step_end: _Optional[_Union[StepEnd, _Mapping]] = ..., error: _Optional[_Union[ErrorRaised, _Mapping]] = ..., log: _Optional[_Union[Log, _Mapping]] = ..., sync: _Optional[_Union[SyncPoint, _Mapping]] = ..., checkpoint: _Optional[_Union[CheckpointRef, _Mapping]] = ..., register_boundary: _Optional[_Union[RegisterBoundary, _Mapping]] = ..., model_stream_chunk: _Optional[_Union[ModelStreamChunk, _Mapping]] = ..., raw_body: _Optional[_Union[RawBody, _Mapping]] = ..., uninstrumented_io: _Optional[_Union[UninstrumentedIO, _Mapping]] = ...) -> None: ...

class AttrValue(_message.Message):
    __slots__ = ("s", "n", "b")
    S_FIELD_NUMBER: _ClassVar[int]
    N_FIELD_NUMBER: _ClassVar[int]
    B_FIELD_NUMBER: _ClassVar[int]
    s: str
    n: float
    b: bool
    def __init__(self, s: _Optional[str] = ..., n: _Optional[float] = ..., b: _Optional[bool] = ...) -> None: ...

class Sdk(_message.Message):
    __slots__ = ("lang", "version", "adapter")
    LANG_FIELD_NUMBER: _ClassVar[int]
    VERSION_FIELD_NUMBER: _ClassVar[int]
    ADAPTER_FIELD_NUMBER: _ClassVar[int]
    lang: str
    version: str
    adapter: str
    def __init__(self, lang: _Optional[str] = ..., version: _Optional[str] = ..., adapter: _Optional[str] = ...) -> None: ...

class ReplayInfo(_message.Message):
    __slots__ = ("replay_of", "source_span", "served_from_ledger")
    REPLAY_OF_FIELD_NUMBER: _ClassVar[int]
    SOURCE_SPAN_FIELD_NUMBER: _ClassVar[int]
    SERVED_FROM_LEDGER_FIELD_NUMBER: _ClassVar[int]
    replay_of: str
    source_span: str
    served_from_ledger: bool
    def __init__(self, replay_of: _Optional[str] = ..., source_span: _Optional[str] = ..., served_from_ledger: _Optional[bool] = ...) -> None: ...

class Value(_message.Message):
    __slots__ = ("inline", "blob", "media_type", "digest", "size_bytes", "derived_from", "redactions", "capture_incomplete")
    INLINE_FIELD_NUMBER: _ClassVar[int]
    BLOB_FIELD_NUMBER: _ClassVar[int]
    MEDIA_TYPE_FIELD_NUMBER: _ClassVar[int]
    DIGEST_FIELD_NUMBER: _ClassVar[int]
    SIZE_BYTES_FIELD_NUMBER: _ClassVar[int]
    DERIVED_FROM_FIELD_NUMBER: _ClassVar[int]
    REDACTIONS_FIELD_NUMBER: _ClassVar[int]
    CAPTURE_INCOMPLETE_FIELD_NUMBER: _ClassVar[int]
    inline: bytes
    blob: BlobRef
    media_type: str
    digest: bytes
    size_bytes: int
    derived_from: _containers.RepeatedCompositeFieldContainer[DataRef]
    redactions: _containers.RepeatedCompositeFieldContainer[Redaction]
    capture_incomplete: bool
    def __init__(self, inline: _Optional[bytes] = ..., blob: _Optional[_Union[BlobRef, _Mapping]] = ..., media_type: _Optional[str] = ..., digest: _Optional[bytes] = ..., size_bytes: _Optional[int] = ..., derived_from: _Optional[_Iterable[_Union[DataRef, _Mapping]]] = ..., redactions: _Optional[_Iterable[_Union[Redaction, _Mapping]]] = ..., capture_incomplete: _Optional[bool] = ...) -> None: ...

class BlobRef(_message.Message):
    __slots__ = ("digest", "size_bytes", "preview")
    DIGEST_FIELD_NUMBER: _ClassVar[int]
    SIZE_BYTES_FIELD_NUMBER: _ClassVar[int]
    PREVIEW_FIELD_NUMBER: _ClassVar[int]
    digest: bytes
    size_bytes: int
    preview: str
    def __init__(self, digest: _Optional[bytes] = ..., size_bytes: _Optional[int] = ..., preview: _Optional[str] = ...) -> None: ...

class DataRef(_message.Message):
    __slots__ = ("event_id", "field_path", "transform", "kind", "detail")
    EVENT_ID_FIELD_NUMBER: _ClassVar[int]
    FIELD_PATH_FIELD_NUMBER: _ClassVar[int]
    TRANSFORM_FIELD_NUMBER: _ClassVar[int]
    KIND_FIELD_NUMBER: _ClassVar[int]
    DETAIL_FIELD_NUMBER: _ClassVar[int]
    event_id: str
    field_path: str
    transform: str
    kind: str
    detail: str
    def __init__(self, event_id: _Optional[str] = ..., field_path: _Optional[str] = ..., transform: _Optional[str] = ..., kind: _Optional[str] = ..., detail: _Optional[str] = ...) -> None: ...

class Redaction(_message.Message):
    __slots__ = ("json_path", "detector")
    JSON_PATH_FIELD_NUMBER: _ClassVar[int]
    DETECTOR_FIELD_NUMBER: _ClassVar[int]
    json_path: str
    detector: str
    def __init__(self, json_path: _Optional[str] = ..., detector: _Optional[str] = ...) -> None: ...

class BoundaryCall(_message.Message):
    __slots__ = ("boundary_id", "invocation_index", "input")
    BOUNDARY_ID_FIELD_NUMBER: _ClassVar[int]
    INVOCATION_INDEX_FIELD_NUMBER: _ClassVar[int]
    INPUT_FIELD_NUMBER: _ClassVar[int]
    boundary_id: str
    invocation_index: int
    input: Value
    def __init__(self, boundary_id: _Optional[str] = ..., invocation_index: _Optional[int] = ..., input: _Optional[_Union[Value, _Mapping]] = ...) -> None: ...

class BoundaryResult(_message.Message):
    __slots__ = ("output", "status", "error", "metrics")
    OUTPUT_FIELD_NUMBER: _ClassVar[int]
    STATUS_FIELD_NUMBER: _ClassVar[int]
    ERROR_FIELD_NUMBER: _ClassVar[int]
    METRICS_FIELD_NUMBER: _ClassVar[int]
    output: Value
    status: Status
    error: ErrorDetail
    metrics: Metrics
    def __init__(self, output: _Optional[_Union[Value, _Mapping]] = ..., status: _Optional[_Union[Status, str]] = ..., error: _Optional[_Union[ErrorDetail, _Mapping]] = ..., metrics: _Optional[_Union[Metrics, _Mapping]] = ...) -> None: ...

class ErrorDetail(_message.Message):
    __slots__ = ("type", "message", "retryable", "http_status", "stacktrace", "handled")
    TYPE_FIELD_NUMBER: _ClassVar[int]
    MESSAGE_FIELD_NUMBER: _ClassVar[int]
    RETRYABLE_FIELD_NUMBER: _ClassVar[int]
    HTTP_STATUS_FIELD_NUMBER: _ClassVar[int]
    STACKTRACE_FIELD_NUMBER: _ClassVar[int]
    HANDLED_FIELD_NUMBER: _ClassVar[int]
    type: str
    message: str
    retryable: bool
    http_status: int
    stacktrace: str
    handled: bool
    def __init__(self, type: _Optional[str] = ..., message: _Optional[str] = ..., retryable: _Optional[bool] = ..., http_status: _Optional[int] = ..., stacktrace: _Optional[str] = ..., handled: _Optional[bool] = ...) -> None: ...

class Metrics(_message.Message):
    __slots__ = ("duration_ms", "cost_usd", "tokens_in", "tokens_out", "tokens_cached", "ttft_ms", "retry_index")
    DURATION_MS_FIELD_NUMBER: _ClassVar[int]
    COST_USD_FIELD_NUMBER: _ClassVar[int]
    TOKENS_IN_FIELD_NUMBER: _ClassVar[int]
    TOKENS_OUT_FIELD_NUMBER: _ClassVar[int]
    TOKENS_CACHED_FIELD_NUMBER: _ClassVar[int]
    TTFT_MS_FIELD_NUMBER: _ClassVar[int]
    RETRY_INDEX_FIELD_NUMBER: _ClassVar[int]
    duration_ms: float
    cost_usd: float
    tokens_in: int
    tokens_out: int
    tokens_cached: int
    ttft_ms: float
    retry_index: int
    def __init__(self, duration_ms: _Optional[float] = ..., cost_usd: _Optional[float] = ..., tokens_in: _Optional[int] = ..., tokens_out: _Optional[int] = ..., tokens_cached: _Optional[int] = ..., ttft_ms: _Optional[float] = ..., retry_index: _Optional[int] = ...) -> None: ...

class RegisterBoundary(_message.Message):
    __slots__ = ("boundary_id", "determinism", "effect", "schema_hash", "capabilities", "source", "registry_complete")
    class CapabilitiesEntry(_message.Message):
        __slots__ = ("key", "value")
        KEY_FIELD_NUMBER: _ClassVar[int]
        VALUE_FIELD_NUMBER: _ClassVar[int]
        key: str
        value: str
        def __init__(self, key: _Optional[str] = ..., value: _Optional[str] = ...) -> None: ...
    BOUNDARY_ID_FIELD_NUMBER: _ClassVar[int]
    DETERMINISM_FIELD_NUMBER: _ClassVar[int]
    EFFECT_FIELD_NUMBER: _ClassVar[int]
    SCHEMA_HASH_FIELD_NUMBER: _ClassVar[int]
    CAPABILITIES_FIELD_NUMBER: _ClassVar[int]
    SOURCE_FIELD_NUMBER: _ClassVar[int]
    REGISTRY_COMPLETE_FIELD_NUMBER: _ClassVar[int]
    boundary_id: str
    determinism: Determinism
    effect: Effect
    schema_hash: bytes
    capabilities: _containers.ScalarMap[str, str]
    source: str
    registry_complete: bool
    def __init__(self, boundary_id: _Optional[str] = ..., determinism: _Optional[_Union[Determinism, str]] = ..., effect: _Optional[_Union[Effect, str]] = ..., schema_hash: _Optional[bytes] = ..., capabilities: _Optional[_Mapping[str, str]] = ..., source: _Optional[str] = ..., registry_complete: _Optional[bool] = ...) -> None: ...

class WorkflowStart(_message.Message):
    __slots__ = ("call", "workflow_name", "tags", "env", "start_checkpoint_id", "env_manifest_digest", "framework", "framework_version")
    CALL_FIELD_NUMBER: _ClassVar[int]
    WORKFLOW_NAME_FIELD_NUMBER: _ClassVar[int]
    TAGS_FIELD_NUMBER: _ClassVar[int]
    ENV_FIELD_NUMBER: _ClassVar[int]
    START_CHECKPOINT_ID_FIELD_NUMBER: _ClassVar[int]
    ENV_MANIFEST_DIGEST_FIELD_NUMBER: _ClassVar[int]
    FRAMEWORK_FIELD_NUMBER: _ClassVar[int]
    FRAMEWORK_VERSION_FIELD_NUMBER: _ClassVar[int]
    call: BoundaryCall
    workflow_name: str
    tags: _containers.RepeatedScalarFieldContainer[str]
    env: str
    start_checkpoint_id: str
    env_manifest_digest: str
    framework: str
    framework_version: str
    def __init__(self, call: _Optional[_Union[BoundaryCall, _Mapping]] = ..., workflow_name: _Optional[str] = ..., tags: _Optional[_Iterable[str]] = ..., env: _Optional[str] = ..., start_checkpoint_id: _Optional[str] = ..., env_manifest_digest: _Optional[str] = ..., framework: _Optional[str] = ..., framework_version: _Optional[str] = ...) -> None: ...

class WorkflowEnd(_message.Message):
    __slots__ = ("result", "replayability", "final_checkpoint_id")
    RESULT_FIELD_NUMBER: _ClassVar[int]
    REPLAYABILITY_FIELD_NUMBER: _ClassVar[int]
    FINAL_CHECKPOINT_ID_FIELD_NUMBER: _ClassVar[int]
    result: BoundaryResult
    replayability: ReplayabilityManifest
    final_checkpoint_id: str
    def __init__(self, result: _Optional[_Union[BoundaryResult, _Mapping]] = ..., replayability: _Optional[_Union[ReplayabilityManifest, _Mapping]] = ..., final_checkpoint_id: _Optional[str] = ...) -> None: ...

class ReplayabilityManifest(_message.Message):
    __slots__ = ("score", "band", "deductions", "boundary_coverage_pct")
    SCORE_FIELD_NUMBER: _ClassVar[int]
    BAND_FIELD_NUMBER: _ClassVar[int]
    DEDUCTIONS_FIELD_NUMBER: _ClassVar[int]
    BOUNDARY_COVERAGE_PCT_FIELD_NUMBER: _ClassVar[int]
    score: int
    band: str
    deductions: _containers.RepeatedCompositeFieldContainer[Deduction]
    boundary_coverage_pct: int
    def __init__(self, score: _Optional[int] = ..., band: _Optional[str] = ..., deductions: _Optional[_Iterable[_Union[Deduction, _Mapping]]] = ..., boundary_coverage_pct: _Optional[int] = ...) -> None: ...

class Deduction(_message.Message):
    __slots__ = ("code", "points", "detail")
    CODE_FIELD_NUMBER: _ClassVar[int]
    POINTS_FIELD_NUMBER: _ClassVar[int]
    DETAIL_FIELD_NUMBER: _ClassVar[int]
    code: str
    points: int
    detail: str
    def __init__(self, code: _Optional[str] = ..., points: _Optional[int] = ..., detail: _Optional[str] = ...) -> None: ...

class SamplingParams(_message.Message):
    __slots__ = ("temperature", "max_tokens", "top_p", "top_k", "stop", "frequency_penalty", "presence_penalty", "tool_choice", "provider_flags")
    class ProviderFlagsEntry(_message.Message):
        __slots__ = ("key", "value")
        KEY_FIELD_NUMBER: _ClassVar[int]
        VALUE_FIELD_NUMBER: _ClassVar[int]
        key: str
        value: str
        def __init__(self, key: _Optional[str] = ..., value: _Optional[str] = ...) -> None: ...
    TEMPERATURE_FIELD_NUMBER: _ClassVar[int]
    MAX_TOKENS_FIELD_NUMBER: _ClassVar[int]
    TOP_P_FIELD_NUMBER: _ClassVar[int]
    TOP_K_FIELD_NUMBER: _ClassVar[int]
    STOP_FIELD_NUMBER: _ClassVar[int]
    FREQUENCY_PENALTY_FIELD_NUMBER: _ClassVar[int]
    PRESENCE_PENALTY_FIELD_NUMBER: _ClassVar[int]
    TOOL_CHOICE_FIELD_NUMBER: _ClassVar[int]
    PROVIDER_FLAGS_FIELD_NUMBER: _ClassVar[int]
    temperature: float
    max_tokens: int
    top_p: float
    top_k: float
    stop: _containers.RepeatedScalarFieldContainer[str]
    frequency_penalty: float
    presence_penalty: float
    tool_choice: str
    provider_flags: _containers.ScalarMap[str, str]
    def __init__(self, temperature: _Optional[float] = ..., max_tokens: _Optional[int] = ..., top_p: _Optional[float] = ..., top_k: _Optional[float] = ..., stop: _Optional[_Iterable[str]] = ..., frequency_penalty: _Optional[float] = ..., presence_penalty: _Optional[float] = ..., tool_choice: _Optional[str] = ..., provider_flags: _Optional[_Mapping[str, str]] = ...) -> None: ...

class ToolSchemaRef(_message.Message):
    __slots__ = ("name", "schema")
    NAME_FIELD_NUMBER: _ClassVar[int]
    SCHEMA_FIELD_NUMBER: _ClassVar[int]
    name: str
    schema: Value
    def __init__(self, name: _Optional[str] = ..., schema: _Optional[_Union[Value, _Mapping]] = ...) -> None: ...

class ToolCallRequest(_message.Message):
    __slots__ = ("tool_call_id", "name", "arguments")
    TOOL_CALL_ID_FIELD_NUMBER: _ClassVar[int]
    NAME_FIELD_NUMBER: _ClassVar[int]
    ARGUMENTS_FIELD_NUMBER: _ClassVar[int]
    tool_call_id: str
    name: str
    arguments: Value
    def __init__(self, tool_call_id: _Optional[str] = ..., name: _Optional[str] = ..., arguments: _Optional[_Union[Value, _Mapping]] = ...) -> None: ...

class ModelRequest(_message.Message):
    __slots__ = ("call", "provider", "model_alias", "params", "tools_offered", "seed", "response_format", "stream")
    CALL_FIELD_NUMBER: _ClassVar[int]
    PROVIDER_FIELD_NUMBER: _ClassVar[int]
    MODEL_ALIAS_FIELD_NUMBER: _ClassVar[int]
    PARAMS_FIELD_NUMBER: _ClassVar[int]
    TOOLS_OFFERED_FIELD_NUMBER: _ClassVar[int]
    SEED_FIELD_NUMBER: _ClassVar[int]
    RESPONSE_FORMAT_FIELD_NUMBER: _ClassVar[int]
    STREAM_FIELD_NUMBER: _ClassVar[int]
    call: BoundaryCall
    provider: str
    model_alias: str
    params: SamplingParams
    tools_offered: _containers.RepeatedCompositeFieldContainer[ToolSchemaRef]
    seed: int
    response_format: Value
    stream: bool
    def __init__(self, call: _Optional[_Union[BoundaryCall, _Mapping]] = ..., provider: _Optional[str] = ..., model_alias: _Optional[str] = ..., params: _Optional[_Union[SamplingParams, _Mapping]] = ..., tools_offered: _Optional[_Iterable[_Union[ToolSchemaRef, _Mapping]]] = ..., seed: _Optional[int] = ..., response_format: _Optional[_Union[Value, _Mapping]] = ..., stream: _Optional[bool] = ...) -> None: ...

class ModelResponse(_message.Message):
    __slots__ = ("result", "model_snapshot", "finish_reason", "tool_calls", "provider_response_id", "api_version", "deployment", "snapshot_unavailable_reason")
    RESULT_FIELD_NUMBER: _ClassVar[int]
    MODEL_SNAPSHOT_FIELD_NUMBER: _ClassVar[int]
    FINISH_REASON_FIELD_NUMBER: _ClassVar[int]
    TOOL_CALLS_FIELD_NUMBER: _ClassVar[int]
    PROVIDER_RESPONSE_ID_FIELD_NUMBER: _ClassVar[int]
    API_VERSION_FIELD_NUMBER: _ClassVar[int]
    DEPLOYMENT_FIELD_NUMBER: _ClassVar[int]
    SNAPSHOT_UNAVAILABLE_REASON_FIELD_NUMBER: _ClassVar[int]
    result: BoundaryResult
    model_snapshot: str
    finish_reason: str
    tool_calls: _containers.RepeatedCompositeFieldContainer[ToolCallRequest]
    provider_response_id: str
    api_version: str
    deployment: str
    snapshot_unavailable_reason: str
    def __init__(self, result: _Optional[_Union[BoundaryResult, _Mapping]] = ..., model_snapshot: _Optional[str] = ..., finish_reason: _Optional[str] = ..., tool_calls: _Optional[_Iterable[_Union[ToolCallRequest, _Mapping]]] = ..., provider_response_id: _Optional[str] = ..., api_version: _Optional[str] = ..., deployment: _Optional[str] = ..., snapshot_unavailable_reason: _Optional[str] = ...) -> None: ...

class ModelStreamChunk(_message.Message):
    __slots__ = ("ordinal", "delta_type", "delta", "cumulative_digest", "offset_ms", "final", "cancellation")
    ORDINAL_FIELD_NUMBER: _ClassVar[int]
    DELTA_TYPE_FIELD_NUMBER: _ClassVar[int]
    DELTA_FIELD_NUMBER: _ClassVar[int]
    CUMULATIVE_DIGEST_FIELD_NUMBER: _ClassVar[int]
    OFFSET_MS_FIELD_NUMBER: _ClassVar[int]
    FINAL_FIELD_NUMBER: _ClassVar[int]
    CANCELLATION_FIELD_NUMBER: _ClassVar[int]
    ordinal: int
    delta_type: str
    delta: Value
    cumulative_digest: bytes
    offset_ms: float
    final: bool
    cancellation: str
    def __init__(self, ordinal: _Optional[int] = ..., delta_type: _Optional[str] = ..., delta: _Optional[_Union[Value, _Mapping]] = ..., cumulative_digest: _Optional[bytes] = ..., offset_ms: _Optional[float] = ..., final: _Optional[bool] = ..., cancellation: _Optional[str] = ...) -> None: ...

class ToolStart(_message.Message):
    __slots__ = ("call", "tool_name", "tool_call_id", "kind", "schema_hash", "mcp")
    CALL_FIELD_NUMBER: _ClassVar[int]
    TOOL_NAME_FIELD_NUMBER: _ClassVar[int]
    TOOL_CALL_ID_FIELD_NUMBER: _ClassVar[int]
    KIND_FIELD_NUMBER: _ClassVar[int]
    SCHEMA_HASH_FIELD_NUMBER: _ClassVar[int]
    MCP_FIELD_NUMBER: _ClassVar[int]
    call: BoundaryCall
    tool_name: str
    tool_call_id: str
    kind: str
    schema_hash: bytes
    mcp: McpInfo
    def __init__(self, call: _Optional[_Union[BoundaryCall, _Mapping]] = ..., tool_name: _Optional[str] = ..., tool_call_id: _Optional[str] = ..., kind: _Optional[str] = ..., schema_hash: _Optional[bytes] = ..., mcp: _Optional[_Union[McpInfo, _Mapping]] = ...) -> None: ...

class McpInfo(_message.Message):
    __slots__ = ("server", "transport")
    SERVER_FIELD_NUMBER: _ClassVar[int]
    TRANSPORT_FIELD_NUMBER: _ClassVar[int]
    server: str
    transport: str
    def __init__(self, server: _Optional[str] = ..., transport: _Optional[str] = ...) -> None: ...

class ToolEnd(_message.Message):
    __slots__ = ("result",)
    RESULT_FIELD_NUMBER: _ClassVar[int]
    result: BoundaryResult
    def __init__(self, result: _Optional[_Union[BoundaryResult, _Mapping]] = ...) -> None: ...

class IndexPin(_message.Message):
    __slots__ = ("index", "version", "content_hash")
    INDEX_FIELD_NUMBER: _ClassVar[int]
    VERSION_FIELD_NUMBER: _ClassVar[int]
    CONTENT_HASH_FIELD_NUMBER: _ClassVar[int]
    index: str
    version: str
    content_hash: bytes
    def __init__(self, index: _Optional[str] = ..., version: _Optional[str] = ..., content_hash: _Optional[bytes] = ...) -> None: ...

class RetrievalStart(_message.Message):
    __slots__ = ("call", "index", "top_k", "filters", "embedding_model", "query_embedding")
    CALL_FIELD_NUMBER: _ClassVar[int]
    INDEX_FIELD_NUMBER: _ClassVar[int]
    TOP_K_FIELD_NUMBER: _ClassVar[int]
    FILTERS_FIELD_NUMBER: _ClassVar[int]
    EMBEDDING_MODEL_FIELD_NUMBER: _ClassVar[int]
    QUERY_EMBEDDING_FIELD_NUMBER: _ClassVar[int]
    call: BoundaryCall
    index: IndexPin
    top_k: int
    filters: Value
    embedding_model: str
    query_embedding: Value
    def __init__(self, call: _Optional[_Union[BoundaryCall, _Mapping]] = ..., index: _Optional[_Union[IndexPin, _Mapping]] = ..., top_k: _Optional[int] = ..., filters: _Optional[_Union[Value, _Mapping]] = ..., embedding_model: _Optional[str] = ..., query_embedding: _Optional[_Union[Value, _Mapping]] = ...) -> None: ...

class Rerank(_message.Message):
    __slots__ = ("model", "kept", "dropped")
    MODEL_FIELD_NUMBER: _ClassVar[int]
    KEPT_FIELD_NUMBER: _ClassVar[int]
    DROPPED_FIELD_NUMBER: _ClassVar[int]
    model: str
    kept: int
    dropped: int
    def __init__(self, model: _Optional[str] = ..., kept: _Optional[int] = ..., dropped: _Optional[int] = ...) -> None: ...

class Candidate(_message.Message):
    __slots__ = ("doc_id", "content", "score", "rerank_score", "metadata", "source_uri")
    DOC_ID_FIELD_NUMBER: _ClassVar[int]
    CONTENT_FIELD_NUMBER: _ClassVar[int]
    SCORE_FIELD_NUMBER: _ClassVar[int]
    RERANK_SCORE_FIELD_NUMBER: _ClassVar[int]
    METADATA_FIELD_NUMBER: _ClassVar[int]
    SOURCE_URI_FIELD_NUMBER: _ClassVar[int]
    doc_id: str
    content: Value
    score: float
    rerank_score: float
    metadata: Value
    source_uri: str
    def __init__(self, doc_id: _Optional[str] = ..., content: _Optional[_Union[Value, _Mapping]] = ..., score: _Optional[float] = ..., rerank_score: _Optional[float] = ..., metadata: _Optional[_Union[Value, _Mapping]] = ..., source_uri: _Optional[str] = ...) -> None: ...

class RetrievalEnd(_message.Message):
    __slots__ = ("result", "candidates", "threshold", "post_filter_count", "rerank")
    RESULT_FIELD_NUMBER: _ClassVar[int]
    CANDIDATES_FIELD_NUMBER: _ClassVar[int]
    THRESHOLD_FIELD_NUMBER: _ClassVar[int]
    POST_FILTER_COUNT_FIELD_NUMBER: _ClassVar[int]
    RERANK_FIELD_NUMBER: _ClassVar[int]
    result: BoundaryResult
    candidates: _containers.RepeatedCompositeFieldContainer[Candidate]
    threshold: float
    post_filter_count: int
    rerank: Rerank
    def __init__(self, result: _Optional[_Union[BoundaryResult, _Mapping]] = ..., candidates: _Optional[_Iterable[_Union[Candidate, _Mapping]]] = ..., threshold: _Optional[float] = ..., post_filter_count: _Optional[int] = ..., rerank: _Optional[_Union[Rerank, _Mapping]] = ...) -> None: ...

class MemoryOp(_message.Message):
    __slots__ = ("call", "op", "keys", "result", "hit", "store_etag", "kind")
    class Op(int, metaclass=_enum_type_wrapper.EnumTypeWrapper):
        __slots__ = ()
        READ: _ClassVar[MemoryOp.Op]
        WRITE: _ClassVar[MemoryOp.Op]
        DELETE: _ClassVar[MemoryOp.Op]
        SCAN: _ClassVar[MemoryOp.Op]
    READ: MemoryOp.Op
    WRITE: MemoryOp.Op
    DELETE: MemoryOp.Op
    SCAN: MemoryOp.Op
    CALL_FIELD_NUMBER: _ClassVar[int]
    OP_FIELD_NUMBER: _ClassVar[int]
    KEYS_FIELD_NUMBER: _ClassVar[int]
    RESULT_FIELD_NUMBER: _ClassVar[int]
    HIT_FIELD_NUMBER: _ClassVar[int]
    STORE_ETAG_FIELD_NUMBER: _ClassVar[int]
    KIND_FIELD_NUMBER: _ClassVar[int]
    call: BoundaryCall
    op: MemoryOp.Op
    keys: _containers.RepeatedScalarFieldContainer[str]
    result: BoundaryResult
    hit: bool
    store_etag: str
    kind: str
    def __init__(self, call: _Optional[_Union[BoundaryCall, _Mapping]] = ..., op: _Optional[_Union[MemoryOp.Op, str]] = ..., keys: _Optional[_Iterable[str]] = ..., result: _Optional[_Union[BoundaryResult, _Mapping]] = ..., hit: _Optional[bool] = ..., store_etag: _Optional[str] = ..., kind: _Optional[str] = ...) -> None: ...

class StateChange(_message.Message):
    __slots__ = ("call", "scope", "path", "old", "new", "json_patch")
    CALL_FIELD_NUMBER: _ClassVar[int]
    SCOPE_FIELD_NUMBER: _ClassVar[int]
    PATH_FIELD_NUMBER: _ClassVar[int]
    OLD_FIELD_NUMBER: _ClassVar[int]
    NEW_FIELD_NUMBER: _ClassVar[int]
    JSON_PATCH_FIELD_NUMBER: _ClassVar[int]
    call: BoundaryCall
    scope: str
    path: str
    old: Value
    new: Value
    json_patch: Value
    def __init__(self, call: _Optional[_Union[BoundaryCall, _Mapping]] = ..., scope: _Optional[str] = ..., path: _Optional[str] = ..., old: _Optional[_Union[Value, _Mapping]] = ..., new: _Optional[_Union[Value, _Mapping]] = ..., json_patch: _Optional[_Union[Value, _Mapping]] = ...) -> None: ...

class CacheOp(_message.Message):
    __slots__ = ("call", "hit", "namespace", "value", "saved_cost_usd", "saved_ms")
    CALL_FIELD_NUMBER: _ClassVar[int]
    HIT_FIELD_NUMBER: _ClassVar[int]
    NAMESPACE_FIELD_NUMBER: _ClassVar[int]
    VALUE_FIELD_NUMBER: _ClassVar[int]
    SAVED_COST_USD_FIELD_NUMBER: _ClassVar[int]
    SAVED_MS_FIELD_NUMBER: _ClassVar[int]
    call: BoundaryCall
    hit: bool
    namespace: str
    value: Value
    saved_cost_usd: float
    saved_ms: float
    def __init__(self, call: _Optional[_Union[BoundaryCall, _Mapping]] = ..., hit: _Optional[bool] = ..., namespace: _Optional[str] = ..., value: _Optional[_Union[Value, _Mapping]] = ..., saved_cost_usd: _Optional[float] = ..., saved_ms: _Optional[float] = ...) -> None: ...

class Alternative(_message.Message):
    __slots__ = ("option", "score")
    OPTION_FIELD_NUMBER: _ClassVar[int]
    SCORE_FIELD_NUMBER: _ClassVar[int]
    option: str
    score: float
    def __init__(self, option: _Optional[str] = ..., score: _Optional[float] = ...) -> None: ...

class RouterDecision(_message.Message):
    __slots__ = ("call", "router_name", "strategy", "chosen", "chosen_score", "alternatives", "threshold", "reason")
    CALL_FIELD_NUMBER: _ClassVar[int]
    ROUTER_NAME_FIELD_NUMBER: _ClassVar[int]
    STRATEGY_FIELD_NUMBER: _ClassVar[int]
    CHOSEN_FIELD_NUMBER: _ClassVar[int]
    CHOSEN_SCORE_FIELD_NUMBER: _ClassVar[int]
    ALTERNATIVES_FIELD_NUMBER: _ClassVar[int]
    THRESHOLD_FIELD_NUMBER: _ClassVar[int]
    REASON_FIELD_NUMBER: _ClassVar[int]
    call: BoundaryCall
    router_name: str
    strategy: str
    chosen: str
    chosen_score: float
    alternatives: _containers.RepeatedCompositeFieldContainer[Alternative]
    threshold: float
    reason: str
    def __init__(self, call: _Optional[_Union[BoundaryCall, _Mapping]] = ..., router_name: _Optional[str] = ..., strategy: _Optional[str] = ..., chosen: _Optional[str] = ..., chosen_score: _Optional[float] = ..., alternatives: _Optional[_Iterable[_Union[Alternative, _Mapping]]] = ..., threshold: _Optional[float] = ..., reason: _Optional[str] = ...) -> None: ...

class ValidationFailure(_message.Message):
    __slots__ = ("path", "rule", "message")
    PATH_FIELD_NUMBER: _ClassVar[int]
    RULE_FIELD_NUMBER: _ClassVar[int]
    MESSAGE_FIELD_NUMBER: _ClassVar[int]
    path: str
    rule: str
    message: str
    def __init__(self, path: _Optional[str] = ..., rule: _Optional[str] = ..., message: _Optional[str] = ...) -> None: ...

class Validation(_message.Message):
    __slots__ = ("call", "validator", "validator_version", "rules_hash", "target_span_id", "passed", "failures", "attempt", "action_taken")
    CALL_FIELD_NUMBER: _ClassVar[int]
    VALIDATOR_FIELD_NUMBER: _ClassVar[int]
    VALIDATOR_VERSION_FIELD_NUMBER: _ClassVar[int]
    RULES_HASH_FIELD_NUMBER: _ClassVar[int]
    TARGET_SPAN_ID_FIELD_NUMBER: _ClassVar[int]
    PASSED_FIELD_NUMBER: _ClassVar[int]
    FAILURES_FIELD_NUMBER: _ClassVar[int]
    ATTEMPT_FIELD_NUMBER: _ClassVar[int]
    ACTION_TAKEN_FIELD_NUMBER: _ClassVar[int]
    call: BoundaryCall
    validator: str
    validator_version: str
    rules_hash: bytes
    target_span_id: str
    passed: bool
    failures: _containers.RepeatedCompositeFieldContainer[ValidationFailure]
    attempt: int
    action_taken: str
    def __init__(self, call: _Optional[_Union[BoundaryCall, _Mapping]] = ..., validator: _Optional[str] = ..., validator_version: _Optional[str] = ..., rules_hash: _Optional[bytes] = ..., target_span_id: _Optional[str] = ..., passed: _Optional[bool] = ..., failures: _Optional[_Iterable[_Union[ValidationFailure, _Mapping]]] = ..., attempt: _Optional[int] = ..., action_taken: _Optional[str] = ...) -> None: ...

class ClockRead(_message.Message):
    __slots__ = ("call", "value")
    CALL_FIELD_NUMBER: _ClassVar[int]
    VALUE_FIELD_NUMBER: _ClassVar[int]
    call: BoundaryCall
    value: _timestamp_pb2.Timestamp
    def __init__(self, call: _Optional[_Union[BoundaryCall, _Mapping]] = ..., value: _Optional[_Union[datetime.datetime, _timestamp_pb2.Timestamp, _Mapping]] = ...) -> None: ...

class RandomDraw(_message.Message):
    __slots__ = ("call", "distribution", "params", "drawn", "seed_state")
    CALL_FIELD_NUMBER: _ClassVar[int]
    DISTRIBUTION_FIELD_NUMBER: _ClassVar[int]
    PARAMS_FIELD_NUMBER: _ClassVar[int]
    DRAWN_FIELD_NUMBER: _ClassVar[int]
    SEED_STATE_FIELD_NUMBER: _ClassVar[int]
    call: BoundaryCall
    distribution: str
    params: Value
    drawn: Value
    seed_state: Value
    def __init__(self, call: _Optional[_Union[BoundaryCall, _Mapping]] = ..., distribution: _Optional[str] = ..., params: _Optional[_Union[Value, _Mapping]] = ..., drawn: _Optional[_Union[Value, _Mapping]] = ..., seed_state: _Optional[_Union[Value, _Mapping]] = ...) -> None: ...

class UuidGen(_message.Message):
    __slots__ = ("call", "value")
    CALL_FIELD_NUMBER: _ClassVar[int]
    VALUE_FIELD_NUMBER: _ClassVar[int]
    call: BoundaryCall
    value: str
    def __init__(self, call: _Optional[_Union[BoundaryCall, _Mapping]] = ..., value: _Optional[str] = ...) -> None: ...

class EnvRead(_message.Message):
    __slots__ = ("call", "names", "values")
    CALL_FIELD_NUMBER: _ClassVar[int]
    NAMES_FIELD_NUMBER: _ClassVar[int]
    VALUES_FIELD_NUMBER: _ClassVar[int]
    call: BoundaryCall
    names: _containers.RepeatedScalarFieldContainer[str]
    values: Value
    def __init__(self, call: _Optional[_Union[BoundaryCall, _Mapping]] = ..., names: _Optional[_Iterable[str]] = ..., values: _Optional[_Union[Value, _Mapping]] = ...) -> None: ...

class ExternalInputAwait(_message.Message):
    __slots__ = ("call", "descriptor", "requested_of")
    CALL_FIELD_NUMBER: _ClassVar[int]
    DESCRIPTOR_FIELD_NUMBER: _ClassVar[int]
    REQUESTED_OF_FIELD_NUMBER: _ClassVar[int]
    call: BoundaryCall
    descriptor: Value
    requested_of: str
    def __init__(self, call: _Optional[_Union[BoundaryCall, _Mapping]] = ..., descriptor: _Optional[_Union[Value, _Mapping]] = ..., requested_of: _Optional[str] = ...) -> None: ...

class ExternalInput(_message.Message):
    __slots__ = ("call", "payload", "source", "comment")
    CALL_FIELD_NUMBER: _ClassVar[int]
    PAYLOAD_FIELD_NUMBER: _ClassVar[int]
    SOURCE_FIELD_NUMBER: _ClassVar[int]
    COMMENT_FIELD_NUMBER: _ClassVar[int]
    call: BoundaryCall
    payload: Value
    source: str
    comment: str
    def __init__(self, call: _Optional[_Union[BoundaryCall, _Mapping]] = ..., payload: _Optional[_Union[Value, _Mapping]] = ..., source: _Optional[str] = ..., comment: _Optional[str] = ...) -> None: ...

class StepStart(_message.Message):
    __slots__ = ("call",)
    CALL_FIELD_NUMBER: _ClassVar[int]
    call: BoundaryCall
    def __init__(self, call: _Optional[_Union[BoundaryCall, _Mapping]] = ...) -> None: ...

class StepEnd(_message.Message):
    __slots__ = ("result",)
    RESULT_FIELD_NUMBER: _ClassVar[int]
    result: BoundaryResult
    def __init__(self, result: _Optional[_Union[BoundaryResult, _Mapping]] = ...) -> None: ...

class ErrorRaised(_message.Message):
    __slots__ = ("error", "source_span_id")
    ERROR_FIELD_NUMBER: _ClassVar[int]
    SOURCE_SPAN_ID_FIELD_NUMBER: _ClassVar[int]
    error: ErrorDetail
    source_span_id: str
    def __init__(self, error: _Optional[_Union[ErrorDetail, _Mapping]] = ..., source_span_id: _Optional[str] = ...) -> None: ...

class Log(_message.Message):
    __slots__ = ("level", "message", "data")
    LEVEL_FIELD_NUMBER: _ClassVar[int]
    MESSAGE_FIELD_NUMBER: _ClassVar[int]
    DATA_FIELD_NUMBER: _ClassVar[int]
    level: str
    message: str
    data: Value
    def __init__(self, level: _Optional[str] = ..., message: _Optional[str] = ..., data: _Optional[_Union[Value, _Mapping]] = ...) -> None: ...

class SyncPoint(_message.Message):
    __slots__ = ("happens_before",)
    HAPPENS_BEFORE_FIELD_NUMBER: _ClassVar[int]
    happens_before: _containers.RepeatedScalarFieldContainer[str]
    def __init__(self, happens_before: _Optional[_Iterable[str]] = ...) -> None: ...

class RawBody(_message.Message):
    __slots__ = ("type_url", "value")
    TYPE_URL_FIELD_NUMBER: _ClassVar[int]
    VALUE_FIELD_NUMBER: _ClassVar[int]
    type_url: str
    value: bytes
    def __init__(self, type_url: _Optional[str] = ..., value: _Optional[bytes] = ...) -> None: ...

class UninstrumentedIO(_message.Message):
    __slots__ = ("file", "line", "host", "detail")
    FILE_FIELD_NUMBER: _ClassVar[int]
    LINE_FIELD_NUMBER: _ClassVar[int]
    HOST_FIELD_NUMBER: _ClassVar[int]
    DETAIL_FIELD_NUMBER: _ClassVar[int]
    file: str
    line: int
    host: str
    detail: str
    def __init__(self, file: _Optional[str] = ..., line: _Optional[int] = ..., host: _Optional[str] = ..., detail: _Optional[str] = ...) -> None: ...

class CheckpointRef(_message.Message):
    __slots__ = ("checkpoint_id", "kind", "cas_digest")
    CHECKPOINT_ID_FIELD_NUMBER: _ClassVar[int]
    KIND_FIELD_NUMBER: _ClassVar[int]
    CAS_DIGEST_FIELD_NUMBER: _ClassVar[int]
    checkpoint_id: str
    kind: Checkpoint.Kind
    cas_digest: bytes
    def __init__(self, checkpoint_id: _Optional[str] = ..., kind: _Optional[_Union[Checkpoint.Kind, str]] = ..., cas_digest: _Optional[bytes] = ...) -> None: ...

class Checkpoint(_message.Message):
    __slots__ = ("checkpoint_id", "kind", "state", "memory", "env")
    class Kind(int, metaclass=_enum_type_wrapper.EnumTypeWrapper):
        __slots__ = ()
        WORKFLOW_START: _ClassVar[Checkpoint.Kind]
        PERIODIC: _ClassVar[Checkpoint.Kind]
        PRE_SPAN: _ClassVar[Checkpoint.Kind]
        FINAL: _ClassVar[Checkpoint.Kind]
    WORKFLOW_START: Checkpoint.Kind
    PERIODIC: Checkpoint.Kind
    PRE_SPAN: Checkpoint.Kind
    FINAL: Checkpoint.Kind
    class StateEntry(_message.Message):
        __slots__ = ("key", "value")
        KEY_FIELD_NUMBER: _ClassVar[int]
        VALUE_FIELD_NUMBER: _ClassVar[int]
        key: str
        value: Value
        def __init__(self, key: _Optional[str] = ..., value: _Optional[_Union[Value, _Mapping]] = ...) -> None: ...
    class MemoryEntry(_message.Message):
        __slots__ = ("key", "value")
        KEY_FIELD_NUMBER: _ClassVar[int]
        VALUE_FIELD_NUMBER: _ClassVar[int]
        key: str
        value: MemorySnapshot
        def __init__(self, key: _Optional[str] = ..., value: _Optional[_Union[MemorySnapshot, _Mapping]] = ...) -> None: ...
    CHECKPOINT_ID_FIELD_NUMBER: _ClassVar[int]
    KIND_FIELD_NUMBER: _ClassVar[int]
    STATE_FIELD_NUMBER: _ClassVar[int]
    MEMORY_FIELD_NUMBER: _ClassVar[int]
    ENV_FIELD_NUMBER: _ClassVar[int]
    checkpoint_id: str
    kind: Checkpoint.Kind
    state: _containers.MessageMap[str, Value]
    memory: _containers.MessageMap[str, MemorySnapshot]
    env: EnvManifest
    def __init__(self, checkpoint_id: _Optional[str] = ..., kind: _Optional[_Union[Checkpoint.Kind, str]] = ..., state: _Optional[_Mapping[str, Value]] = ..., memory: _Optional[_Mapping[str, MemorySnapshot]] = ..., env: _Optional[_Union[EnvManifest, _Mapping]] = ...) -> None: ...

class MemorySnapshot(_message.Message):
    __slots__ = ("full_dump", "cofr", "external")
    FULL_DUMP_FIELD_NUMBER: _ClassVar[int]
    COFR_FIELD_NUMBER: _ClassVar[int]
    EXTERNAL_FIELD_NUMBER: _ClassVar[int]
    full_dump: Value
    cofr: CofrEntries
    external: ExternalRef
    def __init__(self, full_dump: _Optional[_Union[Value, _Mapping]] = ..., cofr: _Optional[_Union[CofrEntries, _Mapping]] = ..., external: _Optional[_Union[ExternalRef, _Mapping]] = ...) -> None: ...

class CofrEntries(_message.Message):
    __slots__ = ("entries", "misses", "scans")
    class EntriesEntry(_message.Message):
        __slots__ = ("key", "value")
        KEY_FIELD_NUMBER: _ClassVar[int]
        VALUE_FIELD_NUMBER: _ClassVar[int]
        key: str
        value: Value
        def __init__(self, key: _Optional[str] = ..., value: _Optional[_Union[Value, _Mapping]] = ...) -> None: ...
    ENTRIES_FIELD_NUMBER: _ClassVar[int]
    MISSES_FIELD_NUMBER: _ClassVar[int]
    SCANS_FIELD_NUMBER: _ClassVar[int]
    entries: _containers.MessageMap[str, Value]
    misses: _containers.RepeatedScalarFieldContainer[str]
    scans: _containers.RepeatedCompositeFieldContainer[ScanRecord]
    def __init__(self, entries: _Optional[_Mapping[str, Value]] = ..., misses: _Optional[_Iterable[str]] = ..., scans: _Optional[_Iterable[_Union[ScanRecord, _Mapping]]] = ...) -> None: ...

class ScanRecord(_message.Message):
    __slots__ = ("predicate", "result_keys", "result_digest")
    PREDICATE_FIELD_NUMBER: _ClassVar[int]
    RESULT_KEYS_FIELD_NUMBER: _ClassVar[int]
    RESULT_DIGEST_FIELD_NUMBER: _ClassVar[int]
    predicate: Value
    result_keys: _containers.RepeatedScalarFieldContainer[str]
    result_digest: bytes
    def __init__(self, predicate: _Optional[_Union[Value, _Mapping]] = ..., result_keys: _Optional[_Iterable[str]] = ..., result_digest: _Optional[bytes] = ...) -> None: ...

class ExternalRef(_message.Message):
    __slots__ = ("store_version",)
    STORE_VERSION_FIELD_NUMBER: _ClassVar[int]
    store_version: str
    def __init__(self, store_version: _Optional[str] = ...) -> None: ...

class GitInfo(_message.Message):
    __slots__ = ("commit", "dirty", "remote", "branch")
    COMMIT_FIELD_NUMBER: _ClassVar[int]
    DIRTY_FIELD_NUMBER: _ClassVar[int]
    REMOTE_FIELD_NUMBER: _ClassVar[int]
    BRANCH_FIELD_NUMBER: _ClassVar[int]
    commit: str
    dirty: bool
    remote: str
    branch: str
    def __init__(self, commit: _Optional[str] = ..., dirty: _Optional[bool] = ..., remote: _Optional[str] = ..., branch: _Optional[str] = ...) -> None: ...

class RuntimeInfo(_message.Message):
    __slots__ = ("os", "arch", "runtime_version")
    OS_FIELD_NUMBER: _ClassVar[int]
    ARCH_FIELD_NUMBER: _ClassVar[int]
    RUNTIME_VERSION_FIELD_NUMBER: _ClassVar[int]
    os: str
    arch: str
    runtime_version: str
    def __init__(self, os: _Optional[str] = ..., arch: _Optional[str] = ..., runtime_version: _Optional[str] = ...) -> None: ...

class ModelPin(_message.Message):
    __slots__ = ("alias", "snapshot_id", "provider")
    ALIAS_FIELD_NUMBER: _ClassVar[int]
    SNAPSHOT_ID_FIELD_NUMBER: _ClassVar[int]
    PROVIDER_FIELD_NUMBER: _ClassVar[int]
    alias: str
    snapshot_id: str
    provider: str
    def __init__(self, alias: _Optional[str] = ..., snapshot_id: _Optional[str] = ..., provider: _Optional[str] = ...) -> None: ...

class PromptPin(_message.Message):
    __slots__ = ("template_id", "hash")
    TEMPLATE_ID_FIELD_NUMBER: _ClassVar[int]
    HASH_FIELD_NUMBER: _ClassVar[int]
    template_id: str
    hash: bytes
    def __init__(self, template_id: _Optional[str] = ..., hash: _Optional[bytes] = ...) -> None: ...

class ToolPin(_message.Message):
    __slots__ = ("boundary_id", "schema_hash")
    BOUNDARY_ID_FIELD_NUMBER: _ClassVar[int]
    SCHEMA_HASH_FIELD_NUMBER: _ClassVar[int]
    boundary_id: str
    schema_hash: bytes
    def __init__(self, boundary_id: _Optional[str] = ..., schema_hash: _Optional[bytes] = ...) -> None: ...

class EnvManifest(_message.Message):
    __slots__ = ("git", "runtime", "packages", "env_vars", "model_pins", "index_pins", "prompt_pins", "tool_pins", "secret_names")
    class PackagesEntry(_message.Message):
        __slots__ = ("key", "value")
        KEY_FIELD_NUMBER: _ClassVar[int]
        VALUE_FIELD_NUMBER: _ClassVar[int]
        key: str
        value: str
        def __init__(self, key: _Optional[str] = ..., value: _Optional[str] = ...) -> None: ...
    class EnvVarsEntry(_message.Message):
        __slots__ = ("key", "value")
        KEY_FIELD_NUMBER: _ClassVar[int]
        VALUE_FIELD_NUMBER: _ClassVar[int]
        key: str
        value: str
        def __init__(self, key: _Optional[str] = ..., value: _Optional[str] = ...) -> None: ...
    GIT_FIELD_NUMBER: _ClassVar[int]
    RUNTIME_FIELD_NUMBER: _ClassVar[int]
    PACKAGES_FIELD_NUMBER: _ClassVar[int]
    ENV_VARS_FIELD_NUMBER: _ClassVar[int]
    MODEL_PINS_FIELD_NUMBER: _ClassVar[int]
    INDEX_PINS_FIELD_NUMBER: _ClassVar[int]
    PROMPT_PINS_FIELD_NUMBER: _ClassVar[int]
    TOOL_PINS_FIELD_NUMBER: _ClassVar[int]
    SECRET_NAMES_FIELD_NUMBER: _ClassVar[int]
    git: GitInfo
    runtime: RuntimeInfo
    packages: _containers.ScalarMap[str, str]
    env_vars: _containers.ScalarMap[str, str]
    model_pins: _containers.RepeatedCompositeFieldContainer[ModelPin]
    index_pins: _containers.RepeatedCompositeFieldContainer[IndexPin]
    prompt_pins: _containers.RepeatedCompositeFieldContainer[PromptPin]
    tool_pins: _containers.RepeatedCompositeFieldContainer[ToolPin]
    secret_names: _containers.RepeatedScalarFieldContainer[str]
    def __init__(self, git: _Optional[_Union[GitInfo, _Mapping]] = ..., runtime: _Optional[_Union[RuntimeInfo, _Mapping]] = ..., packages: _Optional[_Mapping[str, str]] = ..., env_vars: _Optional[_Mapping[str, str]] = ..., model_pins: _Optional[_Iterable[_Union[ModelPin, _Mapping]]] = ..., index_pins: _Optional[_Iterable[_Union[IndexPin, _Mapping]]] = ..., prompt_pins: _Optional[_Iterable[_Union[PromptPin, _Mapping]]] = ..., tool_pins: _Optional[_Iterable[_Union[ToolPin, _Mapping]]] = ..., secret_names: _Optional[_Iterable[str]] = ...) -> None: ...

class BundleManifest(_message.Message):
    __slots__ = ("bundle_version", "trace_id", "created_at", "source_org", "source_project", "source_env", "replayability", "redaction_policy_applied", "content_index", "signature", "signer_public_key", "expires_at", "matchable")
    class ContentIndexEntry(_message.Message):
        __slots__ = ("key", "value")
        KEY_FIELD_NUMBER: _ClassVar[int]
        VALUE_FIELD_NUMBER: _ClassVar[int]
        key: str
        value: bytes
        def __init__(self, key: _Optional[str] = ..., value: _Optional[bytes] = ...) -> None: ...
    BUNDLE_VERSION_FIELD_NUMBER: _ClassVar[int]
    TRACE_ID_FIELD_NUMBER: _ClassVar[int]
    CREATED_AT_FIELD_NUMBER: _ClassVar[int]
    SOURCE_ORG_FIELD_NUMBER: _ClassVar[int]
    SOURCE_PROJECT_FIELD_NUMBER: _ClassVar[int]
    SOURCE_ENV_FIELD_NUMBER: _ClassVar[int]
    REPLAYABILITY_FIELD_NUMBER: _ClassVar[int]
    REDACTION_POLICY_APPLIED_FIELD_NUMBER: _ClassVar[int]
    CONTENT_INDEX_FIELD_NUMBER: _ClassVar[int]
    SIGNATURE_FIELD_NUMBER: _ClassVar[int]
    SIGNER_PUBLIC_KEY_FIELD_NUMBER: _ClassVar[int]
    EXPIRES_AT_FIELD_NUMBER: _ClassVar[int]
    MATCHABLE_FIELD_NUMBER: _ClassVar[int]
    bundle_version: str
    trace_id: str
    created_at: _timestamp_pb2.Timestamp
    source_org: str
    source_project: str
    source_env: str
    replayability: ReplayabilityManifest
    redaction_policy_applied: str
    content_index: _containers.ScalarMap[str, bytes]
    signature: bytes
    signer_public_key: bytes
    expires_at: _timestamp_pb2.Timestamp
    matchable: bool
    def __init__(self, bundle_version: _Optional[str] = ..., trace_id: _Optional[str] = ..., created_at: _Optional[_Union[datetime.datetime, _timestamp_pb2.Timestamp, _Mapping]] = ..., source_org: _Optional[str] = ..., source_project: _Optional[str] = ..., source_env: _Optional[str] = ..., replayability: _Optional[_Union[ReplayabilityManifest, _Mapping]] = ..., redaction_policy_applied: _Optional[str] = ..., content_index: _Optional[_Mapping[str, bytes]] = ..., signature: _Optional[bytes] = ..., signer_public_key: _Optional[bytes] = ..., expires_at: _Optional[_Union[datetime.datetime, _timestamp_pb2.Timestamp, _Mapping]] = ..., matchable: _Optional[bool] = ...) -> None: ...

class EventBatch(_message.Message):
    __slots__ = ("events",)
    EVENTS_FIELD_NUMBER: _ClassVar[int]
    events: _containers.RepeatedCompositeFieldContainer[Event]
    def __init__(self, events: _Optional[_Iterable[_Union[Event, _Mapping]]] = ...) -> None: ...
