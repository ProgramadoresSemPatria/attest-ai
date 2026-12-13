import assert from "node:assert/strict";
import { describe, it } from "node:test";

import { renderToStaticMarkup } from "react-dom/server";

import { DocumentationPanel } from "@/components/assessment/documentationPanel";
import { DOCUMENTATION_SANDBOX, TRACK_DOCUMENTATION } from "@/constants/documentation";
import type { Track } from "@/schemas/assessment";

const EXPECTED_URLS: Record<Track, string> = {
  data_engineer: "https://duckdb.org/docs/stable/",
  ai_engineer: "https://docs.python.org/pt-br/3/",
  full_stack_engineer: "https://www.typescriptlang.org/docs/",
};

describe("DocumentationPanel (BR-005)", () => {
  it("maps every track to its fixed official documentation URL", () => {
    for (const [track, url] of Object.entries(EXPECTED_URLS) as [Track, string][]) {
      assert.equal(TRACK_DOCUMENTATION[track].url, url, track);
    }
  });

  it("renders a restricted iframe with no allow attribute, no popups/top-navigation and no external link", () => {
    for (const [track, url] of Object.entries(EXPECTED_URLS) as [Track, string][]) {
      const markup = renderToStaticMarkup(<DocumentationPanel track={track} open onClose={() => {}} />);
      assert.match(markup, new RegExp(`<iframe[^>]*src="${url.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")}"`), track);
      assert.match(markup, /<iframe[^>]*title="Documentação oficial do /, track);
      assert.match(markup, /<iframe[^>]*loading="lazy"/, track);
      assert.match(markup, /<iframe[^>]*referrerPolicy="no-referrer"|referrerpolicy="no-referrer"/i, track);
      assert.match(markup, new RegExp(`sandbox="${DOCUMENTATION_SANDBOX}"`), track);
      assert.doesNotMatch(markup, /allow-popups/i, track);
      assert.doesNotMatch(markup, /allow-top-navigation/i, track);
      assert.doesNotMatch(markup, /<iframe[^>]*\sallow=/i, track);
      assert.doesNotMatch(markup, /<a\b/i, "no open-in-new-tab link");
      assert.match(markup, /data-documentation-frame="true"/, track);
    }
  });

  it("hides the panel without unmounting the iframe when closed", () => {
    const markup = renderToStaticMarkup(<DocumentationPanel track="data_engineer" open={false} onClose={() => {}} />);
    assert.match(markup, /<aside[^>]*hidden=""/);
    assert.match(markup, /<iframe[^>]*src="https:\/\/duckdb\.org\/docs\/stable\/"/);
  });
});
