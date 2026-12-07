"use strict";

const state = {
  threads: [], filter: "all", selected: null, detail: null,
  detailSignature: "", threadSignature: "", tab: "conversation", loading: false, lastSync: null,
};
let detailRequest = 0;
let toastTimeout;

const $ = (selector) => document.querySelector(selector);
const agents = { claude: "Claude", codex: "Codex" };
const iconPaths = {
  threads: ["M4 5h16v12H9l-5 4V5Z", "M8 9h8M8 13h5"],
  activity: ["M3 12h4l3-8 4 16 3-8h4"],
  review: ["M8 3h8v4H8z", "M8 5H5v16h14V5h-3M8 12h8M8 16h5"],
  attention: ["M12 3 2 21h20L12 3Z", "M12 9v5M12 17v.2"],
  check: ["M9 12l2 2 4-4", "M21 12a9 9 0 1 1-3-6.7"],
  search: ["M21 21l-5-5", "M18 10a8 8 0 1 1-16 0 8 8 0 0 1 16 0Z"],
  refresh: ["M20 7v5h-5", "M4 17v-5h5", "M6 7a7 7 0 0 1 12-1l2 3M4 15l2 3a7 7 0 0 0 12-1"],
  moon: ["M20.9 13A9 9 0 0 1 11 3a9 9 0 1 0 9.9 10Z"],
  sun: ["M12 2v2M12 20v2M2 12h2M20 12h2M5 5l1.5 1.5M17.5 17.5 19 19M5 19l1.5-1.5M17.5 6.5 19 5", "M16 12a4 4 0 1 1-8 0 4 4 0 0 1 8 0Z"],
  arrow: ["M5 12h14M14 7l5 5-5 5"],
  back: ["M19 12H5M10 7l-5 5 5 5"],
  chevron: ["m9 6 6 6-6 6"],
  runs: ["m13 2-9 12h7l-1 8 10-13h-7l1-7Z"],
  copy: ["M9 9h12v12H9z", "M15 5V3H3v12h2"],
};

function icon(name) {
  const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
  for (const [key, value] of Object.entries({ viewBox: "0 0 24 24", fill: "none", stroke: "currentColor", "stroke-width": "1.6", "stroke-linecap": "round", "stroke-linejoin": "round", "aria-hidden": "true", class: "icon" })) svg.setAttribute(key, value);
  for (const d of iconPaths[name] || iconPaths.threads) {
    const path = document.createElementNS(svg.namespaceURI, "path");
    path.setAttribute("d", d);
    svg.append(path);
  }
  return svg;
}
const taskStates = {
  awaiting_note: ["Awaiting note", ""], ready: ["Ready", "blue"],
  in_progress: ["In progress", "green"], awaiting_review: ["Needs review", "amber"],
  changes_requested: ["Changes requested", "amber"], closed: ["Completed", "green"],
};
const runStates = {
  configured: ["Configured", "blue"], awaiting_join: ["Awaiting Claude join", "amber"], running: ["Running", "green"],
  stopping: ["Stopping", "amber"], completed: ["Completed", "green"],
  stopped: ["Stopped", ""], limit_reached: ["Limit reached", "amber"],
  needs_attention: ["Needs attention", "red"], started: ["Working", "blue"],
  delivered: ["Delivered", "blue"], failed: ["Failed", "red"],
};

function node(tag, className = "", text) {
  const result = document.createElement(tag);
  if (className) result.className = className;
  if (text !== undefined) result.textContent = text;
  return result;
}

function dateValue(value) {
  if (value === null || value === undefined) return null;
  return typeof value === "number" ? new Date(value * 1000) : new Date(value);
}

function dateLabel(value) {
  const date = dateValue(value);
  if (!date || Number.isNaN(date.getTime())) return "Not recorded";
  return new Intl.DateTimeFormat(undefined, {
    month: "short", day: "numeric", hour: "2-digit", minute: "2-digit",
  }).format(date);
}

