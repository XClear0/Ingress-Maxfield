"use strict";

const $ = (id) => document.getElementById(id);
const state = {
  token: "",
  config: null,
  job: null,
  result: null,
  portals: [],
  retained: [],
  step: 0,
  scale: 1,
  x: 0,
  y: 0,
  points: [],
  poll: null,
  timer: null,
  busy: false,
  drawtoolsText: "",
  drawtoolsJob: null,
};
const labels = {
  running: "计算中",
  completed: "已完成",
  failed: "计算失败",
  cancelled: "已停止",
};
const number = (value) => Number(value).toLocaleString("zh-CN");

async function api(path, payload) {
  const options =
    payload === undefined
      ? {}
      : {
          method: "POST",
          headers: {
            "Content-Type": "application/json",
            "X-Maxfield-Token": state.token,
          },
          body: JSON.stringify(payload),
        };
  const response = await fetch(path, options);
  const data = await response.json();
  if (!response.ok) throw new Error(data.error || "请求失败，请重试");
  return data;
}

function toast(message) {
  $("toast").textContent = message;
  $("toast").hidden = false;
  clearTimeout(state.timer);
  state.timer = setTimeout(() => {
    $("toast").hidden = true;
  }, 4000);
}

function page(name) {
  for (const section of ["workbench", "history", "guide"])
    $(section).hidden = section !== name;
  document.querySelectorAll("[data-page]").forEach((button) => {
    button.classList.toggle("active", button.dataset.page === name);
  });
  $("breadcrumb").textContent = {
    workbench: "规划工作台",
    history: "任务记录",
    guide: "使用说明",
  }[name];
  if (name === "history") loadHistory().catch((error) => toast(error.message));
}

function parsePreview(text) {
  const portals = [],
    retained = [],
    seen = new Set();
  for (const raw of text.replace(/^\uFEFF/, "").split(/\r?\n/)) {
    const line = raw.split("#")[0].trim();
    if (!line) continue;
    const fields = line.split(";").map((item) => item.trim());
    if (fields[0] === "EXISTING_LINK") {
      retained.push([Number(fields[1]), Number(fields[2])]);
      continue;
    }
    const match = line.match(/[?&]pll=([+-]?[\d.]+),([+-]?[\d.]+)/);
    if (!match) continue;
    const lat = Number(match[1]),
      lng = Number(match[2]);
    const key = `${lat},${lng}`;
    if (seen.has(key) || !Number.isFinite(lat) || !Number.isFinite(lng))
      continue;
    seen.add(key);
    portals.push({ id: portals.length, name: fields[0], lat, lng });
  }
  return { portals, retained };
}

function updateInput(preview = true) {
  const parsed = parsePreview($("portal-text").value);
  $("portal-count").textContent = parsed.portals.length;
  $("existing-count").textContent = parsed.retained.length;
  const previous = $("preferred").value;
  $("preferred").replaceChildren(new Option("不设置偏好", ""));
  parsed.portals.forEach((portal) => {
    $("preferred").add(new Option(`#${portal.id} · ${portal.name}`, portal.id));
  });
  if ([...$("preferred").options].some((item) => item.value === previous))
    $("preferred").value = previous;
  if (preview && !state.busy) {
    clearTimeout(state.poll);
    state.job = null;
    state.result = null;
    state.portals = parsed.portals;
    state.retained = parsed.retained;
    state.step = 0;
    showFiles({ files: [], status: "draft" });
    $("job-status").textContent = "尚未开始";
    $("job-status").className = "status";
    $("job-name").textContent = "本地规划引擎就绪";
    $("log").textContent = "输入已更新，点击「开始规划」计算新方案。";
    $("elapsed").textContent = "00:00";
    resetMetrics();
    fit();
    $("map-badge").textContent = parsed.portals.length
      ? "输入预览"
      : "等待导入";
    $("map-caption").textContent = parsed.portals.length
      ? `${parsed.portals.length} 个 Portal · 坐标预览，尚未计算`
      : "导入 Portal，预览你的下一次行动";
  }
}

async function readFile(file) {
  if (!file) return;
  if (file.size > 2 * 1024 * 1024) return toast("文件最大支持 2 MB");
  $("portal-text").value = await file.text();
  $("plan-name").value = file.name.replace(/\.[^.]+$/, "");
  $("file-label").textContent = file.name;
  updateInput();
}

