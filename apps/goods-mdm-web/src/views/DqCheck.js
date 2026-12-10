import { h, ref, onMounted } from "vue";
import { useAppStore } from "../store.js";
import { dqApi, errorMessage } from "../api.js";
import ConfirmDlg from "../components/ConfirmDlg.js";

const fmt = (n) => (n ?? 0).toLocaleString("en-US");
const SEV = {
  HIGH: { cls: "tag tg-red", label: "高" },
  MID: { cls: "tag tg-orange", label: "中" },
  INFO: { cls: "tag tg-gray", label: "提示" },
};

function secs(ms) {
  if (ms == null) return "";
  return ms >= 1000 ? (ms / 1000).toFixed(1) + "s" : ms + "ms";
}

const DqCheck = {
  name: "DqCheck",
  setup() {
    const store = useAppStore();
    const checks = ref([]);
    const loading = ref(false);
    const running = ref({});
    const runAllBusy = ref(false);
    const expanded = ref("");
    const items = ref([]);
    const itemTotal = ref(0);
    const page = ref(1);
    const itemsLoading = ref(false);
    const runs = ref([]);
    const summary = ref(null);
    const confirm = ref({ show: false, check: null, action: "" });
    const acting = ref(false);
    const PAGE_SIZE = 20;

    async function loadSummary() {
      try {
        summary.value = await dqApi.summary();
      } catch (e) {
        /* 总览失败不打断主流程 */
      }
    }

    async function loadChecks() {
      loading.value = true;
      try {
        const data = await dqApi.checks();
        checks.value = data.checks || [];
      } catch (e) {
        store.toast(errorMessage(e), "err");
      } finally {
        loading.value = false;
      }
    }

    async function loadRuns() {
      try {
        const data = await dqApi.runs();
        runs.value = data.runs || [];
      } catch (e) {
        /* 台账加载失败不打断主流程 */
      }
    }

    async function runCheck(c, silent = false) {
      running.value = { ...running.value, [c.id]: true };
      try {
        const r = await dqApi.run(c.id);
        if (!silent)
          store.toast(
            `「${c.name}」检查完成：发现 ${fmt(r.issue_count)} 条问题 · 耗时 ${secs(r.duration_ms)}`,
            "ok",
          );
        return r;
      } catch (e) {
        store.toast(`「${c.name}」检查失败：${errorMessage(e)}`, "err");
        return null;
      } finally {
        running.value = { ...running.value, [c.id]: false };
      }
    }

    async function runAll() {
      if (runAllBusy.value) return;
      runAllBusy.value = true;
      let okCount = 0, failCount = 0;
      for (const c of checks.value) {
        const r = await runCheck(c, true);
        if (r) okCount++;
        else failCount++;
        await loadChecks(); // 逐项刷新，页面可看到滚动进度
      }
      await loadRuns();
      await loadSummary();
      store.toast(
        `全部检查完成：成功 ${okCount} 项${failCount ? ` · 失败 ${failCount} 项` : ""}，请查看各项问题数`,
        failCount ? "err" : "ok",
      );
      runAllBusy.value = false;
    }

    async function openItems(c) {
      if (expanded.value === c.id) {
        expanded.value = "";
        items.value = [];
        return;
      }
      expanded.value = c.id;
      page.value = 1;
      items.value = [];
      await loadItems();
    }

    async function loadItems() {
      itemsLoading.value = true;
      try {
        const data = await dqApi.items(expanded.value, page.value, PAGE_SIZE);
        items.value = data.items || [];
        itemTotal.value = data.total || 0;
      } catch (e) {
        store.toast(errorMessage(e), "err");
      } finally {
        itemsLoading.value = false;
      }
    }

    function askAction(c, action) {
      if (action === "void" && !c.last_run) {
        store.toast("请先执行检查，确认问题数量后再作废", "err");
        return;
      }
      confirm.value = { show: true, check: c, action };
    }

    async function doConfirm() {
      if (acting.value) return; // 防双击重复提交
      const { check: c, action } = confirm.value;
      if (!c) return;
      acting.value = true;
      try {
        let r;
        if (action === "void") {
          r = await dqApi.void(c.id);
          store.toast(`已作废 ${fmt(r.voided)} 条 · 批次 ${r.batch_id}`, "ok");
        } else if (action === "repair") {
          r = await dqApi.repair(c.id);
          store.toast(`已修复 ${fmt(r.repaired)} 条 · 批次 ${r.batch_id}`, "ok");
        } else if (action === "close") {
          r = await dqApi.closeQuarantine(null);
          store.toast(`已结案 ${fmt(r.closed)} 条隔离记录 · 批次 ${r.batch_id}`, "ok");
        }
        confirm.value = { show: false };
        await loadChecks();
        await loadRuns();
        await loadSummary();
        if (expanded.value === c.id) await loadItems();
      } catch (e) {
        store.toast(errorMessage(e), "err");
      } finally {
        acting.value = false;
      }
    }

    async function exportList(c) {
      try {
        const { resp } = await dqApi.export(c.id);
        const blob = await resp.blob();
        const cd = resp.headers.get("content-disposition") || "";
        const a = document.createElement("a");
        a.href = URL.createObjectURL(blob);
        a.download = (cd.match(/filename="?([^";]+)"?/i) || [])[1] || `dq_${c.id}.csv`;
        a.click();
        URL.revokeObjectURL(a.href);
        store.toast("问题清单导出已开始", "ok");
      } catch (e) {
        store.toast(errorMessage(e), "err");
      }
    }

    onMounted(() => {
      loadSummary();
      loadChecks();
      loadRuns();
    });

    // ===== 渲染 =====
    const th = (t) => h("th", null, t);
    const td = (t, opts) => h("td", opts, t);

    const summaryCard = () => {
      const s = summary.value;
      if (!s) return null;
      const scoreCls =
        s.health_score >= 85 ? "tag tg-green" : s.health_score >= 60 ? "tag tg-orange" : "tag tg-red";
      const stat = (label, val, cls) =>
        h("div", { class: "stat-item" }, [
          h("div", { class: "stat-num" + (cls ? " " + cls : "") }, typeof val === "number" ? fmt(val) : val),
          h("div", { class: "stat-label" }, label),
        ]);
      const totalIssues = (s.checks || []).reduce(
        (a, c) => a + (c.issue_count || 0), 0);
      return h("div", { class: "card dq-summary" }, [
        h("div", { class: "dq-score" }, [
          h("div", { class: "dq-score-num" }, s.health_score == null ? "—" : String(s.health_score)),
          h("div", { class: "dq-score-cap" }, [
            h("span", { class: scoreCls }, "质量健康分"),
            h("div", { class: "check-desc" },
              s.health_score == null ? "待完成当前规则版本的检查" : `扣减 ${s.penalty} 分（按各检查项问题占比加权）`),
          ]),
        ]),
        stat("在档商品（ACTIVE）", s.active_total),
        stat("已检查问题数", totalIssues),
        stat("已作废", s.voided_total),
        stat("隔离待裁决", s.quarantine_open),
        h("div", { class: "dq-actions" }, [
          h(
            "button",
            {
              class: "btn sm",
              disabled: runAllBusy.value || loading.value,
              onClick: runAll,
            },
            runAllBusy.value ? "检查中…" : "一键执行全部检查",
          ),
        ]),
      ]);
    };

    const checkRow = (c) => {
      const lr = c.last_run;
      const sv = SEV[c.severity] || SEV.INFO;
      const isRun = running.value[c.id];
      const failed = lr && lr.status === "FAILED";
      const countCls =
        failed ? "tag tg-red"
        : lr && lr.issue_count > 0 ? "tag tg-red" : "tag tg-green";
      return h("tr", { key: c.id }, [
        h("td", null, [
          h("b", null, c.name),
          h("div", { class: "check-desc" }, c.desc),
        ]),
        td(h("span", { class: sv.cls }, sv.label)),
        td(
          lr
            ? `${lr.started_at?.slice(0, 19).replace("T", " ") || ""} · ${lr.operator} · ${secs(lr.duration_ms)}`
            : "未执行",
        ),
        td(
          lr
            ? h("span", { class: countCls }, failed ? "失败" : fmt(lr.issue_count))
            : h("span", { class: "tag tg-gray" }, "—"),
        ),
        h("td", null, [
          h(
            "button",
            {
              class: "btn plain sm",
              disabled: !!isRun || runAllBusy.value,
              onClick: () => runCheck(c),
            },
            isRun ? "检查中…" : "执行",
          ),
          " ",
          h("button", { class: "btn plain sm", onClick: () => openItems(c) },
            expanded.value === c.id ? "收起" : "明细"),
          " ",
          h("button", { class: "btn plain sm", onClick: () => exportList(c) }, "导出"),
          c.voidable && store.isAdmin
            ? h("button", {
                class: "btn plain sm danger",
                disabled: !lr || lr.issue_count === 0 || acting.value,
                onClick: () => askAction(c, "void"),
              }, "作废")
            : null,
          c.repairable && store.isAdmin
            ? h("button", {
                class: "btn plain sm",
                disabled: !lr || lr.issue_count === 0 || acting.value,
                onClick: () => askAction(c, "repair"),
              }, "修复")
            : null,
          c.id === "quarantine_conflict" && store.isAdmin
            ? h("button", {
                class: "btn plain sm danger",
                disabled: !lr || lr.issue_count === 0 || acting.value,
                onClick: () => askAction(c, "close"),
              }, "全部结案")
            : null,
        ]),
      ]);
    };

    const itemRow = (it) =>
      h("tr", { key: it.barcode || it.goods_name }, [
        td(h("span", { style: { fontFamily: "Menlo" } }, it.barcode ?? "")),
        td(it.goods_name ?? ""),
        td(it.category ?? ""),
        td(it.extra ?? ""),
      ]);

    const confirmMsg = () => {
      const { check: c, action } = confirm.value;
      if (!c) return "";
      const n = fmt(c.last_run?.issue_count || 0);
      if (action === "void")
        return `将按检查项「${c.name}」的口径，重新核对命中的商品并置为「已作废」，上次检查发现 ${n} 条。该操作会留快照与操作历史，可事后追溯。是否继续？`;
      if (action === "repair")
        return `将按修复规则处理「${c.name}」命中的商品，上次检查发现 ${n} 条，全程留快照与历史。是否继续？`;
      if (action === "close")
        return `将把隔离区 ${n} 条「一码多品」记录批量结案（状态置为 CLOSED，记录保留可追溯）。是否继续？`;
      return "";
    };

    return () =>
      h("div", null, [
        h("div", { class: "page-title" }, "质量检查"),
        h(
          "div",
          { class: "page-desc" },
          "内置治理规则自助检查 · 检查/明细/导出所有角色可用；作废/修复/结案仅数据管理员（Steward）可用，全部留痕可回溯",
        ),
        summaryCard(),
        h("div", { class: "card" }, [
          h("table", null, [
            h("thead", null, [
              h("tr", null, [
                th("检查项"),
                th("级别"),
                th("最近执行"),
                th("问题数"),
                th("操作"),
              ]),
            ]),
            h(
              "tbody",
              null,
              loading.value
                ? [h("tr", null, [h("td", { colspan: 5, class: "empty-row" }, "加载中…")])]
                : checks.value.map(checkRow),
            ),
          ]),
        ]),

        expanded.value
          ? h("div", { class: "card" }, [
              h("h3", null, [
                `问题明细 · ${(checks.value.find((x) => x.id === expanded.value) || {}).name || ""}`,
                h("span", { class: "tag tg-gray" }, fmt(itemTotal.value) + " 条"),
              ]),
              h("table", null, [
                h("thead", null, [
                  h("tr", null, [
                    th("条码 / 记录"),
                    th("商品名称 / 候选值A"),
                    th("分类 / 冲突字段"),
                    th("补充信息 / 候选值B"),
                  ]),
                ]),
                h(
                  "tbody",
                  null,
                  itemsLoading.value
                    ? [h("tr", null, [h("td", { colspan: 4, class: "empty-row" }, "加载中…")])]
                    : items.value.length
                      ? items.value.map(itemRow)
                      : [h("tr", null, [h("td", { colspan: 4, class: "empty-row" }, "没有问题数据 🎉")])],
                ),
              ]),
              h(
                "div",
                { class: "pager" },
                [
                  `共 ${fmt(itemTotal.value)} 条 · 第 ${page.value} 页 `,
                  h("button", {
                    disabled: page.value <= 1,
                    onClick: () => { page.value--; loadItems(); },
                  }, "‹"),
                  h("button", { class: "cur" }, String(page.value)),
                  h("button", {
                    onClick: () => { page.value++; loadItems(); },
                  }, "›"),
                ],
              ),
            ])
          : null,

        h("div", { class: "card" }, [
          h("h3", null, "最近执行记录"),
          h("table", null, [
            h("thead", null, [
              h("tr", null, [
                th("时间"),
                th("检查项"),
                th("问题数"),
                th("操作人"),
                th("耗时"),
                th("状态"),
              ]),
            ]),
            h(
              "tbody",
              null,
              runs.value.length
                ? runs.value.map((r) =>
                    h("tr", { key: r.run_id }, [
                      td((r.started_at || "").slice(0, 19).replace("T", " ")),
                      td(
                        (checks.value.find((x) => x.id === r.check_id) || {}).name ||
                          r.check_id,
                      ),
                      td(fmt(r.issue_count)),
                      td(r.operator),
                      td(secs(r.duration_ms)),
                      td(
                        r.status === "SUCCESS"
                          ? h("span", { class: "tag tg-green" }, "完成")
                          : h("span", { class: "tag tg-red" }, "失败"),
                      ),
                    ]),
                  )
                : [h("tr", null, [h("td", { colspan: 6, class: "empty-row" }, "暂无执行记录")])],
            ),
          ]),
        ]),

        h(ConfirmDlg, {
          show: confirm.value.show,
          title: confirm.value.action === "void" ? "确认整批作废"
            : confirm.value.action === "repair" ? "确认批量修复" : "确认批量结案",
          message: confirmMsg(),
          onConfirm: doConfirm,
          onCancel: () => (confirm.value = { show: false }),
        }),
      ]);
  },
};

export default DqCheck;
