# cranecloud-node-watch
CraneCloud 节点(vless+ws 老王)+ 哪吒(nezhav2) 监控腿。GA Actions + cron-job.org 外部定时，无变化静默。
- 集群调度恢复 pod 起来 → 验证 vless WS + 推 TG
- 掉线(running→failed) → 告警
- 状态落 state.json，提交回仓库去重
