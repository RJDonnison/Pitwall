import { esc, teamColor, helmet, car } from "./views.js";
import { portrait } from "./visuals.js";
import { championBanner } from "./insight-visuals.js";

const number = (value) =>
  Number.isFinite(value) ? value.toFixed(1) : "Unavailable";
const identity = (name) =>
  name
    .normalize("NFD")
    .replace(/\p{Diacritic}/gu, "")
    .toLowerCase()
    .replace(/[^a-z0-9]/g, "");

function assetFor(recap, row, kind) {
  if (row.id) return recap.assets.find((a) => a.id === row.id);
  const teamIdentity = (name) => {
    const key = identity(name).replace(/f1team$/, "");
    return { redbull: "redbullracing", rb: "racingbulls" }[key] || key;
  };
  const normalize = kind === "CONSTRUCTOR" ? teamIdentity : identity;
  const name = normalize(row.name);
  const matches = recap.assets.filter(
    (a) =>
      a.kind === kind &&
      (normalize(a.name) === name || name.endsWith(normalize(a.name))),
  );
  // A driver can have multiple Fantasy IDs after a team move; use their main season entry.
  if (matches.length > 1 && new Set(matches.map((a) => a.tla)).size === 1)
    return matches.sort(
      (a, b) =>
        (recap.fantasy.points.find((r) => r.id === b.id)?.points || 0) -
        (recap.fantasy.points.find((r) => r.id === a.id)?.points || 0),
    )[0];
  return matches.length === 1 ? matches[0] : null;
}

function image(asset) {
  return `<span class="recap-portrait" aria-hidden="true">${asset ? portrait(asset, asset.kind === "DRIVER" ? helmet() : car()) : helmet()}</span>`;
}

function ranking(
  recap,
  rows,
  { title, field = "points", unit = "pts", signed = false, kind } = {},
) {
  if (!rows.length) return `<p>${esc(title)} unavailable.</p>`;
  const max = Math.max(1, ...rows.map((r) => Math.abs(r[field])));
  const items = (part, offset = 0) =>
    part
      .map((row, i) => {
        const asset = assetFor(recap, row, kind);
        const value = row[field];
        const width = ((signed ? 50 : 100) * Math.abs(value)) / max;
        const label = signed
          ? `${value < 0 ? "−" : value > 0 ? "+" : ""}$${number(Math.abs(value))}m`
          : `${unit === "pts" ? number(value) : value} ${value === 1 && unit !== "pts" ? unit.slice(0, -1) : unit}`;
        return `<li style="--team-color:${asset ? teamColor(recap, asset) : "var(--muted)"}">
      ${signed ? "" : `<span class="recap-position">${row.position ?? offset + i + 1}</span>`}${image(asset)}
      <div class="recap-rank-body"><div class="recap-rank-label"><span>${esc(row.name)}</span><strong>${esc(label)}</strong></div>
      <div class="recap-bar ${signed ? "recap-signed" : ""}" aria-hidden="true"><i style="width:${width}%;${signed ? `left:${value < 0 ? 50 - width : 50}%;` : ""}"></i></div>
      ${signed ? `<small>$${number(row.first_price)}m to $${number(row.last_price)}m · rounds ${row.first_round}–${row.last_round}</small>` : ""}</div></li>`;
      })
      .join("");
  return `<figure class="recap-ranking"><figcaption><h3>${esc(title)}</h3><span class="recap-scroll-hint">Scroll for all ${rows.length}</span></figcaption><div class="recap-scroll" role="region" aria-label="${esc(title)}" tabindex="0"><ol role="list" class="recap-ranks">${items(rows)}</ol></div></figure>`;
}

function replayChart(replay) {
  const rows = Object.entries(replay.groups).filter(
    ([, r]) =>
      Number.isFinite(r.paired_model_mae) && Number.isFinite(r.baseline_mae),
  );
  if (!rows.length) return "<p>Replay comparison unavailable.</p>";
  const max = Math.max(
    1,
    ...rows.flatMap(([, r]) => [r.paired_model_mae, r.baseline_mae]),
  );
  return `<figure class="recap-model-chart"><figcaption>Mean absolute error · points · lower is better</figcaption><div class="recap-chart-key"><span><i class="recap-model-key"></i>Model replay</span><span><i class="recap-baseline-key"></i>Last-three baseline</span></div><div class="recap-scroll" role="region" aria-label="Replay comparisons" tabindex="0"><ul role="list" class="recap-error-list">${rows
    .map(([key, r]) => {
      const [kind, session, format] = key.split("/");
      const label = `${kind === "DRIVER" ? "Drivers" : "Constructors"} · ${{ Q: "Qualifying", S: "Sprint", R: "Race" }[session]} · ${format === "sprint" ? "sprint weekend" : "regular weekend"}`;
      return `<li><h3>${esc(label)}</h3><div class="recap-error-row"><span>Replay</span><span class="recap-error-track" aria-hidden="true"><i style="width:${(100 * r.paired_model_mae) / max}%"></i></span><strong>${number(r.paired_model_mae)}</strong></div><div class="recap-error-row baseline"><span>Last three</span><span class="recap-error-track" aria-hidden="true"><i style="width:${(100 * r.baseline_mae) / max}%"></i></span><strong>${number(r.baseline_mae)}</strong></div><small>${r.paired_observations} paired observations · ${r.weekends} weekends</small></li>`;
    })
    .join("")}</ul></div></figure>`;
}

