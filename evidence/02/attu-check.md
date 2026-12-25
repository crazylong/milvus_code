# Attu v3.0.0 可达性与截图前置实测（2026-12-23）

GET http://127.0.0.1:3034/
HTTP/1.1 401
content-type: application/json
{"error":"Authentication required"}

结论：Attu 服务在宿主 3034 端口可达，但返回 401 Authentication required。
本系列遵守 needs §12 不记录/不泄露任何凭据，因此未抓取 Attu 控制台截图；
02 篇架构图采用自绘 SVG（`blogs/assets/02-compose-architecture.svg`），
Attu 新特性界面实测状态保留在 needs §11 #13，截图前需人工登录并脱敏。