function resetMetrics() {
  for (const key of ["ap", "fields", "links", "time"])
    $(`metric-${key}`).textContent = "—";
  $("ap-note").textContent = "完成规划后显示";
  $("link-note").textContent = "既有连线单独保留";
  $("time-note").textContent = "包含移动与出链时间";
  $("step").disabled = true;
  $("step").max = 0;
  $("step").value = 0;
  $("previous").disabled = $("next").disabled = true;
  $("step-label").textContent = "等待计算结果";
  $("step-description").textContent =
    "计算完成后，可逐条查看 Link 方向、所属 Agent 与成场结果。";
}

function svgElement(name, attributes = {}, text) {
  const element = document.createElementNS("http://www.w3.org/2000/svg", name);
  Object.entries(attributes).forEach(([key, value]) =>
    element.setAttribute(key, value),
  );
  if (text !== undefined) element.textContent = text;
  return element;
}

function fit() {
  state.scale = 1;
  state.x = state.y = 0;
  draw();
}

function draw() {
  const group = $("geometry");
  group.replaceChildren();
  group.removeAttribute("transform");
  const bounds = $("map").getBoundingClientRect();
  const height = (900 * bounds.height) / Math.max(bounds.width, 1);
  const pointScale = 900 / Math.max(bounds.width, 1);
  $("map").setAttribute("viewBox", `0 0 900 ${height}`);
  $("map").querySelector(":scope > rect").setAttribute("height", height);
  const portals = state.portals;
  if (!portals.length) {
    group.setAttribute("transform", `translate(0 ${(height - 490) / 2})`);
    group.append(
      svgElement("path", {
        d: "M325 338 444 126 575 338Z M325 338 450 264 575 338 M450 264 444 126",
        fill: "#9ac66a08",
        stroke: "#56734b",
        "stroke-width": "1",
        "stroke-dasharray": "5 7",
      }),
    );
    for (const [x, y] of [
      [325, 338],
      [444, 126],
      [575, 338],
      [450, 264],
    ])
      group.append(
        svgElement("circle", {
          cx: x,
          cy: y,
          r: 5,
          fill: "#172d21",
          stroke: "#89a56c",
        }),
      );
    group.append(
      svgElement(
        "text",
        { x: 450, y: 396, "text-anchor": "middle", class: "diagram-empty" },
        "你的下一片 Field，从这里开始",
      ),
    );
    group.append(
      svgElement(
        "text",
        { x: 450, y: 420, "text-anchor": "middle", class: "diagram-subtitle" },
        "IMPORT PORTALS TO BEGIN",
      ),
    );
    return;
  }
  const cosine = Math.cos(
    ((portals.reduce((sum, item) => sum + item.lat, 0) / portals.length) *
      Math.PI) /
      180,
  );
  const xs = portals.map((item) => item.lng * cosine),
    ys = portals.map((item) => -item.lat);
  const minX = Math.min(...xs),
    maxX = Math.max(...xs),
    minY = Math.min(...ys),
    maxY = Math.max(...ys);
  const factor = Math.min(
    720 / Math.max(maxX - minX, 0.00001),
    Math.max(150, height - 120) / Math.max(maxY - minY, 0.00001),
  );
  const points = portals.map((item, index) => [
    450 + (xs[index] - (minX + maxX) / 2) * factor,
    height / 2 - 10 + (ys[index] - (minY + maxY) / 2) * factor,
  ]);
  state.points = points;
  group.setAttribute(
    "transform",
    `translate(${450 + state.x} ${height / 2 + state.y}) scale(${state.scale}) translate(-450 ${-height / 2})`,
  );
  const line = (a, b, attributes) => {
    if (!points[a] || !points[b]) return;
    group.append(
      svgElement("line", {
        x1: points[a][0],
        y1: points[a][1],
        x2: points[b][0],
        y2: points[b][1],
        ...attributes,
        "vector-effect": "non-scaling-stroke",
      }),
    );
  };
  const links = state.result?.links || [];
  links.slice(0, state.step).forEach((link) => {
    link.fields.forEach((field) =>
      group.append(
        svgElement("polygon", {
          points: field.map((id) => points[id].join(",")).join(" "),
          fill: "#b0e578",
          "fill-opacity": ".045",
          stroke: "none",
        }),
      ),
    );
  });
  state.retained.forEach(([a, b]) =>
    line(a, b, {
      stroke: "#82958c",
      "stroke-width": "1.3",
      "stroke-dasharray": "5 5",
    }),
  );
  links.forEach((link) => {
    const current = link.order === state.step;
    line(link.origin, link.target, {
      stroke: current
        ? "#dcff9e"
        : link.order <= state.step
          ? "#9cc86c"
          : "#72935c",
      "stroke-opacity": link.order <= state.step ? ".85" : ".22",
      "stroke-width": current ? "2.6" : "1.2",
      ...(current ? { "marker-end": "url(#arrow)" } : {}),
    });
  });
  portals.forEach((portal, index) => {
    const [x, y] = points[index],
      item = svgElement("g", {
        class: "portal-group",
        tabindex: "0",
        role: "button",
        "aria-label": `Portal ${portal.id} ${portal.name}`,
      });
    item.append(
      svgElement(
        "title",
        {},
        `#${portal.id} ${portal.name}\n${portal.lat}, ${portal.lng}`,
      ),
    );
    item.append(
      svgElement("circle", {
        cx: x,
        cy: y,
        r: 5 * pointScale,
        class: "portal-point",
      }),
    );
    item.append(
      svgElement(
        "text",
        {
          x: x + 10 * pointScale,
          y: y - 8 * pointScale,
          "font-size": 12 * pointScale,
          class: "portal-label",
        },
        portal.id,
      ),
    );
    const select = () => {
      $("map-caption").textContent =
        `#${portal.id} ${portal.name} · ${portal.lat.toFixed(6)}, ${portal.lng.toFixed(6)}`;
    };
    item.addEventListener("click", select);
    item.addEventListener("keydown", (event) => {
      if (event.key === "Enter") select();
    });
    group.append(item);
  });
}