function resultLeaders(recap, field) {
  const counts = new Map();
  for (const result of recap.results) {
    const tla = result[field];
    if (tla) counts.set(tla, (counts.get(tla) || 0) + 1);
  }
  return [...counts]
    .map(([tla, points]) => {
      const asset = recap.assets.find(
        (a) => a.kind === "DRIVER" && a.tla === tla,
      );
      return { id: asset?.id, name: asset?.name || tla, points };
    })
    .sort((a, b) => b.points - a.points || a.name.localeCompare(b.name));
}

export function bestTeamsMarkup(dataset, selectedRound) {
  const rounds = dataset?.recap?.best_teams || [];
  if (!rounds.length)
    return '<section class="panel welcome"><h1>Best teams</h1><p>The round-by-round teams will appear when the season archive is updated.</p></section>';
  const index = Math.max(
    0,
    rounds.findIndex((r) => r.round === selectedRound),
  );
  const round = rounds[index];
  const recap = dataset.recap;
  return `<article class="panel season-recap best-teams">
    <header class="recap-heading"><h1>Best teams</h1><p>${esc(dataset.season)} · Round-by-round hindsight</p></header>
    <p class="recap-caption">The highest-scoring $100m team at each round, using archived gameday prices and final official scores. Five drivers, two constructors and the 2× Boost. Each round starts afresh, without chips or transfer penalties.</p>
    <div class="best-round-picker"><button type="button" id="best-round-previous" ${index === 0 ? "disabled" : ""} data-round="${rounds[index - 1]?.round || round.round}" aria-label="Previous round">←</button><label for="best-round">Round<select id="best-round">${rounds.map((r) => `<option value="${r.round}" ${r.round === round.round ? "selected" : ""}>${r.round} · ${esc(r.name)}${r.sprint ? " · Sprint" : ""}</option>`).join("")}</select></label><button type="button" id="best-round-next" ${index === rounds.length - 1 ? "disabled" : ""} data-round="${rounds[index + 1]?.round || round.round}" aria-label="Next round">→</button></div>
    <section aria-labelledby="best-round-title"><div class="best-team-heading"><h2 id="best-round-title">Round ${round.round} · ${esc(round.name)}</h2><p><strong>${number(round.points)} pts</strong><span>$${number(round.cost / 10)}m / $100.0m</span></p></div>
    ${["DRIVER", "CONSTRUCTOR"]
      .map(
        (kind) =>
          `<h3>${kind === "DRIVER" ? "Drivers" : "Constructors"}</h3><ul role="list" class="best-team-grid">${round.selections
            .filter((a) => a.kind === kind)
            .map(
              (a) =>
                `<li class="best-team-member" style="--team-color:${teamColor(recap, a)}"><div class="best-team-photo" aria-hidden="true">${portrait(a, kind === "DRIVER" ? helmet() : car())}</div><div class="best-team-member-copy"><strong>${esc(a.name)}</strong><span>$${number(a.price / 10)}m${a.id === round.boost_id ? " · <b>2× Boost</b>" : ""}</span><span class="best-team-score">${number(a.scored_points)} pts${a.id === round.boost_id ? ` <small>(${number(a.points)} × 2)</small>` : ""}</span></div></li>`,
            )
            .join("")}</ul>`,
      )
      .join("")}
    <p class="insight-note">Hindsight optimum, not a forecast or a season-long transfer plan. Prices are the archived gameday values; this does not establish what was available before the weekend. Tied lineups may exist.</p></section>
  </article>`;
}

