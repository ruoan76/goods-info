# 治理批次审批单

> 每个写库批次必须先在 `sys_gov_batch` 登记本单，再执行。无本单的批次视为违规，
> 其数据变更不可回滚、不可审计。

## 1. 基本信息

| 项 | 填写 |
|---|---|
| 批次号 `batch_id` | `R{N}_{PURPOSE}_{YYYYMMDD}` |
| 批次类型 `batch_type` | RECATEGORIZE / FIELD_FIX / CLEANUP |
| 规则版本 `rule_version` | 词表或规则文件版本号 |
| 申请人 `operator` | 账号名（非「系统管理员」这类泛称） |
| 复核人 `reviewer` | **必须与申请人是不同账号** |
| 申请时间 | |

## 2. 变更范围

| 项 | 填写 |
|---|---|
| 预计影响行数 `input_rows` | 执行前 `SELECT count(*)` 实测值，不写估算 |
| 涉及分类 | 源分类 ID → 目标分类 ID |
| 变更字段 | category_id / category_path / 其他 |
| 是否改 `mdm_goods` | 是 / 否 |

## 3. 前置条件（全部打勾才能执行）

- [ ] 已核对 `pg_dump` 备份可完整读取（`pg_restore -l` 通过）
- [ ] 已创建 `<batch_id>_snapshot` 表，行数 == `input_rows`
- [ ] 已确认无并发批次正在运行（`sys_gov_batch.status != RUNNING`）
- [ ] 已准备回滚 SQL（见下）

## 4. 回滚 SQL（必须先写好再执行）

```sql
-- 回滚：从快照还原分类
UPDATE mdm_goods g
   SET category_id = s.old_cat
  FROM <batch_id>_snapshot s
 WHERE g.barcode = s.barcode;
```

## 5. 执行后校验（全部通过才算完成）

| 检查项 | 期望 | 实测 |
|---|---|---|
| 受影响行数 | == `input_rows` | |
| `mdm_goods_history` 新增条码数 | >= 受影响行数 | |
| 快照表行数 | == `input_rows` | |
| `sys_gov_batch.status` | `SUCCESS` 且 `finished_at` 非空 | |
| 重复名跨桶数变化 | 未增加 | |

## 6. 已知不可接受的做法

- ❌ 直接用 `postgres` 超管账号改 `mdm_goods` 而不写 history
- ❌ 先改数据再补快照
- ❌ 同一人既是申请人又是复核人
- ❌ 批次结束后 `status` 停留在 `RUNNING`