function setStep(value) {
  const links = state.result?.links || [];
  state.step = Math.min(links.length, Math.max(0, Number(value)));
  $("step").value = state.step;
  $("step-label").textContent = `${state.step} / ${links.length}`;
  $("previous").disabled = state.step === 0;
  $("next").disabled = state.step === links.length;
  const link = links[state.step - 1];
  $("step-description").textContent = link
    ? `Agent ${link.agent} · #${link.origin} ${state.portals[link.origin].name} → #${link.target} ${state.portals[link.target].name} · 新增 ${link.fields.length} Field`
    : "初始状态 · 保留 Intel 既有 Link，尚未创建新 Link。";
  draw();
}

function renderResult(result) {
  state.result = result;
  state.portals = result.portals;
  state.retained = result.existing_links;
  const metrics = result.metrics;
  $("metric-ap").textContent = number(metrics.ap);
  $("metric-fields").textContent = number(metrics.fields);
  $("metric-links").textContent = number(metrics.links);
  $("metric-time").textContent = `${metrics.build_minutes} min`;
  $("ap-note").textContent =
    metrics.ap_gap === 0
      ? "已达到模型内 AP 理论上限"
      : `距理论上限最多 ${number(metrics.ap_gap)} AP`;
  $("link-note").textContent =
    `另保留 ${result.existing_links.length} 条既有 Link`;
  $("time-note").textContent =
    `${metrics.agents} 位 Agent · 路线 ${metrics.walk_km} km`;
  $("map-badge").textContent = "已验证规划";
  $("map-caption").textContent =
    `${result.portals.length} Portal · ${linksLabel(metrics)} · 可逐步回放`;
  $("step").disabled = false;
  $("step").max = result.links.length;
  fit();
  setStep(result.links.length);
}

function linksLabel(metrics) {
  return `${metrics.links} Link / ${metrics.fields} Field`;
}

function showFiles(job) {
  const container = $("downloads");
  container.replaceChildren();
  $("file-count").textContent = job.files.length;
  if (job.status !== "completed" || state.drawtoolsJob !== job.id) {
    $("iitc-tools").hidden = true;
    $("iitc-paste").hidden = true;
    $("iitc-paste").value = "";
    state.drawtoolsText = "";
    state.drawtoolsJob = null;
  }
  if (job.status !== "completed") {
    $("download-note").textContent =
      "规划成功后可下载完整结果，运行中请查看日志。";
    return;
  }
  const add = (name, title, featured = false) => {
    const anchor = document.createElement("a");
    anchor.className = "download" + (featured ? " featured" : "");
    anchor.href = `/api/jobs/${job.id}/${name === "archive" ? "archive" : `files/${encodeURIComponent(name)}`}`;
    anchor.download = name === "archive" ? `${job.name}.zip` : name;
    anchor.textContent = title;
    container.append(anchor);
  };
  add("archive", "下载全部文件 · ZIP", true);
  if (job.files.includes("drawtools.json"))
    add("drawtools.json", "下载 Draw Tools JSON", true);
  job.files
    .filter(
      (name) =>
        name !== "drawtools.json" &&
        name !== "plan.json" &&
        name !== "input.txt" &&
        name !== "progress.log",
    )
    .forEach((name) => add(name, name));
  $("download-note").textContent = `保存位置 · ${job.directory}`;
}