export function offseasonMarkup(dataset) {
  if (!dataset.recap)
    return `<section class="panel welcome season-recap"><h1>${dataset.status === "calendar_not_published" ? "Waiting for the calendar" : "The chequered flag has fallen."}</h1><p>${dataset.status === "calendar_not_published" ? "The next Fantasy calendar has not been published yet." : "The season is complete. Your saved teams are here for when Fantasy opens the next season."}</p><p>${dataset.recap_unavailable ? "The season recap could not be loaded. Please try again later." : "The season recap will appear here once it is published."}</p><p class="insight-note">Forecast planning resumes with the next published Fantasy calendar.</p></section>`;
  const recap = {
    ...dataset.recap,
    assets: dataset.recap.assets || dataset.recap.fantasy.points,
  };
  const champions = ["driver", "constructor"]
    .map((kind) => {
      const champion = recap.championships[kind][0];
      const asset = assetFor(
        recap,
        champion,
        kind === "driver" ? "DRIVER" : "CONSTRUCTOR",
      );
      return `<section class="recap-champion"><h2 class="sr-only">${kind === "driver" ? "Drivers’" : "Constructors’"} champion</h2>${asset ? championBanner(recap, { name: champion.name, asset_id: asset.id, observed: champion.points, wins: champion.wins }, kind === "driver" ? "drivers" : "constructors") : `<h3>${esc(champion.name)}</h3><p>${number(champion.points)} points · ${champion.wins} wins</p>`}</section>`;
    })
    .join("");
  const fantasy = (kind) =>
    ranking(
      recap,
      recap.fantasy.points.filter((r) => r.kind === kind),
      { title: kind === "DRIVER" ? "Drivers" : "Constructors", kind },
    );
  return `<article class="panel season-recap">
    <header class="recap-heading"><h1>Season settled.</h1><p>${esc(recap.season)} season review · ${recap.coverage.expected_rounds} Grands Prix</p></header>
    <div class="recap-champions">${champions}</div>
    <section><h2>Final championship standings</h2><div class="recap-chart-columns">${["driver", "constructor"].map((kind) => ranking(recap, recap.championships[kind], { title: kind === "driver" ? "Drivers’ standings" : "Constructors’ standings", kind: kind === "driver" ? "DRIVER" : "CONSTRUCTOR" })).join("")}</div></section>
    <section><h2>Fantasy points leaders</h2><p class="recap-caption">Season totals · before boosts, chips and transfers</p><div class="recap-chart-columns">${fantasy("DRIVER")}${fantasy("CONSTRUCTOR")}</div></section>
    <section><h2>Price moves</h2><p class="recap-caption">First to last observed gameday · millions</p><div class="recap-chart-columns">${[
      "DRIVER",
      "CONSTRUCTOR",
    ]
      .map((kind) =>
        ranking(
          recap,
          recap.fantasy.prices.filter((r) => r.kind === kind),
          {
            title: kind === "DRIVER" ? "Driver prices" : "Constructor prices",
            field: "price_change",
            signed: true,
            kind,
          },
        ),
      )
      .join("")}</div></section>
    <section><h2>Who owned the weekends?</h2><div class="recap-chart-columns">${ranking(recap, resultLeaders(recap, "winner"), { title: "Race wins", unit: "wins", kind: "DRIVER" })}${ranking(recap, resultLeaders(recap, "pole"), { title: "Pole positions", unit: "poles", kind: "DRIVER" })}</div><h3>Round-by-round winners and poles</h3><div class="recap-scroll" role="region" aria-label="Round-by-round winners and poles" tabindex="0"><ol role="list" class="recap-results">${recap.results
      .map(
        (r) =>
          `<li><h3>Round ${r.round}</h3>${["winner", "pole"]
            .map((key) => {
              const a = recap.assets.find((a) => a.tla === r[key]);
              return `<div>${image(a)}<span><small>${key === "winner" ? "Winner" : "Pole"}</small><strong>${esc(a?.name || r[key] || "Unavailable")}</strong></span></div>`;
            })
            .join("")}</li>`,
      )
      .join("")}</ol></div></section>
    <section><h2>Model performance</h2><p class="recap-caption" title="Historical replay, not issued forecasts. Telemetry, weather and practice adjustments excluded.">Retrospective replay · ${recap.replay.rounds.length} rounds</p>${replayChart(recap.replay)}${recap.replay.unavailable_rounds.length ? `<p>Replay unavailable for rounds ${recap.replay.unavailable_rounds.map((r) => esc(r.round)).join(", ")}.</p>` : ""}</section>
    <details class="recap-data-notes"><summary>Data & coverage</summary><p>${recap.coverage.fantasy_gamedays} scored weekends. ${recap.coverage.timing_gaps.length ? `Incomplete lap timing: rounds ${recap.coverage.timing_gaps.map((r) => esc(r.round)).join(", ")}.` : "No recorded timing gaps."} Replay excludes telemetry, weather and practice adjustments.</p><p>Official Fantasy scores · FastF1 race results · Jolpica final standings. Updated ${esc(recap.generated_at.slice(0, 10))}.</p></details>
  </article>`;
}
