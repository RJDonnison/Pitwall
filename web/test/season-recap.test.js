import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { offseasonMarkup, bestTeamsMarkup } from "../src/season-recap.js";

const recap = JSON.parse(
  readFileSync(
    new URL("../../data/season-archive/2026-recap.json", import.meta.url),
    "utf8",
  ),
);

test("historical best teams show all rounds, seven portraits and exactly one 2× Boost", () => {
  assert.equal(recap.best_teams.length, 23);
  for (const round of recap.best_teams) {
    const html = bestTeamsMarkup({ season: recap.season, recap }, round.round);
    assert.equal((html.match(/class="best-team-member"/g) || []).length, 7);
    assert.equal((html.match(/<b>2× Boost<\/b>/g) || []).length, 1);
    assert.equal((html.match(/<option /g) || []).length, 23);
    assert.match(html, /Hindsight optimum, not a forecast/);
    assert.match(html, /without chips or transfer penalties/);
    assert.match(html, /Prices are the archived gameday values/);
    assert.ok(html.includes(`${round.points.toFixed(1)} pts`));
    assert.ok(html.includes(`value="${round.round}" selected`));
    assert.doesNotMatch(html, /NaN|undefined/);
  }
  assert.match(
    bestTeamsMarkup({ season: recap.season, recap }, 1),
    /id="best-round-previous" disabled/,
  );
  assert.match(
    bestTeamsMarkup({ season: recap.season, recap }, 23),
    /id="best-round-next" disabled/,
  );
  const first = bestTeamsMarkup({ season: recap.season, recap }, 1);
  assert.match(first, /--team-color:#2085a8[\s\S]*?Pierre Gasly/);
});

test("an older or missing recap has an explicit best-team empty state", () => {
  assert.match(
    bestTeamsMarkup({}),
    /will appear when the season archive is updated/,
  );
});

test("the recap is portrait and chart-led with compact, honest replay labelling", () => {
  const html = offseasonMarkup({ season: recap.season, recap });
  assert.doesNotMatch(
    html,
    /Contemporaneous evidence|real forward forecasts|A clearer view ahead|<table|Retrospective walk-forward replay — not published forecasts/,
  );
  assert.match(html, /Retrospective replay · 23 rounds/);
  assert.match(
    html,
    /Replay excludes telemetry, weather and practice adjustments/,
  );
  assert.match(html, /champion-portrait/);
  assert.match(html, /<img[^>]+alt="[^"]*Antonelli/);
  assert.match(html, /recap-signed/);
  assert.match(html, /−\$[\d.]+m/);
  assert.match(html, /\+\$[\d.]+m/);
  assert.match(html, /paired observations/);
  assert.match(html, /1 win<\/strong>/);
  assert.match(html, /1 pole<\/strong>/);
  const widths = [...html.matchAll(/style="width:([\d.]+)%/g)].map((match) =>
    Number(match[1]),
  );
  assert.ok(widths.length > 30);
  assert.ok(widths.every((width) => width >= 0 && width <= 100));
  assert.doesNotMatch(html, /NaN|undefined/);
});

test("missing portraits and replay observations preserve names and an explicit empty state", () => {
  const html = offseasonMarkup({
    season: recap.season,
    recap: { ...recap, assets: [], replay: { ...recap.replay, groups: {} } },
  });
  assert.ok(html.includes(recap.championships.driver[0].name));
  assert.match(html, /Replay comparison unavailable/);
  assert.doesNotMatch(html, /NaN|undefined/);
});

test("complete recap lists scroll independently and championship aliases retain portraits", () => {
  const html = offseasonMarkup({ season: recap.season, recap });
  assert.match(html, /<h1>Season settled\.<\/h1>/);
  assert.doesNotMatch(
    html,
    /<summary>(?:Final championship|All |Every price|Round-by-round)/,
  );
  for (const [title, count] of [
    ["Drivers’ standings", 25],
    ["Constructors’ standings", 11],
  ]) {
    const content = html
      .split(`aria-label="${title}" tabindex="0">`)[1]
      .split("</ol>")[0];
    assert.equal((content.match(/<li /g) || []).length, count);
    for (const name of title.startsWith("Drivers")
      ? ["Liam Lawson", "Andrea Kimi Antonelli"]
      : ["Red Bull", "RB F1 Team", "Alpine F1 Team", "Cadillac F1 Team"]) {
      const entry = content
        .split("<li ")
        .find((row) => row.includes(`>${name}</span>`));
      assert.match(entry, /<img /);
    }
  }
  assert.match(html, /<p>442\.0 pts · 10 wins<\/p>/);
  assert.match(html, /<p>736\.0 pts · 13 wins<\/p>/);
  assert.doesNotMatch(html, /recap-win-count/);
});
