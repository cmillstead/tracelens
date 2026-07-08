import { test } from "node:test";
import assert from "node:assert/strict";

import { REQUIRED_CHIP_TERMS, hasGlossaryEntry, requiredGlossaryComplete } from "../glossary.ts";

test("glossary covers UI chip vocabulary", () => {
  assert.equal(requiredGlossaryComplete(), true);
  for (const term of REQUIRED_CHIP_TERMS) {
    assert.equal(hasGlossaryEntry(term), true, term);
  }
});
