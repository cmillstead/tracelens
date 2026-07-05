export type PayloadKind = "empty" | "json" | "chat" | "documents" | "blob";

export interface ValueMeta {
  mediaType: string | null;
  digest: string | null;
  sizeBytes: number | null;
  captureIncomplete: boolean;
  redactions: unknown[];
  blobPreview: string | null;
}

export interface DecodedPayload {
  kind: PayloadKind;
  payload: unknown;
  meta: ValueMeta | null;
}

export interface ProvenanceRef {
  path: string;
  event_id: string;
  field_path: string;
  transform: string;
  kind: string;
  detail: string;
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return value !== null && typeof value === "object" && !Array.isArray(value);
}

function numberFrom(value: unknown): number | null {
  if (typeof value === "number" && Number.isFinite(value)) return value;
  if (typeof value === "string" && value.trim() !== "") {
    const parsed = Number(value);
    return Number.isFinite(parsed) ? parsed : null;
  }
  return null;
}

function bytesToText(base64: string): string | null {
  try {
    if (typeof atob === "function") {
      const binary = atob(base64);
      const bytes = Uint8Array.from(binary, (char) => char.charCodeAt(0));
      return new TextDecoder().decode(bytes);
    }
  } catch {
    return null;
  }
  try {
    if (typeof Buffer !== "undefined") {
      return Buffer.from(base64, "base64").toString("utf8");
    }
  } catch {
    return null;
  }
  return null;
}

function parseText(text: string, mediaType: string | null): unknown {
  const trimmed = text.trim();
  if (mediaType?.includes("json") || trimmed.startsWith("{") || trimmed.startsWith("[")) {
    try {
      return JSON.parse(trimmed);
    } catch {
      return text;
    }
  }
  return text;
}

function isValueLike(value: unknown): value is Record<string, unknown> {
  if (!isRecord(value)) return false;
  return (
    "inline" in value ||
    "blob" in value ||
    "media_type" in value ||
    "mediaType" in value ||
    "capture_incomplete" in value ||
    "captureIncomplete" in value ||
    "derived_from" in value ||
    "derivedFrom" in value
  );
}

function normalizeMeta(value: Record<string, unknown>): ValueMeta {
  const blob = isRecord(value.blob) ? value.blob : null;
  return {
    mediaType: typeof value.media_type === "string" ? value.media_type : typeof value.mediaType === "string" ? value.mediaType : null,
    digest: typeof value.digest === "string" ? value.digest : null,
    sizeBytes: numberFrom(value.size_bytes ?? value.sizeBytes),
    captureIncomplete: Boolean(value.capture_incomplete ?? value.captureIncomplete),
    redactions: Array.isArray(value.redactions) ? value.redactions : [],
    blobPreview: blob && typeof blob.preview === "string" ? blob.preview : null,
  };
}

function isChatMessage(value: unknown): boolean {
  if (!isRecord(value)) return false;
  return typeof value.role === "string" && ("content" in value || "tool_calls" in value || "toolCalls" in value);
}

function chatMessages(payload: unknown): unknown[] | null {
  if (Array.isArray(payload) && payload.length > 0 && payload.every(isChatMessage)) return payload;
  if (isRecord(payload) && Array.isArray(payload.messages) && payload.messages.length > 0 && payload.messages.every(isChatMessage)) {
    return payload.messages;
  }
  return null;
}

function documentRows(payload: unknown): unknown[] | null {
  const rows = Array.isArray(payload)
    ? payload
    : isRecord(payload) && Array.isArray(payload.documents)
      ? payload.documents
      : isRecord(payload) && Array.isArray(payload.candidates)
        ? payload.candidates
        : isRecord(payload) && Array.isArray(payload.results)
          ? payload.results
          : null;
  if (!rows) return null;
  const looksLikeDocs = rows.some(
    (row) =>
      isRecord(row) &&
      ("score" in row || "rerank_score" in row || "doc_id" in row || "source_uri" in row) &&
      ("content" in row || "text" in row || "metadata" in row),
  );
  return looksLikeDocs ? rows : null;
}

function classifyPayload(payload: unknown, meta: ValueMeta | null): PayloadKind {
  if (payload === null || payload === undefined) return meta?.captureIncomplete || meta?.blobPreview ? "blob" : "empty";
  if (chatMessages(payload)) return "chat";
  if (documentRows(payload)) return "documents";
  return "json";
}

export function decodeValuePayload(value: unknown): DecodedPayload {
  if (!isValueLike(value)) {
    return { kind: classifyPayload(value, null), payload: value ?? null, meta: null };
  }

  const meta = normalizeMeta(value);
  if (typeof value.inline === "string") {
    const text = bytesToText(value.inline);
    const payload = text === null ? value : parseText(text, meta.mediaType);
    return { kind: classifyPayload(payload, meta), payload, meta };
  }
  if (meta.blobPreview !== null) {
    const payload = parseText(meta.blobPreview, meta.mediaType);
    return { kind: classifyPayload(payload, meta), payload, meta };
  }
  return { kind: classifyPayload(null, meta), payload: null, meta };
}

function provenanceItems(value: unknown): unknown[] {
  if (!isRecord(value)) return [];
  const direct = value.derived_from ?? value.derivedFrom;
  return Array.isArray(direct) ? direct : [];
}

function provenanceRef(item: unknown, path: string): ProvenanceRef | null {
  if (!isRecord(item)) return null;
  const eventId = item.event_id ?? item.eventId;
  const fieldPath = item.field_path ?? item.fieldPath;
  if (typeof eventId !== "string" || typeof fieldPath !== "string") return null;
  return {
    path,
    event_id: eventId,
    field_path: fieldPath,
    transform: typeof item.transform === "string" ? item.transform : "identity",
    kind: typeof item.kind === "string" && item.kind ? item.kind : "data",
    detail: typeof item.detail === "string" ? item.detail : "",
  };
}

export function collectProvenanceRefs(root: unknown): ProvenanceRef[] {
  const refs: ProvenanceRef[] = [];
  const seen = new Set<unknown>();

  const visit = (value: unknown, path: string): void => {
    if (value === null || typeof value !== "object" || seen.has(value)) return;
    seen.add(value);
    for (const item of provenanceItems(value)) {
      const ref = provenanceRef(item, path);
      if (ref) refs.push(ref);
    }
    if (Array.isArray(value)) {
      value.forEach((item, index) => visit(item, `${path}[${index}]`));
      return;
    }
    for (const [key, child] of Object.entries(value)) {
      if (key === "derived_from" || key === "derivedFrom") continue;
      visit(child, path === "$" ? `$.${key}` : `${path}.${key}`);
    }
  };

  visit(root, "$");
  return refs;
}

export function chatMessagesFromPayload(payload: unknown): unknown[] | null {
  return chatMessages(payload);
}

export function documentsFromPayload(payload: unknown): unknown[] | null {
  return documentRows(payload);
}
