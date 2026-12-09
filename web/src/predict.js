import { esc } from "./text.js";

const number = (n) => n.toFixed(1);
const percent = (n) => `${(n * 100).toFixed(1)}%`;
export const predictRisks = { low: 0.5, medium: 0.25, high: 0.1 };
export const riskPreference = (value) =>
  Object.hasOwn(predictRisks, value) ? value : "medium";
export function riskControlMarkup(value) {
  const risk = riskPreference(value);
  return `<label class="predict-risk"><span>Risk</span><select id="predict-risk" aria-label="Predict risk level">${Object.keys(
    predictRisks,
  )
    .map(
      (name) =>
        `<option value="${name}" ${name === risk ? "selected" : ""}>${name[0].toUpperCase() + name.slice(1)}</option>`,
    )
    .join("")}</select></label>`;
}
const stamp = (value) =>
  new Date(value).toLocaleString(undefined, {
    timeZone: "UTC",
    dateStyle: "medium",
    timeStyle: "short",
  }) + " UTC";

const AWAITING_MESSAGE =
  "The previous round has finished. Waiting for the next round's official questions.";

export function predictState(publication, now = Date.now()) {
  if (!publication || publication.status === "unavailable")
    return {
      available: false,
      message: !publication
        ? "Fetching official questions and model recommendations…"
        : publication.publication_state?.mode === "awaiting_next_round"
          ? AWAITING_MESSAGE
          : "Predictions are temporarily unavailable. Please check again after the next update.",
    };
  // One recommendation is made per race weekend and kept until the race has
  // finished, so a carried-forward publication is not held to the 6-hour limit.
  const kept = publication.publication_state?.mode === "carried_forward";
  // The questions are kept for the weekend, so freshness is when the
  // predictions were last made, not when the questions were first read.
  const fetched = Date.parse(
    publication.predictions_generated_at ?? publication.fetched_at,
  );
  if (
    !Number.isFinite(fetched) ||
    fetched > now ||
    (!kept && now - fetched >= 6 * 60 * 60 * 1000)
  )
    return {
      available: false,
      message:
        "This Predict snapshot has expired. Waiting for a fresh official question and payout check.",
    };
  if (kept) {
    const end = Date.parse(publication.last_session_utc);
    if (!Number.isFinite(end))
      return {
        available: false,
        message: "The official event timing could not be verified.",
      };
    if (now >= end) return { available: false, message: AWAITING_MESSAGE };
  }
  const started = now >= Date.parse(publication.first_session_utc);
  if (
    kept &&
    started &&
    publication.status === "ready" &&
    !publication.locked &&
    publication.recommendation
  )
    return {
      available: true,
      locked: true,
      message:
        "This round has started and Predict is closed. These are the recommendations prepared before the weekend.",
    };
  if (publication.locked || publication.status === "locked" || started)
    return {
      available: false,
      message:
        publication.message ||
        "This round is locked or has started. Pre-weekend recommendations are closed.",
    };
  if (!Number.isFinite(Date.parse(publication.first_session_utc)))
    return {
      available: false,
      message: "The official event timing could not be verified.",
    };
  if (publication.deadline_utc && now >= Date.parse(publication.deadline_utc))
    return {
      available: false,
      message: "The published official deadline has passed.",
    };
  return { available: true };
}