function relativeDate(value) {
  const date = dateValue(value);
  if (!date || Number.isNaN(date.getTime())) return "Not recorded";
  const seconds = Math.max(0, (Date.now() - date.getTime()) / 1000);
  if (seconds < 60) return "Just now";
  if (seconds < 3600) return `${Math.floor(seconds / 60)}m ago`;
  if (seconds < 86400) return `${Math.floor(seconds / 3600)}h ago`;
  if (seconds < 604800) return `${Math.floor(seconds / 86400)}d ago`;
  return new Intl.DateTimeFormat(undefined, { month: "short", day: "numeric" }).format(date);
}

function duration(seconds) {
  const total = Math.max(0, Math.round(seconds));
  if (total < 60) return `${total}s`;
  if (total < 3600) return `${Math.floor(total / 60)}m ${total % 60}s`;
  return `${Math.floor(total / 3600)}h ${Math.floor((total % 3600) / 60)}m`;
}

function badge(value, type = "task") {
  const mapping = type === "task" ? taskStates : runStates;
  const [label, color] = mapping[value] || [value.replaceAll("_", " "), ""];
  return node("span", `status ${color}`, label);
}

function attention(thread) {
  return thread.state !== "closed" && ["needs_attention", "limit_reached"].includes(thread.run?.state);
}

function displayStatus(thread) {
  if (thread.run?.state === "awaiting_join") return badge("awaiting_join", "run");
  return attention(thread) ? badge(thread.run.state, "run") : badge(thread.state);
}

function matchesFilter(thread, filter) {
  if (filter === "active") return thread.state !== "closed";
  if (filter === "review") return thread.state === "awaiting_review";
  if (filter === "attention") return attention(thread);
  if (filter === "closed") return thread.state === "closed";
  return true;
}

function avatar(agent) {
  const element = node("span", `avatar ${agent}`);
  element.setAttribute("aria-hidden", "true");
  const logo = node("img", "agent-logo");
  logo.src = agent === "claude" ? "/logos/claude.svg" : "/logos/codex.png";
  logo.alt = "";
  logo.width = 20;
  logo.height = 20;
  element.append(logo);
  return element;
}

function renderNavigation() {
  const nav = $("#navigation");
  const focused = nav.contains(document.activeElement) ? document.activeElement.dataset.filter : null;
  nav.replaceChildren();
  for (const [filter, label] of [
    ["all", "All threads"], ["active", "Active work"], ["review", "Needs review"],
    ["attention", "Needs attention"], ["closed", "Completed"],
  ]) {
    const button = node("button", `nav-button${state.filter === filter ? " selected" : ""}`);
    button.dataset.filter = filter;
    button.title = label;
    button.setAttribute("aria-label", label);
    button.setAttribute("aria-pressed", String(state.filter === filter));
    button.append(icon({ all: "threads", active: "activity", review: "review", attention: "attention", closed: "check" }[filter]), node("span", "", label),
      node("span", "count", String(state.threads.filter((thread) => matchesFilter(thread, filter)).length)));
    button.addEventListener("click", () => {
      state.filter = filter;
      if (state.selected) location.hash = "/";
      renderNavigation();
      renderList();
    });
    nav.append(button);
    if (focused === filter) button.focus({ preventScroll: true });
  }
}

function renderLiveRuns(threads) {
  const root = $("#live-runs");
  root.replaceChildren();
  const running = threads.filter((thread) => ["configured", "awaiting_join", "running", "stopping"].includes(thread.run?.state));
  root.hidden = !running.length;
  for (const thread of running) {
    const run = thread.run;
    const card = node("article", "live-run");
    const main = node("div");
    const label = node("div", "live-run-heading");
    const waiting = run.state === "awaiting_join" || (run.claude_transport === "desktop" && !run.claude_session && !run.started_at);
    label.append(icon("runs"), node("span", "", waiting ? "Waiting for Claude Desktop attachment" : run.state === "stopping" ? "Autonomous run stopping" : "Autonomous run active"));
    const title = node("a", "live-run-title", thread.id);
    title.href = `#/thread/${encodeURIComponent(thread.id)}`;
    const action = { awaiting_note: `${agents[thread.supervisor]} preparing a note`, ready: `${agents[thread.executor]} ready to execute`, in_progress: `${agents[thread.executor]} executing`, awaiting_review: `${agents[thread.supervisor]} reviewing` }[thread.state] || taskStates[thread.state]?.[0];
    main.append(label, title, node("p", "", waiting ? "No agent work dispatched · Execution budget starts after attachment" : `${action} · Round ${thread.round_number} · ${run.max_rounds}-round limit`));
    const right = node("div", "live-run-right");
    const clockGroup = node("div");
    const deadline = waiting ? run.join_deadline : run.deadline;
    const clock = node("time", "", deadline ? duration(deadline - Date.now() / 1000) : "Not started");
    if (deadline) clock.dataset.deadline = deadline;
    clockGroup.append(clock, node("small", "", waiting ? "remaining to attach" : "remaining in this run"));
    const link = node("a", "live-run-link", "Inspect run");
    link.href = `${title.href}?tab=runs`;
    link.append(icon("arrow"));
    right.append(clockGroup, link);
    card.append(main, right);
    if (run.started_at) {
      const progress = node("progress", "run-progress");
      progress.max = run.max_seconds;
      progress.value = Math.max(0, Date.now() / 1000 - run.started_at);
      progress.dataset.progressStart = run.started_at;
      progress.setAttribute("aria-label", "Time used in this run");
      card.append(progress);
    }
    root.append(card);
  }
}

