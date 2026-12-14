# AI Rage Monitor · 开发交接

AI Rage Monitor 在本机分析中文 AI 对话，找出反复纠正、质疑和要求返工的轮次。基础分析不需要模型或 API Key。这个文件面向公开协作者；功能、安装和使用说明以仓库文档为准。

## 从哪里开始

- [README](README.md)：功能、架构与隐私边界。
- [使用指南](docs/guide.md)：支持的数据来源、样例试跑、桌面端、Docker、MCP 和 Magpie 接入。
- [计分方法](docs/method.md)：权重、指数公式、样本门槛和误报边界。
- [设计规范](design.md)和 [HTML 样稿](mockups/)：改动报告页或桌面小组件前先对照。样稿数字不是验收结果。

## 代码地图

| 模块 | 入口 |
| --- | --- |
| 日志解析、上下文关联、评分 | [pipeline.py](src/rage/pipeline.py)、[feedback.py](src/rage/feedback.py)、[lexicon.py](src/rage/lexicon.py) |
| SQLite 与统计 | [store.py](src/rage/store.py)、[aggregate.py](src/rage/aggregate.py) |
| 本地服务与报告 | [server.py](src/rage/server.py)、[web/](src/rage/web/) |
| MCP | [mcp_server.py](src/rage/mcp_server.py) |
| 原生壳与 Magpie 适配 | [macOS](apps/macos/)、[Windows](apps/windows/)、[Magpie](magpie-plugin/) |

## 改动时保留的行为

- 只给用户消息打分。系统提示、工具结果、普通修改请求和针对第三方的吐槽不应自动计成事件。用同一组输入比较修改前后，说明哪些判定变了、为什么。
- 模型榜优先归因给上一轮回复的模型。个人指数只比较相同来源的历史区间，持平不算超过；样本不足时保留相应提示。
- 整活版、简洁版和小组件共用分析结果。切换外观不应触发重算。重算只处理库里已有的消息，不等于重扫来源。
- Magpie 侧栏从本地快照读取。报告改动要同步两套离线页面；不要提交运行时生成的快照。

## 开发和验收

使用 [仓库测试样例](tests/fixtures/) 和隔离数据库。不需要打开个人日志即可验证解析、计分和展示。修改后按 [开发与测试指南](docs/guide.md#开发与测试)运行相关测试：

```bash
python3 -m compileall -q src tests
PYTHONPATH=src python3 -m unittest discover -s tests -v
(cd magpie-plugin && npm test)
```

- 改评分或导入：检查普通请求、工具回执、重复导入和针对 AI 的真实纠错信号；报告候选版本和实测结果。
- 改界面：检查两种风格的明暗、小屏布局和筛选。涉及桌面壳或 Magpie 侧栏的交互，单独记录实际宿主是否验证。
- 展示样例报告时别点「立即扫描」：普通扫描会寻找已适配的本机日志。公开截图和复现材料用合成数据，不要把屏幕打码当成材料脱敏。

## 公开提交前

本机 SQLite 会保存对话文本。不要提交真实对话、个人统计或来源分布、机器路径、备份地址、运行时文件或凭据。问题报告附版本、系统、脱敏复现步骤和预期结果即可；未实测的平台直接写明。
