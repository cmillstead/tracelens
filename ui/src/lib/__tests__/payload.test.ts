import { test } from "node:test";
import assert from "node:assert/strict";
import { collectProvenanceRefs, decodeValuePayload } from "../payload.ts";

function inlineJson(value: unknown) {
  return {
    inline: Buffer.from(JSON.stringify(value), "utf8").toString("base64"),
    media_type: "application/json",
    digest: "demo",
    size_bytes: 1,
  };
}

test("decodes proto JSON Value inline bytes as structured JSON", () => {
  const decoded = decodeValuePayload(inlineJson({ messages: [{ role: "user", content: "hi" }] }));
  assert.equal(decoded.kind, "chat");
  assert.deepEqual(decoded.payload, { messages: [{ role: "user", content: "hi" }] });
  assert.equal(decoded.meta?.mediaType, "application/json");
});

test("classifies retrieval-like document lists", () => {
  const decoded = decodeValuePayload(inlineJson([{ doc_id: "d1", score: 0.82, content: { inline: "demo" } }]));
  assert.equal(decoded.kind, "documents");
});

test("does not classify empty arrays as chat", () => {
  const decoded = decodeValuePayload(inlineJson({ messages: [] }));
  assert.equal(decoded.kind, "json");
});

test("decodes JSON blob previews when inline content is not present", () => {
  const decoded = decodeValuePayload({
    blob: { preview: "{\"ok\":true}" },
    media_type: "application/json",
    digest: "demo",
    size_bytes: "4096",
  });
  assert.equal(decoded.kind, "json");
  assert.deepEqual(decoded.payload, { ok: true });
  assert.equal(decoded.meta?.sizeBytes, 4096);
});

test("collects nested derived_from refs without treating them as payload text", () => {
  const refs = collectProvenanceRefs({
    call: {
      input: {
        derived_from: [{ event_id: "evt-1", field_path: "$.result.output", transform: "template:abc" }],
      },
    },
  });
  assert.deepEqual(refs, [
    {
      path: "$.call.input",
      event_id: "evt-1",
      field_path: "$.result.output",
      transform: "template:abc",
      kind: "data",
      detail: "",
    },
  ]);
});

test("collects provenance through cyclic objects without looping", () => {
  const root: Record<string, unknown> = {
    value: { derived_from: [{ event_id: "evt-2", field_path: "$.call.input" }] },
  };
  root.self = root;
  const refs = collectProvenanceRefs(root);
  assert.equal(refs.length, 1);
  assert.equal(refs[0].event_id, "evt-2");
});