function renderList() {
  const list = $("#thread-list");
  const focused = list.contains(document.activeElement) ? document.activeElement.getAttribute("href") : null;
  const query = $("#search").value.trim().toLocaleLowerCase();
  const supervisor = $("#supervisor").value;
  const sort = $("#sort").value;
  const threads = state.threads.filter((thread) => {
    const searchable = `${thread.id} ${thread.brief} ${thread.project_path || ""}`.toLocaleLowerCase();
    return matchesFilter(thread, state.filter) && (!supervisor || thread.supervisor === supervisor)
      && (!query || searchable.includes(query));
  });
  threads.sort((a, b) => {
    if (sort === "name") return a.id.localeCompare(b.id);
    if (sort === "active" && (a.state === "closed") !== (b.state === "closed")) {
      return a.state === "closed" ? 1 : -1;
    }
    return new Date(b.updated_at) - new Date(a.updated_at);
  });
  const active = state.threads.filter((thread) => thread.state !== "closed").length;
  $("#thread-total").textContent = state.threads.length;
  $("#list-heading").textContent = { all: "All threads", active: "Active work", review: "Needs review", attention: "Needs attention", closed: "Completed" }[state.filter];
  $("#list-description").textContent = `${active} active · ${state.threads.length - active} completed`;
  $("#list-footer").textContent = `Showing ${threads.length} of ${state.threads.length} threads`;
  renderLiveRuns(threads);
  list.replaceChildren();
  if (!threads.length) {
    const empty = node("div", "empty-state");
    empty.append(node("strong", "", state.threads.length ? "No matching threads" : "Your threads will appear here"),
      node("span", "", state.threads.length
        ? "Try another search or choose a different status."
        : "Start an Intercom task from Claude Code or Codex, then refresh this view."));
    list.append(empty);
    return;
  }
  for (const thread of threads) {
    const row = node("a", "thread-row");
    row.href = `#/thread/${encodeURIComponent(thread.id)}`;
    row.setAttribute("aria-label", `Open ${thread.id}`);
    const name = node("div", "thread-main");
    const glyph = node("span", `thread-glyph${["running", "configured"].includes(thread.run?.state) ? " running" : ""}`);
    glyph.append(icon(thread.state === "closed" ? "check" : thread.run?.state === "running" ? "runs" : "threads"));
    const info = node("div", "thread-info");
    const title = node("div", "thread-name", thread.id);
    title.dir = "auto";
    const description = node("div", "thread-description", thread.brief.replaceAll("\n", " "));
    description.dir = "auto";
    info.append(title, description);
    if (thread.project_path) {
      const project = node("div", "thread-project", thread.project_path);
      project.title = thread.project_path;
      info.append(project);
    }
    name.append(glyph, info);
    const pair = node("div", "agents");
    pair.setAttribute("aria-label", `${agents[thread.supervisor]} supervising, ${agents[thread.executor]} executing`);
    pair.append(avatar(thread.supervisor), node("span", "agent-name", agents[thread.supervisor]),
      node("span", "role-separator"), avatar(thread.executor),
      node("span", "agent-name", agents[thread.executor]));
    const status = node("div", "status-cell");
    status.append(displayStatus(thread), node("span", "round-label", `Round ${thread.round_number}`));
    const updated = node("time", "updated", relativeDate(thread.updated_at));
    updated.title = dateLabel(thread.updated_at);
    updated.dateTime = thread.updated_at;
    const chevron = icon("chevron");
    chevron.classList.add("row-chevron");
    row.append(name, pair, status, updated, chevron);
    list.append(row);
    if (focused === row.getAttribute("href")) row.focus({ preventScroll: true });
  }
}

