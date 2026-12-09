import { esc } from "./views.js";
import { errorPlot } from "./accuracy.js";

const number = (value) =>
  Number.isFinite(value) ? value.toFixed(1) : "Unavailable";
const table = (caption, headings, rows) =>
  `<div class="accuracy-table" tabindex="0" role="region" aria-label="${esc(caption)}"><table><caption>${esc(caption)}</caption><thead><tr>${headings.map((h) => `<th scope="col">${esc(h)}</th>`).join("")}</tr></thead><tbody>${rows.map((row) => `<tr>${row.map((cell) => `<td>${esc(cell)}</td>`).join("")}</tr>`).join("")}</tbody></table></div>`;

function metrics(groups, caption) {
  return table(
    caption,
    [
      "Population / session / format",
      "Model MAE",
      "Last-three MAE",
      "Paired observations",
      "Weekends",
    ],
    Object.entries(groups).map(([key, row]) => [
      key.replaceAll("/", " · "),
      number(row.paired_model_mae),
      number(row.baseline_mae),
      row.paired_observations,
      row.weekends,
    ]),
  );
}

export function offseasonMarkup(dataset) {
  const recap = dataset.recap;
  if (!recap)
    return `<section class="panel welcome season-recap"><p class="insight-kicker">${esc(dataset.season)} · Pitwall</p><h1>${dataset.status === "calendar_not_published" ? "Waiting for the calendar" : "The chequered flag has fallen."}</h1><p>${dataset.status === "calendar_not_published" ? "The next Fantasy calendar has not been published yet." : "The season is complete. Your saved teams are here for when Fantasy opens the next season."}</p><p>${dataset.recap_unavailable ? "The season recap could not be loaded. Please try again later." : "The season recap will appear here once it is published."}</p><p class="insight-note">Forecast planning resumes with the next published Fantasy calendar.</p></section>`;
  const championships = recap.championships;
  const rows = recap.fantasy.points;
  const forward = recap.forward;
  const sample = forward.events.flatMap((e) => e.history);
  const driver = sample.find((r) => r.group.startsWith("DRIVER/"));
  const plotted = driver ? sample.filter((r) => r.id === driver.id) : [];
  return `<article class="panel season-recap">
    <header><p class="insight-kicker">${esc(recap.season)} · Season in review</p><h1>A season settled.<br>A clearer view ahead.</h1><p>${recap.coverage.expected_rounds} rounds of racing, official Fantasy scores and an honest look at the forecasts.</p></header>
    <div class="accuracy-cards season-champions">${["driver", "constructor"]
      .map((kind) => {
        const champion = championships[kind][0];
        return `<section class="accuracy-card"><p class="insight-kicker">${kind === "driver" ? "Drivers’ champion" : "Constructors’ champion"}</p><h2>${esc(champion.name)}</h2><p>${number(champion.points)} points · ${champion.wins} wins</p></section>`;
      })
      .join("")}</div>
    <details><summary>Final championship standings</summary>${[
      "driver",
      "constructor",
    ]
      .map((kind) =>
        table(
          `${kind === "driver" ? "Drivers" : "Constructors"} · official final standings`,
          ["Position", "Name", "Points", "Wins"],
          championships[kind].map((r) => [
            r.position,
            r.name,
            number(r.points),
            r.wins,
          ]),
        ),
      )
      .join("")}</details>
    <section><h2>Fantasy’s season leaders</h2><p>Official gameday points, before team boosts, chips or transfer deductions. Driver and constructor populations are separate.</p>${[
      "DRIVER",
      "CONSTRUCTOR",
    ]
      .map((kind) =>
        table(
          `${kind === "DRIVER" ? "Drivers" : "Constructors"} · Fantasy points`,
          ["Name", "Season points"],
          rows
            .filter((r) => r.kind === kind)
            .map((r) => [r.name, number(r.points)]),
        ),
      )
      .join("")}</section>
    <details><summary>Price movers · first to last archived gameday</summary><p>Values are millions. Observation rounds are shown; a change is not a guaranteed trading return.</p>${table(
      "Fantasy price changes",
      ["Name", "First price", "Last price", "Change", "Rounds"],
      recap.fantasy.prices.map((r) => [
        r.name,
        `$${number(r.first_price)}m`,
        `$${number(r.last_price)}m`,
        `${r.price_change > 0 ? "+" : ""}${number(r.price_change)}m`,
        `${r.first_round}–${r.last_round}`,
      ]),
    )}</details>
    <section><p class="insight-kicker">Retrospective evidence</p><h2>Replay, round by round.</h2><p><strong>${esc(recap.replay.label)}</strong></p><p>${esc(recap.replay.method)}</p><p>${recap.replay.rounds.length} of ${recap.coverage.expected_rounds} rounds replayed. Baseline: ${esc(recap.replay.baseline)}. Mean absolute error (MAE) is measured in Fantasy points; lower is better. Both errors use the same paired observations.</p>${metrics(recap.replay.groups, "Walk-forward replay · paired model and baseline error")}${recap.replay.unavailable_rounds.length ? `<p>Unavailable replay rounds: ${recap.replay.unavailable_rounds.map((r) => esc(r.round)).join(", ")}.</p>` : ""}</section>
    <section><p class="insight-kicker">Contemporaneous evidence</p><h2>${forward.sample_size} real forward forecasts.</h2><p>These were frozen before the weekend began. The sample is ${forward.sample_size} weekends, not ${recap.coverage.expected_rounds}; replay results do not increase it. Model versions are kept with each publication.</p>${forward.events.map((e) => `<details><summary>Round ${e.round} · published ${esc(e.generated_at.slice(0, 10))}</summary><p>Model ${esc(e.model)} · finalized ${esc(e.completed_at.slice(0, 10))}</p>${metrics(e.groups, `Round ${e.round} · forward forecast error`)}</details>`).join("")}${forward.unsettled_rounds.length ? `<p>Not yet settled: rounds ${forward.unsettled_rounds.map(esc).join(", ")}.</p>` : ""}${
      driver
        ? `<details><summary>${esc(driver.name)} · exact forward forecasts and outcomes</summary>${errorPlot(plotted)}${table(
            `${driver.name} · forward forecast observations`,
            ["Round", "Session", "Forecast", "Actual", "Last-three baseline"],
            plotted.map((r) => [
              r.round,
              r.session,
              number(r.predicted),
              number(r.actual),
              number(r.baseline),
            ]),
          )}</details>`
        : ""
    }</section>
    <details><summary>Race winners and pole positions</summary>${table(
      "Season results",
      ["Round", "Race winner", "Pole"],
      recap.results.map((r) => [
        r.round,
        r.winner || "Unavailable",
        r.pole || "Unavailable",
      ]),
    )}</details>
    <aside class="insight-note"><h2>Archive coverage</h2><p>${recap.coverage.fantasy_gamedays} Fantasy gamedays preserved. ${recap.coverage.timing_gaps.length ? `Lap-timing gaps remain in rounds ${recap.coverage.timing_gaps.map((r) => esc(r.round)).join(", ")}. Race results and Fantasy scores are available; missing timing is not treated as measured pace.` : "No recorded lap-timing gaps."}</p><p>Sources: official Fantasy feeds, FastF1 race summaries, Jolpica final standings and Pitwall’s immutable first-publication archive. Generated ${esc(recap.generated_at.slice(0, 10))}.</p></aside>
  </article>`;
}