function questionMarkup(q, answer, unsupported) {
  if (!answer)
    return `<article class="panel predict-question"><div class="section-heading"><span class="eyebrow">Question ${q.number}</span><span class="tag">Unsupported</span></div><div class="predict-question-body"><h2>${esc(q.text)}</h2><p class="insight-empty">${esc(unsupported?.reason || "No established model for this question.")}</p></div></article>`;
  const podium = q.template === 1;
  const boost = answer.booster_id === "1";
  const selections = new Map(answer.selected_options.map((id, i) => [id, i]));
  const options = q.options
    .map((o) => {
      const p = answer.probabilities[o.id];
      const podiumProbability = podium
        ? p.reduce((sum, value) => sum + value, 0)
        : 0;
      const ev = podium
        ? p.map((value) => o.points * (podiumProbability + value))
        : o.points * p;
      return { ...o, p, ev, podiumProbability };
    })
    .sort((a, b) =>
      podium ? Math.max(...b.ev) - Math.max(...a.ev) : b.ev - a.ev,
    );
  const optionsById = new Map(options.map((option) => [option.id, option]));
  return `<article class="panel predict-question ${boost ? "predict-boosted" : ""}">
    <div class="section-heading"><span class="eyebrow">Question ${q.number} · ${podium ? "Ordered podium" : "Single answer"}</span>${boost ? '<span class="tag red">2× question Boost</span>' : ""}</div>
    <div class="predict-question-body"><h2>${esc(q.text)}</h2>${q.subtext ? `<p>${esc(q.subtext)}</p>` : ""}
    <ol class="predict-picks ${podium ? "predict-podium" : ""}">${answer.selected_options
      .map((id, i) => {
        const o = optionsById.get(id);
        return `<li>${podium ? `<span class="predict-place">P${i + 1}</span>` : ""}<strong>${esc(o.name)}</strong><small>${podium ? `${percent(o.p[i])} exact position · ${percent(o.podiumProbability)} any podium` : `${percent(o.p)} model probability`}</small>${podium ? `<span class="predict-pick-points">${number(o.ev[i] * (boost ? 2 : 1))} expected pts${boost ? " · 2× included" : ""}</span>` : ""}</li>`;
      })
      .join("")}</ol>
     <div class="predict-score"><span>Expected points${boost ? " · 2× included" : ""}</span><strong>${number(answer.expected_points)} <small>pts</small></strong></div>
    <details class="predict-options"><summary>Payout breakdown · ${options.length} options</summary><div class="predict-table"><table aria-label="Payout breakdown"><thead><tr><th>Legal answer</th><th>Payout</th><th>Probability</th><th>Expected pts (base)</th></tr></thead><tbody>${options.map((o) => `<tr class="${selections.has(o.id) ? "predict-selected" : ""}"><th scope="row">${esc(o.name)}${selections.has(o.id) ? `<small>${podium ? `Selected P${selections.get(o.id) + 1}` : "Selected"}</small>` : ""}</th><td>${number(o.points)}</td><td>${podium ? o.p.map((v, i) => `<span class="predict-slot-value">P${i + 1} ${percent(v)}</span>`).join("") : percent(o.p)}</td><td>${podium ? o.ev.map((v, i) => `<span class="predict-slot-value">P${i + 1} ${number(v)}</span>`).join("") : number(o.ev)}</td></tr>`).join("")}</tbody></table></div></details></div></article>`;
}

export function predictMarkup(publication, now = Date.now(), risk = null) {
  const state = predictState(publication, now);
  const heading = `<div class="page-heading predict-heading"><div><h1>Make every answer count.</h1><p>Official questions. Model probabilities.</p></div><a class="predict-official" href="https://f1predict.formula1.com/" target="_blank" rel="noopener noreferrer">Open F1 Predict ↗</a></div>`;
  if (!state.available)
    return `<div class="predict-page">${heading}<section class="panel predict-unavailable" role="status"><span class="eyebrow">${publication ? "Recommendations unavailable" : "Checking publication"}</span><h2>${publication?.locked || publication?.status === "locked" ? "Round closed" : "Awaiting verified inputs"}</h2><p>${esc(state.message)}</p>${publication?.fetched_at ? `<p>Last checked ${esc(stamp(publication.fetched_at))}</p>` : ""}</section></div>`;
  const preference = risk === null ? null : riskPreference(risk);
  const result = preference
    ? publication.recommendation?.risk_profiles?.[preference]
    : publication.recommendation;
  if (!result)
    return `<div class="predict-page">${heading}<section class="panel predict-unavailable" role="status">${preference ? "Risk-adjusted recommendations are awaiting a refreshed publication." : "No verified recommendation in this publication."}</section></div>`;
  const lockedNote = state.locked
    ? `<section class="panel predict-unavailable predict-locked" role="status"><span class="eyebrow">Round locked</span><p>${esc(state.message)}</p>${publication.predictions_generated_at || publication.fetched_at ? `<p>Predictions last made ${esc(stamp(publication.predictions_generated_at ?? publication.fetched_at))}</p>` : ""}</section>`
    : "";
  return `<div class="predict-page">${heading}${lockedNote}
    <section class="predict-summary panel" aria-label="Predict recommendation summary"><div><span class="eyebrow">${publication.season} · official round ${publication.gameday_id}</span><h2>${result.complete ? "Your recommended answer sheet" : "Partial answer sheet"}</h2><p>${result.answers.length} of ${publication.questions.length} questions supported${result.complete ? "" : " · unsupported questions need your own decision"}</p></div><div><span class="eyebrow">${result.complete ? "Total" : "Supported answers"} expected points</span><strong class="predict-total">${number(result.expected_total_points)} <small>pts</small></strong></div></section>
    <div class="predict-question-grid">${[1, 0]
      .map(
        (parity) =>
          `<div class="predict-question-column">${publication.questions
            .filter((q) => q.number % 2 === parity)
            .map(
              (q) =>
                `<div class="predict-question-item" style="order: ${q.number}">${questionMarkup(
                  q,
                  result.answers.find((a) => a.question_id === q.id),
                  result.unsupported.find((a) => a.question_id === q.id),
                )}</div>`,
            )
            .join("")}</div>`,
      )
      .join("")}</div></div>`;
}
