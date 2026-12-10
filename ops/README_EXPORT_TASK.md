# 商品后台导出

应用将任务写入 PostgreSQL。独立的 `goods-mdm-export.service` 逐个执行任务，重启后重新领取中断的任务，最多尝试三次。导出通过只读数据库连接分批读取，文件写完后才发布。完成或失败的任务保留七天。任务与文件通过创建者账号访问。

首次部署先执行 `db/migrations/goods-mdm/r49_export_queue.sql`，待 API 的旧进程退出后启动导出服务。确认 `data/working/exports` 由服务用户管理。使用 `systemctl status goods-mdm-export.service` 和 `journalctl -u goods-mdm-export.service` 检查执行状态。

浏览器通过当前账号申请五分钟的下载授权，再由原生下载接收 CSV。原有直接发送 Bearer 的下载调用仍可使用。同步 CSV 保留 20 万行上限。大型导出使用后台任务入口。