async function prepareIITC(job) {
  if (
    job.status !== "completed" ||
    !job.result ||
    !job.files.includes("drawtools.json") ||
    state.drawtoolsJob === job.id
  )
    return;
  try {
    const response = await fetch(`/api/jobs/${job.id}/files/drawtools.json`);
    if (!response.ok) throw new Error("无法读取 Draw Tools 数据");
    const drawing = await response.json();
    if (state.job?.id !== job.id) return;
    if (!Array.isArray(drawing)) throw new Error("Draw Tools 数据格式错误");
    state.drawtoolsJob = job.id;
    if (!drawing.length) return;
    state.drawtoolsText = JSON.stringify(drawing);
    const portals = job.result.portals;
    const lat =
      portals.reduce((sum, portal) => sum + portal.lat, 0) / portals.length;
    const lng =
      portals.reduce((sum, portal) => sum + portal.lng, 0) / portals.length;
    $("open-iitc").href =
      `https://intel.ingress.com/intel?ll=${lat.toFixed(6)},${lng.toFixed(6)}&z=16`;
    $("iitc-hint").textContent =
      `已准备 ${drawing.length} 条新 Link，可追加到 IITC 的 Draw Tools。`;
    $("iitc-tools").hidden = false;
  } catch (error) {
    toast(`${error.message}，请使用结果文件下载 JSON`);
  }
}

$("send-iitc").addEventListener("click", () => {
  if (!state.drawtoolsText) return;
  const unhandled = window.dispatchEvent(new CustomEvent("maxfield:send", {
    cancelable: true,
    detail: JSON.stringify({ url: $("open-iitc").href, content: state.drawtoolsText }),
  }));
  if (unhandled) toast("请启用新版 Maxfield Portal Exporter，或复制连线 JSON。");
});
window.addEventListener("maxfield:transfer-status", (event) => {
  if (typeof event.detail === "string") toast(event.detail);
});

$("copy-iitc").addEventListener("click", async () => {
  const text = state.drawtoolsText;
  if (!text) return;
  try {
    await navigator.clipboard.writeText(text);
    toast("已复制 IITC 连线 JSON，在 Draw Tools 中粘贴导入即可");
  } catch {
    const textarea = $("iitc-paste");
    textarea.value = text;
    textarea.hidden = false;
    textarea.focus();
    textarea.select();
    // For browsers without Clipboard API permission, keep selectable text.
    let copied = false;
    try {
      copied = document.execCommand("copy");
    } catch {
      /* manual copy */
    }
    if (copied) {
      textarea.hidden = true;
      toast("已复制 IITC 连线 JSON");
    } else {
      toast("请复制已选中的 JSON，或下载 Draw Tools 文件");
    }
  }
});

function importIITCPortals(event) {
  event.preventDefault();
  const reply = (ok, message) => window.dispatchEvent(new CustomEvent("maxfield:transfer-receipt", {
    detail: JSON.stringify({ ok, message }),
  }));
  const content = event.detail;
  if (state.busy) {
    reply(false, "已有规划正在计算，完成后可从 IITC 重新发送 Portal 列表。");
    return;
  }
  if (typeof content !== "string" || !parsePreview(content).portals.length) {
    reply(false, "收到的 IITC 列表没有可识别的 Portal。");
    return;
  }
  $("portal-file").value = "";
  $("portal-text").value = content;
  $("portal-text").hidden = false;
  $("plan-name").value = "maxfield-portals";
  $("file-label").textContent = "来自 IITC";
  $("preferred").value = "";
  $("form-error").hidden = true;
  page("workbench");
  updateInput();
  const message = `已导入 ${state.portals.length} 个 Portal，可确认参数后开始规划。`;
  toast(message);
  reply(true, message);
}

