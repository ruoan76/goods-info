// 导出任务面板（R-EXPORT-04）：原生 DOM + pinia toast，无 Vue 组件依赖。
// 页面关闭不影响后端任务；重新进入商品列表页自动恢复任务列表并轮询（8s）。
import DOMPurify from "dompurify";
import { useAppStore } from "./store.js";

const API_ROOT = "/api/v1";
const TOKEN_KEY = "mdm_token";
const SEEN_KEY = "mdm_export_seen";

let mounted = false;

function hdr() {
  const h = new Headers();
  const tk = localStorage.getItem(TOKEN_KEY);
  tk && h.set("Authorization", "Bearer " + tk);
  return h;
}

function seenSet() {
  return new Set(JSON.parse(localStorage.getItem(SEEN_KEY) || "[]"));
}

function markSeen(id) {
  const s = seenSet();
  s.add(id);
  localStorage.setItem(SEEN_KEY, JSON.stringify(Array.from(s).slice(-200)));
}

function fmtSize(n) {
  return n >= 1048576 ? (n / 1048576).toFixed(1) + " MB" : Math.round(n / 1024) + " KB";
}

function rowHtml(t) {
  const badge =
    t.status === "DONE"
      ? '<span style="color:#16a34a">已完成</span>'
      : t.status === "FAILED"
        ? '<span style="color:#dc2626">失败</span>'
        : t.status === "QUEUED"
          ? '<span style="color:#2563eb">排队中</span>'
          : '<span style="color:#2563eb">导出中…</span>';
  const meta =
    (t.total_rows ? Number(t.total_rows).toLocaleString() + " 条 · " : "") +
    (t.status === "DONE" && t.file_size ? fmtSize(Number(t.file_size)) + " · " : "") +
    (t.created_at ? new Date(t.created_at).toLocaleString("zh-CN", { hour12: false }) : "");
  const right =
    t.status === "DONE"
      ? '<button data-dl="' + t.task_id + '" style="cursor:pointer;border:1px solid #3b82f6;color:#3b82f6;background:#fff;border-radius:6px;padding:2px 10px;font-size:12px;white-space:nowrap">下载</button>'
      : t.status === "FAILED"
        ? '<span style="color:#9ca3af;font-size:12px;max-width:110px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap">' + (t.error || "").slice(0, 30) + "</span>"
        : "";
  return (
    '<div style="padding:8px 14px;border-bottom:1px solid #f9fafb;display:flex;justify-content:space-between;align-items:center;gap:8px">' +
    '<div style="min-width:0"><div>' +
    badge + " · " + (t.file_name || "商品导出") +
    '</div><div style="color:#9ca3af;font-size:12px;margin-top:2px">' + meta + "</div></div>" +
    right + "</div>"
  );
}

async function fetchTasks() {
  const resp = await fetch(API_ROOT + "/goods/export/tasks?limit=20", { headers: hdr() });
  if (!resp.ok) throw new Error("HTTP " + resp.status);
  const payload = await resp.json();
  return (payload && payload.data) || [];
}

function notify(tasks) {
  const store = useAppStore();
  for (const t of tasks) {
    if (!["DONE", "FAILED"].includes(t.status) || seenSet().has(t.task_id)) continue;
    markSeen(t.task_id);
    if (t.status === "DONE")
      store.toast(
        "导出任务已完成 · " + (t.total_rows ? Number(t.total_rows).toLocaleString() + " 条" : "") + "，右下角「导出任务」可下载",
        "ok",
      );
    else if (t.status === "FAILED")
      store.toast("导出任务失败：" + (t.error || "未知错误").slice(0, 60), "err");
  }
}

export async function refreshExportTasks() {
  const btn = document.getElementById("md-export-btn");
  const list = document.getElementById("md-export-list");
  if (!btn || !list) return;
  let tasks = [];
  try {
    tasks = await fetchTasks();
  } catch {
    btn.style.display = "none";
    list.replaceChildren();
    const panel = document.getElementById("md-export-panel");
    if (panel) panel.style.display = "none";
    return;
  }
  const running = tasks.filter((t) => ["RUNNING", "QUEUED"].includes(t.status)).length;
  const hasNew = tasks.some((t) => t.status === "DONE" && !seenSet().has(t.task_id));
  btn.style.display = tasks.length ? "block" : "none";
  btn.textContent =
    "导出任务" + (running ? "（" + running + " 进行中）" : "") + (hasNew ? " ·有新文件" : "");
  list.innerHTML = tasks.length
    ? DOMPurify.sanitize(tasks.map(rowHtml).join(""))
    : '<div style="padding:16px;color:#9ca3af;text-align:center">暂无导出任务</div>';
  list.querySelectorAll("[data-dl]").forEach((el) => {
    el.onclick = () => download(el.dataset.dl);
  });
  notify(tasks);
}

async function download(taskId) {
  const store = useAppStore();
  try {
    const url = API_ROOT + "/goods/export/task/" + encodeURIComponent(taskId) + "/download";
    const resp = await fetch(url + "?prepare=true", { headers: hdr() });
    if (!resp.ok) throw new Error("HTTP " + resp.status);
    const { data } = await resp.json();
    const link = document.createElement("a");
    link.href = url;
    link.download = data.file_name || "goods_export.csv";
    document.body.appendChild(link);
    link.click();
    link.remove();
    store.toast("已开始下载 " + link.download, "ok");
  } catch (e) {
    store.toast("下载失败：" + (e.message || e), "err");
  }
}

export function mountExportPanel() {
  if (mounted || document.getElementById("md-export-btn")) return;
  mounted = true;
  const btn = document.createElement("div");
  btn.id = "md-export-btn";
  btn.style.cssText =
    "position:fixed;right:16px;bottom:16px;z-index:9998;background:#111827;color:#fff;border-radius:20px;padding:8px 14px;font-size:13px;cursor:pointer;box-shadow:0 4px 12px rgba(0,0,0,.2);display:none;user-select:none";
  btn.textContent = "导出任务";
  btn.onclick = () => {
    const box = document.getElementById("md-export-panel");
    if (box) box.style.display = box.style.display === "flex" ? "none" : "flex";
    refreshExportTasks();
  };
  document.body.appendChild(btn);

  const box = document.createElement("div");
  box.id = "md-export-panel";
  box.style.cssText =
    "position:fixed;right:16px;bottom:60px;z-index:9998;background:#fff;border:1px solid #e5e7eb;border-radius:10px;box-shadow:0 8px 24px rgba(0,0,0,.15);width:390px;max-height:440px;display:none;flex-direction:column;overflow:hidden;font-size:13px";
  box.innerHTML =
    '<div style="padding:10px 14px;font-weight:600;border-bottom:1px solid #f3f4f6;display:flex;justify-content:space-between;align-items:center;gap:8px"><span>导出任务（可关页面，完成后回来下载）</span><span id="md-export-close" style="cursor:pointer;color:#9ca3af">✕</span></div><div id="md-export-list" style="overflow-y:auto;padding:4px 0"></div>';
  document.body.appendChild(box);
  box.querySelector("#md-export-close").onclick = () => (box.style.display = "none");

  refreshExportTasks();
  setInterval(refreshExportTasks, 8000);
}
