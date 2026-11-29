# 后台导出任务运维备忘（R-EXPORT-04, 2026-11-28）
- 任务表: sys_export_task；文件目录: data/working/exports（属主必须 ubuntu，服务以 ubuntu 运行）
- 发布链路: 前端改动必须 npm run build → 拷 dist 到 /var/www/goods-mdm/releases/<stamp> → ln -sfn 切 current
- 已修复: task_id 改 EXP-hex16（gen_batch_id 是人工批次格式含 operator 参数）；exports 目录 root 属主导致 Permission denied
- 端到端验证: 342,511 条任务 8s DONE / 36.8MB / 下载 206 OK