function setBusy(busy) {
  state.busy = busy;
  $("submit").disabled = busy;
  $("cancel").hidden = !busy;
  $("sample").disabled = busy;
  for (const element of $("plan-form").elements) {
    if (element.id !== "cancel") element.disabled = busy;
  }
}

async function loadJob(identity) {
  const job = await api(`/api/jobs/${identity}`);
  const changed = !state.job || state.job.id !== job.id;
  if (changed && job.files.includes("input.txt")) {
    const source = await fetch(`/api/jobs/${identity}/files/input.txt`);
    if (source.ok) {
      $("portal-text").value = await source.text();
      $("plan-name").value = job.name;
      $("file-label").textContent = `${job.name}.txt`;
      updateInput(false);
      const parsed = parsePreview($("portal-text").value);
      state.portals = parsed.portals;
      state.retained = parsed.retained;
      if (job.result) {
        $("agents").value = String(job.result.metrics.agents);
        $("preferred").value =
          job.result.metrics.preferred_portal == null
            ? ""
            : String(job.result.metrics.preferred_portal);
      }
      if (!job.result) fit();
    }
  }
  state.job = job;
  setBusy(job.status === "running");
  $("job-name").textContent = job.name;
  $("job-status").textContent = labels[job.status];
  $("job-status").className = `status ${job.status}`;
  $("log").textContent = job.log || "正在启动独立计算进程…";
  $("log").scrollTop = $("log").scrollHeight;
  const duration = Math.max(
    0,
    Math.floor((job.finished || Date.now() / 1000) - job.created),
  );
  $("elapsed").textContent =
    `${String(Math.floor(duration / 60)).padStart(2, "0")}:${String(duration % 60).padStart(2, "0")}`;
  showFiles(job);
  if (job.result && (changed || !state.result)) renderResult(job.result);
  await prepareIITC(job);
  if (job.status === "running")
    state.poll = setTimeout(() => loadJob(identity).catch(pollFailure), 1200);
  else {
    if (job.status === "failed") toast(job.error);
    if (job.status === "failed" || job.status === "cancelled")
      $("map-badge").textContent = labels[job.status];
    if (changed) page("workbench");
    loadHistory().catch(() => {});
  }
}

function pollFailure(error) {
  toast(`无法读取任务进度 · ${error.message}`);
  if (state.job?.status === "running")
    state.poll = setTimeout(
      () => loadJob(state.job.id).catch(pollFailure),
      3000,
    );
}

async function loadHistory() {
  const jobs = await api("/api/jobs");
  $("history-count").textContent = jobs.length;
  const list = $("history-list");
  list.replaceChildren();
  if (!jobs.length) {
    const empty = document.createElement("div");
    empty.className = "panel empty-state";
    empty.textContent = "还没有任务记录。创建第一份规划，开始你的行动。";
    list.append(empty);
  }
  jobs.forEach((job) => {
    const button = document.createElement("button");
    button.className = "panel history-item";
    const text = document.createElement("div"),
      title = document.createElement("strong"),
      detail = document.createElement("small"),
      status = document.createElement("span");
    title.textContent = job.name;
    detail.textContent = `${job.portals} Portal · ${job.existing_links} 既有 Link · ${new Date(job.created * 1000).toLocaleString("zh-CN")}`;
    status.textContent = labels[job.status];
    status.className = `status ${job.status}`;
    text.append(title, detail);
    button.append(text, status);
    button.addEventListener("click", () => {
      clearTimeout(state.poll);
      state.result = null;
      resetMetrics();
      page("workbench");
      loadJob(job.id).catch((error) => toast(error.message));
    });
    list.append(button);
  });
  return jobs;
}

$("plan-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  $("form-error").hidden = true;
  const options = {
    num_agents: Number($("agents").value),
    res_colors: $("resistance").checked,
  };
  for (const [id, name] of [
    ["workers", "num_cpus"],
    ["preferred", "prefer_key_portal"],
    ["budget", "topology_search_runtime"],
    ["iterations", "num_field_iterations"],
  ]) {
    if ($(id).value !== "") options[name] = Number($(id).value);
  }
  try {
    updateInput();
    setBusy(true);
    const job = await api("/api/jobs", {
      filename: $("plan-name").value + ".txt",
      content: $("portal-text").value,
      options,
    });
    clearTimeout(state.poll);
    state.result = null;
    resetMetrics();
    $("map-badge").textContent = "正在计算";
    tab("log");
    await loadJob(job.id);
  } catch (error) {
    setBusy(false);
    $("form-error").textContent = error.message;
    $("form-error").hidden = false;
  }
});

