# 写前选址

先找维护入口和调用关系，再核对同级实例、框架保留位置、受保护清单和用户未提交改动。存在同名文件只表示需要比对职责。路径规则与框架冲突时说明两条依据，先保留现场。

用 `place --root ROOT --purpose ROLE --name NAME` 预览。NAME 仅文件名。多包工程补 `--module packages/api`，先确认包归属。没有合适实例时可用下表。

| ROLE | 同一任务中的选择 |
|---|---|
| summary | 简短说明直接回复，长期决策更新现有设计或 ADR |
| handoff | 项目根 HANDOFF.md，复用已有交接，handoff 和 summary 可省略 --name |
| temp | 一次性 probe.py 或 response.png，传 --task timeout，放 .tmp/timeout/ |
| tool | 复用诊断程序先查 tools/、scripts/、script/ |
| test | 回归用例先查 tests/、test/、__tests__/ 或框架约定的就近测试 |
| source | 沿包结构、导入别名和已有源码目录 |
| entry | 现有入口、配置或锁文件留在框架要求的位置 |
| doc、asset | 发布指南和说明截图，复用文档及资源目录，核对相对链接 |
| log、cache | logs/ 与 .cache/，含原始证据时改按持久数据处理 |
| evidence | 明确 --task RUN_ID 与项目保留约定后使用 runs/ 下独立目录 |

脚本只给候选。选址结果的 `basis` 标识同名文件（existing）、配置（configured）、目录先例（directory）、允许范围（only_in）或空目录默认值（empty）。已有内容却缺少位置依据时返回 `kind=ambiguous` 和 `basis=fallback`，即使只有一个模板候选也不提供写前快照。先查实际入口，确认后对真实路径用 `snapshot --new`。

若已知根级 debug.py 被部署使用，保留并查调用方。文件已有用途时不要用新任务覆盖它。调试工具转长期使用前查重复、补调用说明、复核测试与版本管理。

例如，顶层 tests/ 只放集成测试时，Go 单测应跟随包内已有测试。双语站点的源页和发布副本可能同名，先查发布规则。若 `place` 返回 ambiguous，先比较 existing 的同名文件或 candidates 的候选路径。确认归属前不按列表顺序选第一项。自定义目录不在候选集时，直接对真实路径用 `snapshot --new`。