function inlineText(parent, text) {
  const tokens = /(`[^`]+`|\*\*[^*]+\*\*|\[[^\]]+\]\([^\s)]+\))/g;
  let start = 0;
  for (const match of text.matchAll(tokens)) {
    parent.append(document.createTextNode(text.slice(start, match.index)));
    const part = match[0];
    if (part.startsWith("`")) parent.append(node("code", "", part.slice(1, -1)));
    else if (part.startsWith("**")) parent.append(node("strong", "", part.slice(2, -2)));
    else {
      const [, label, href] = part.match(/^\[([^\]]+)\]\((.+)\)$/);
      if (/^https?:\/\//i.test(href)) {
        const link = node("a", "", label);
        link.href = href;
        link.target = "_blank";
        link.rel = "noopener noreferrer";
        parent.append(link);
      } else parent.append(document.createTextNode(part));
    }
    start = match.index + part.length;
  }
  parent.append(document.createTextNode(text.slice(start)));
}

function richText(text) {
  const container = node("div", "message-text");
  container.dir = "auto";
  let code = null;
  let paragraph = [];
  let list = null;
  function flush() {
    if (paragraph.length) {
      const element = node("p");
      inlineText(element, paragraph.join("\n"));
      container.append(element);
      paragraph = [];
    }
    list = null;
  }
  const lines = text.split("\n");
  const cells = (line) => line.trim().replace(/^\||\|$/g, "").split("|").map((cell) => cell.trim());
  for (let index = 0; index < lines.length; index++) {
    const line = lines[index];
    if (line.trimStart().startsWith("```")) {
      flush();
      if (code) code = null;
      else {
        const pre = node("pre");
        code = node("code");
        pre.append(code);
        container.append(pre);
      }
      continue;
    }
    if (code) { code.textContent += line + "\n"; continue; }
    if (line.includes("|") && lines[index + 1]?.includes("|") && cells(lines[index + 1]).every((cell) => /^:?-{3,}:?$/.test(cell))) {
      flush();
      const scroller = node("div", "table-scroll");
      scroller.tabIndex = 0;
      scroller.setAttribute("role", "region");
      scroller.setAttribute("aria-label", "Report table");
      const table = node("table");
      const head = node("thead");
      const row = node("tr");
      for (const cell of cells(line)) {
        const th = node("th"); th.scope = "col"; inlineText(th, cell); row.append(th);
      }
      head.append(row); table.append(head);
      index++;
      const body = node("tbody");
      while (lines[index + 1]?.includes("|")) {
        const tr = node("tr");
        for (const cell of cells(lines[++index])) { const td = node("td"); inlineText(td, cell); tr.append(td); }
        body.append(tr);
      }
      table.append(body); scroller.append(table); container.append(scroller);
      continue;
    }
    if (!line.trim()) { flush(); continue; }
    const heading = line.match(/^#{1,6}\s+(.+)$/);
    if (heading) {
      flush();
      const element = node("h3");
      inlineText(element, heading[1]);
      container.append(element);
      continue;
    }
    const item = line.match(/^\s*[-*]\s+(.+)$/);
    if (item) {
      if (paragraph.length) flush();
      if (!list) { list = node("ul"); container.append(list); }
      const element = node("li");
      inlineText(element, item[1]);
      list.append(element);
      continue;
    }
    list = null;
    paragraph.push(line);
  }
  flush();
  return container;
}

function message(label, agent, value, recordedAt) {
  const card = node("article", "message");
  const header = node("div", "message-header");
  const author = node("div", "message-author");
  author.append(node("h3", "", label), node("span", "", `· ${agents[agent]}`));
  const time = node("time", "", dateLabel(recordedAt));
  header.append(avatar(agent), author, time);
  card.append(header, richText(value));
  return card;
}

function renderRounds(detail, expanded = new Map(), briefOpen = false) {
  const content = node("div");
  const brief = node("details", "brief");
  brief.open = briefOpen;
  brief.append(node("summary", "", "Task brief"), richText(detail.task.brief));
  content.append(brief);
  for (const round of [...detail.rounds].reverse()) {
    const element = node("details", "round");
    element.dataset.round = round.number;
    element.open = expanded.has(String(round.number))
      ? expanded.get(String(round.number)) : round.number === detail.rounds.at(-1)?.number;
    const summary = node("summary");
    const right = node("span", "round-summary-right");
    right.append(badge(round.state), node("span", "round-toggle"));
    summary.append(node("h2", "", `Round ${round.number}`), right);
    element.append(summary);
    if (round.bypassed) {
      element.append(node("p", "run-reason", "The operator’s one-time supervision bypass was recorded for this round."));
    }
    if (round.note) {
      element.append(message("Supervisor note", detail.task.supervisor, round.note, round.noted_at));
    } else {
      element.append(node("p", "missing-message", round.bypassed
        ? "Execution began with the recorded bypass." : "Waiting for a supervisor note."));
    }
    if (round.report) {
      element.append(message("Execution report", detail.task.executor, round.report, round.reported_at));
    } else {
      element.append(node("p", "missing-message", round.started_at
        ? "The executor has claimed this round. The report is pending." : "The executor has not claimed this round."));
    }
    if (round.feedback) {
      element.append(message(round.decision === "approve" ? "Approved" : "Changes requested",
        detail.task.supervisor, round.feedback, round.reviewed_at));
    } else if (round.report) {
      element.append(node("p", "missing-message", "The execution report is waiting for the supervisor’s review."));
    }
    content.append(element);
  }
  return content;
}

function renderRuns(detail) {
  const content = node("div");
  if (!detail.runs.length) {
    content.append(node("p", "missing-message", "This thread uses manual handoffs. It has no recorded autonomous runs."));
  }
  for (const run of detail.runs) {
    const element = node("article", "run");
    const title = node("div", "run-title");
    title.append(node("h2", "", dateLabel(run.created_at)), badge(run.state, "run"));
    const limit = `${duration(run.max_seconds)} limit · ${run.max_rounds} rounds · ${duration(run.turn_timeout_seconds)} per turn`;
    element.append(title, node("p", "run-meta", limit));
    if (run.reason) element.append(node("div", "run-reason", run.reason.replaceAll("_", " ")));
    element.append(richText(run.milestone));
    if (!run.dispatches.length) {
      element.append(node("p", "missing-message", "No agent turns were dispatched in this run."));
    }
    for (const dispatch of run.dispatches) {
      const item = node("div", "dispatch");
      const text = node("div");
      const labels = { note: "Supervisor note", execute: "Execution", review: "Review" };
      text.append(node("strong", "", `Round ${dispatch.round_number} · ${labels[dispatch.action] || dispatch.action}`),
        node("p", "", dateLabel(dispatch.started_at)));
      if (dispatch.detail) text.append(node("p", "", dispatch.detail.replaceAll("_", " ")));
      item.append(avatar(dispatch.agent), text, badge(dispatch.state, "run"));
      element.append(item);
    }
    content.append(element);
  }
  return content;
}

function renderActivity(detail) {
  const content = node("div");
  const labels = {
    round_created: "Round opened", note_saved: "Supervisor note saved",
    round_claimed: "Execution claimed", report_saved: "Execution report saved",
    review_saved: "Supervisor review saved",
  };
  if (!detail.events.length) {
    content.append(node("p", "missing-message", "This thread has no event log. Its saved notes and reports are in Conversation."));
  }
  for (const event of detail.events) {
    const item = node("div", "activity-row");
    const text = node("div");
    text.append(node("span", "", labels[event.kind] || event.kind.replaceAll("_", " ")),
      node("small", "", `Round ${event.round_number}`));
    item.append(text, node("time", "", dateLabel(event.created_at)));
    content.append(item);
  }
  return content;
}

function contextSection(label) {
  const section = node("section", "context-section");
  section.append(node("h2", "", label));
  return section;
}

function definitions(values) {
  const list = node("dl", "definition-list");
  for (const [label, value] of values) list.append(node("dt", "", label), node("dd", "", value));
  return list;
}

function renderContext(detail) {
  const context = node("aside", "thread-context");
  const roles = contextSection("Participants");
  for (const [agent, label] of [[detail.task.supervisor, "Supervisor"], [detail.task.executor, "Executor"]]) {
    const person = node("div", "role-person");
    const text = node("div", "", agents[agent]);
    text.append(node("small", "", label));
    person.append(avatar(agent), text);
    roles.append(person);
  }
  context.append(roles);
  const run = detail.runs[0];
  const overview = contextSection(run ? "Current run" : "Thread");
  if (run) {
    overview.append(definitions([
      ["Status", runStates[run.state]?.[0] || run.state],
      ["Time budget", duration(run.max_seconds)], ["Round budget", String(run.max_rounds)],
      ["Turn timeout", duration(run.turn_timeout_seconds)], ["Elapsed", run.started_at
        ? duration((run.finished_at || Date.now() / 1000) - run.started_at) : "Not started"],
    ]));
    if (run.started_at && !run.finished_at) {
      overview.querySelector("dd:last-child").dataset.elapsedStart = run.started_at;
    }
    if (run.reason) overview.append(node("p", "context-copy", run.reason.replaceAll("_", " ")));
  } else {
    overview.append(definitions([["Handoff mode", "Manual"], ["Rounds", String(detail.rounds.length)],
      ["Created", dateLabel(detail.task.created_at)]]));
  }
  context.append(overview);
  const sessions = contextSection("Agent sessions");
  let foundSession = false;
  for (const agent of ["claude", "codex"]) {
    const sessionId = detail.runs.find((item) => item[`${agent}_session`])?.[`${agent}_session`];
    if (!sessionId) continue;
    foundSession = true;
    const session = node("div", "session");
    const label = node("div", "session-label", agents[agent]);
    const copy = node("button", "text-button", "Copy ID");
    copy.prepend(icon("copy"));
    copy.setAttribute("aria-label", `Copy ${agents[agent]} session ID`);
    copy.addEventListener("click", () => copyText(sessionId));
    label.append(copy);
    session.append(label, node("p", "session-id", sessionId));
    if (agent === "codex" && /^[0-9a-f-]{36}$/i.test(sessionId)) {
      const link = node("a", "", "Open in Codex");
      link.href = `codex://threads/${encodeURIComponent(sessionId)}`;
      session.append(link);
    }
    sessions.append(session);
  }
  if (!foundSession) sessions.append(node("p", "context-copy", "No agent session IDs have been recorded for this thread."));
  context.append(sessions);
  if (run?.project_path) {
    const project = contextSection("Project");
    project.append(node("p", "context-copy", run.project_path));
    context.append(project);
  }
  return context;
}

function renderDetail() {
  const detail = state.detail;
  if (!detail) return;
  const currentRound = detail.rounds.at(-1);
  const root = $("#thread-detail");
  const focused = root.contains(document.activeElement) ? document.activeElement.id : null;
  const expanded = new Map([...root.querySelectorAll(".round")].map((round) => [round.dataset.round, round.open]));
  const briefOpen = root.querySelector(".brief")?.open || false;
  root.replaceChildren();
  const heading = node("div", "detail-heading");
  const title = node("div");
  title.append(node("h1", "", detail.task.id), node("p", "", `Created ${dateLabel(detail.task.created_at)}`));
  title.querySelector("h1").tabIndex = -1;
  const summary = { state: currentRound?.state || "awaiting_note", run: detail.runs[0] };
  heading.append(title, displayStatus(summary));
  const layout = node("div", "detail-layout");
  const conversation = node("div", "conversation");
  const tabs = node("div", "tabs");
  tabs.setAttribute("role", "tablist");
  tabs.setAttribute("aria-label", "Thread details");
  const tabOptions = [
    ["conversation", "Conversation"], ["runs", `Runs (${detail.runs.length})`], ["activity", "Activity"],
  ];
  function selectTab(key) {
    state.tab = key;
    history.replaceState(null, "", `#/thread/${encodeURIComponent(detail.task.id)}${key === "conversation" ? "" : `?tab=${key}`}`);
    renderDetail();
    $(`#tab-${key}`).focus({ preventScroll: true });
  }
  for (const [key, label] of tabOptions) {
    const tab = node("button", `tab${state.tab === key ? " selected" : ""}`, label);
    tab.prepend(icon({ conversation: "threads", runs: "runs", activity: "activity" }[key]));
    tab.id = `tab-${key}`;
    tab.tabIndex = state.tab === key ? 0 : -1;
    tab.setAttribute("role", "tab");
    tab.setAttribute("aria-controls", "detail-panel");
    tab.setAttribute("aria-selected", String(state.tab === key));
    tab.addEventListener("click", () => selectTab(key));
    tab.addEventListener("keydown", (event) => {
      const index = tabOptions.findIndex(([value]) => value === key);
      const next = { ArrowRight: (index + 1) % 3, ArrowLeft: (index + 2) % 3, Home: 0, End: 2 }[event.key];
      if (next !== undefined) {
        event.preventDefault();
        selectTab(tabOptions[next][0]);
      }
    });
    tabs.append(tab);
  }
  const panel = node("div");
  panel.id = "detail-panel";
  panel.tabIndex = 0;
  panel.setAttribute("role", "tabpanel");
  panel.setAttribute("aria-labelledby", `tab-${state.tab}`);
  panel.append(state.tab === "runs" ? renderRuns(detail)
    : state.tab === "activity" ? renderActivity(detail) : renderRounds(detail, expanded, briefOpen));
  conversation.append(tabs, panel);
  layout.append(conversation, renderContext(detail));
  root.append(heading, layout);
  if (focused) document.getElementById(focused)?.focus({ preventScroll: true });
  document.title = `${detail.task.id} · ClaudeCodexLoop`;
}

async function copyText(value) {
  try {
    await navigator.clipboard.writeText(value);
    $("#toast").textContent = "Session ID copied";
    $("#toast").hidden = false;
    clearTimeout(toastTimeout);
    toastTimeout = setTimeout(() => { $("#toast").hidden = true; }, 2500);
  } catch {
    showError("The session ID could not be copied. Select and copy the displayed ID.");
  }
}

function showError(message) {
  $("#error").textContent = message;
  $("#error").hidden = false;
}

async function fetchJSON(path) {
  const response = await fetch(path, { cache: "no-store" });
  const data = await response.json();
  if (!response.ok) throw new Error(data.message || "Intercom could not load this view. Try Refresh.");
  return data;
}

async function loadDetail(taskId) {
  const request = ++detailRequest;
  try {
    const detail = await fetchJSON(`/api/threads/${encodeURIComponent(taskId)}`);
    if (request !== detailRequest || state.selected !== taskId) return;
    const signature = JSON.stringify(detail);
    if (signature !== state.detailSignature) {
      const firstLoad = !state.detail;
      state.detail = detail;
      state.detailSignature = signature;
      renderDetail();
      if (firstLoad) $(".detail-heading h1").focus({ preventScroll: true });
    }
  } catch (error) {
    if (request !== detailRequest || state.selected !== taskId) return;
    showError(error.message);
    if (!state.detail) $("#thread-detail").replaceChildren(node("p", "missing-message", "Return to threads or try Refresh."));
  }
}

function route() {
  const prefix = "#/thread/";
  let selected = null;
  let selectedTab = "conversation";
  if (location.hash.startsWith(prefix)) {
    const [taskPart, query] = location.hash.slice(prefix.length).split("?", 2);
    const requestedTab = new URLSearchParams(query).get("tab");
    if (["runs", "activity"].includes(requestedTab)) selectedTab = requestedTab;
    try { selected = decodeURIComponent(taskPart); }
    catch { showError("The thread link is invalid. Return to the thread list."); }
  }
  if (selected !== state.selected) {
    state.selected = selected;
    state.detail = null;
    state.detailSignature = "";
    state.tab = selectedTab;
    ++detailRequest;
    $("#error").hidden = true;
    if (selected) $("#thread-detail").replaceChildren(node("div", "loading-state", "Loading conversation…"));
  } else if (selected && state.tab !== selectedTab) {
    state.tab = selectedTab;
    renderDetail();
  }
  $("#list-view").hidden = Boolean(selected);
  $("#detail-view").hidden = !selected;
  $("#detail-crumb").hidden = !selected;
  if (selected) loadDetail(selected);
  else {
    document.title = "Threads · ClaudeCodexLoop";
    renderList();
  }
}

async function refresh() {
  if (state.loading) return;
  state.loading = true;
  $("#refresh").disabled = true;
  try {
    const data = await fetchJSON("/api/threads");
    const signature = JSON.stringify(data.threads);
    const changed = signature !== state.threadSignature;
    state.threadSignature = signature;
    state.threads = data.threads;
    state.lastSync = new Date();
    document.body.dataset.connection = "connected";
    $("#database-name").textContent = data.database;
    $("#error").hidden = true;
    if (changed) {
      renderNavigation();
      renderList();
    } else {
      for (const time of document.querySelectorAll(".thread-row time")) time.textContent = relativeDate(time.dateTime);
    }
    if (state.selected) await loadDetail(state.selected);
    $("#sync-status").textContent = "Updated just now";
  } catch (error) {
    document.body.dataset.connection = "error";
    showError(error.message);
    $("#sync-status").textContent = "Connection interrupted";
    if (!state.lastSync) $("#thread-list").replaceChildren(node("div", "empty-state", "Unable to load threads. Try Refresh."));
  } finally {
    state.loading = false;
    $("#refresh").disabled = false;
  }
}

$("#search").addEventListener("input", renderList);
$("#supervisor").addEventListener("change", renderList);
$("#sort").addEventListener("change", renderList);
$("#refresh").addEventListener("click", refresh);
$("#refresh").append(icon("refresh"));
$("#search-icon").append(icon("search"));
$("#back-icon").append(icon("back"));
function setTheme(theme, persist = false) {
  document.documentElement.dataset.theme = theme;
  const toggle = $("#theme-toggle");
  toggle.replaceChildren(icon("moon"), node("span", "", "Dark mode"));
  toggle.setAttribute("aria-pressed", String(theme === "dark"));
  toggle.title = `Switch to ${theme === "dark" ? "light" : "dark"} theme`;
  if (persist) {
    savedTheme = theme;
    try { localStorage.setItem("intercom-theme", theme); } catch { /* The dashboard works without storage. */ }
  }
}
let savedTheme;
try { savedTheme = localStorage.getItem("intercom-theme"); } catch { /* Use the default theme. */ }
const systemTheme = window.matchMedia("(prefers-color-scheme: dark)");
if (!["light", "dark"].includes(savedTheme)) savedTheme = null;
setTheme(savedTheme || (systemTheme.matches ? "dark" : "light"));
systemTheme.addEventListener("change", (event) => {
  if (!savedTheme) setTheme(event.matches ? "dark" : "light");
});
$("#theme-toggle").addEventListener("click", () => setTheme(document.documentElement.dataset.theme === "dark" ? "light" : "dark", true));
document.addEventListener("keydown", (event) => {
  if (event.key === "/" && !event.metaKey && !event.ctrlKey && !event.altKey && !state.selected
      && !document.activeElement.matches("input,select,textarea,[contenteditable=true]")) {
    event.preventDefault();
    $("#search").focus();
  }
});
$(".skip-link").addEventListener("click", (event) => {
  event.preventDefault();
  $("#content").focus();
});
window.addEventListener("hashchange", route);
setInterval(() => {
  for (const clock of document.querySelectorAll("[data-elapsed-start]")) {
    clock.textContent = duration(Date.now() / 1000 - Number(clock.dataset.elapsedStart));
  }
  for (const clock of document.querySelectorAll("[data-deadline]")) clock.textContent = duration(Number(clock.dataset.deadline) - Date.now() / 1000);
  for (const progress of document.querySelectorAll("[data-progress-start]")) progress.value = Date.now() / 1000 - Number(progress.dataset.progressStart);
  if (state.lastSync && document.body.dataset.connection !== "error") $("#sync-status").textContent = `Updated ${relativeDate(state.lastSync.toISOString()).toLowerCase()}`;
  if ($("#auto-refresh").checked && document.visibilityState === "visible") refresh();
}, 3000);
document.addEventListener("visibilitychange", () => {
  if (document.visibilityState === "visible" && $("#auto-refresh").checked) refresh();
});
route();
refresh();