$("cancel").addEventListener("click", async () => {
  $("cancel").disabled = true;
  try {
    await api(`/api/jobs/${state.job.id}/cancel`, {});
    await loadJob(state.job.id);
  } catch (error) {
    toast(error.message);
  } finally {
    $("cancel").disabled = false;
  }
});
$("sample").addEventListener("click", async () => {
  try {
    const response = await fetch("/sample.txt");
    if (!response.ok) throw new Error("无法加载示例");
    $("portal-text").value = await response.text();
    $("plan-name").value = "Courthouse Square";
    $("file-label").textContent = "courthouse-square.txt";
    updateInput();
    toast("已加载 18 个 Portal，点击开始规划以计算真实结果");
  } catch (error) {
    toast(error.message);
  }
});
$("portal-file").addEventListener("change", (event) =>
  readFile(event.target.files[0]).catch((error) => toast(error.message)),
);
$("portal-text").addEventListener("input", () => updateInput());
$("paste-toggle").addEventListener("click", () => {
  $("portal-text").hidden = !$("portal-text").hidden;
  if (!$("portal-text").hidden) $("portal-text").focus();
});
for (const name of ["dragenter", "dragover"])
  $("dropzone").addEventListener(name, (event) => {
    event.preventDefault();
    if (!state.busy) $("dropzone").classList.add("dragging");
  });
$("dropzone").addEventListener("dragleave", () =>
  $("dropzone").classList.remove("dragging"),
);
$("dropzone").addEventListener("drop", (event) => {
  event.preventDefault();
  $("dropzone").classList.remove("dragging");
  if (!state.busy)
    readFile(event.dataTransfer.files[0]).catch((error) =>
      toast(error.message),
    );
});
document
  .querySelectorAll("[data-page]")
  .forEach((button) =>
    button.addEventListener("click", () => page(button.dataset.page)),
  );
$("refresh-history").addEventListener("click", () =>
  loadHistory().catch((error) => toast(error.message)),
);
function tab(name) {
  for (const key of ["log", "files"]) {
    $(`${key}-pane`).hidden = key !== name;
    $(`${key}-tab`).classList.toggle("active", key === name);
    $(`${key}-tab`).setAttribute("aria-selected", key === name);
  }
}
$("log-tab").addEventListener("click", () => tab("log"));
$("files-tab").addEventListener("click", () => tab("files"));
$("step").addEventListener("input", (event) => setStep(event.target.value));
$("previous").addEventListener("click", () => setStep(state.step - 1));
$("next").addEventListener("click", () => setStep(state.step + 1));
$("fit").addEventListener("click", fit);
function zoom(factor) {
  state.scale = Math.min(8, Math.max(0.4, state.scale * factor));
  draw();
}
$("zoom-in").addEventListener("click", () => zoom(1.2));
$("zoom-out").addEventListener("click", () => zoom(1 / 1.2));
$("map").addEventListener(
  "wheel",
  (event) => {
    event.preventDefault();
    zoom(event.deltaY < 0 ? 1.1 : 1 / 1.1);
  },
  { passive: false },
);
let drag = null;
$("map").addEventListener("pointerdown", (event) => {
  drag = {
    x: event.clientX,
    y: event.clientY,
    originalX: state.x,
    originalY: state.y,
  };
  $("map").setPointerCapture(event.pointerId);
});
$("map").addEventListener("pointermove", (event) => {
  if (!drag) return;
  const factor = 900 / $("map").getBoundingClientRect().width;
  state.x = drag.originalX + (event.clientX - drag.x) * factor;
  state.y = drag.originalY + (event.clientY - drag.y) * factor;
  draw();
});
$("map").addEventListener("pointerup", () => {
  drag = null;
});
$("map").addEventListener("pointercancel", () => {
  drag = null;
});

async function init() {
  new ResizeObserver(draw).observe($("map-stage"));
  draw();
  try {
    state.config = await api("/api/config");
    state.token = state.config.token;
    $("engine").textContent = `本地引擎 · ${state.config.cpus} 核`;
    const jobs = await loadHistory();
    const active = jobs.find((job) => job.status === "running");
    if (active) await loadJob(active.id);
  } catch (error) {
    $("engine").textContent = "引擎连接失败";
    toast(error.message);
  }
}
init().finally(() => window.addEventListener("maxfield:receive-portals", importIITCPortals));
