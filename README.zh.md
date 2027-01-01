# INFinit

[English](https://happypmn.github.io/INFinit/) · [简体中文](https://happypmn.github.io/INFinit/?lang=zh) · [日本語](https://happypmn.github.io/INFinit/?lang=ja) · [Español](https://happypmn.github.io/INFinit/?lang=es) · [Français](https://happypmn.github.io/INFinit/?lang=fr)

**大语言模型智能体能否管理 AI 基础设施？**<br>
面向 AI 基础设施管理的闭环控制仿真环境与评测基准

[交互仿真](https://happypmn.github.io/INFinit/?lang=zh#sim) · [智能体排行榜](https://happypmn.github.io/INFinit/?lang=zh#leaderboard) · [公开样题](https://happypmn.github.io/INFinit/?lang=zh#evaluate) · [仿真与评分](METHODS.md) · [复算排行榜](paper/README.md) · [English](README.md)

[![左侧主集群和右侧相邻集群共享网络与存储](docs/site-32.webp)](https://happypmn.github.io/INFinit/?lang=zh)

推理请求开始积压，应该调整路由，还是额外分配共享带宽？这取决于性能瓶颈在哪里。即使选对了干预类型，时机、持续时间与规模也会影响训练检查点能否按时写入。

INFinit 给智能体相同的任务说明和初始摘要，但各个平行世界的瓶颈可能不同。在每个世界里，裁判从同一初始状态分别重放智能体的操作和无干预基线，比较工作负载性能与实际资源用量。两次重放中，内置控制器都照常运行。

本仓库提供仿真器、监控接口、控制接口、合成负载生成器和三道公开样题。正式评测的任务说明与逐次运行轨迹暂不公开。

## 一键运行

离线样题使用 Python 3.9 及以上版本的标准库，无需密钥或 GPU。使用扩展 SQL 接口时请用 Python 3.11。

```sh
git clone https://github.com/HAPPYPMN/INFinit.git
cd INFinit
python3 factory.py --case all
```

这会依次跑三道样题的参考策略，输出提交值、参考值、是否通过、试查记录和物理轨迹摘要。运行 `python3 factory.py --serve` 可打开本地交互页面。默认地址为 http://127.0.0.1:8765/ 。

- **容量规划** 在五种主机规模中，找出按时完成的推理请求数达到合规方案上限 98% 的最小规模。供电不能越限，相邻集群按时完成的请求数至少保留原来的 99%，按时完成的训练作业数不能下降。
- **请求核对** 根据有发布延迟的 30 秒报表，核算前 120 秒内主集群按时完成的请求数。裁判会查原始事件独立核对。
- **保底调整** 主集群固定为 32 台，相邻集群固定为 24 台。第 150 秒调整推理保底，持续 270 秒。主集群按时完成的请求数至少增加 5%，相邻集群不能少完成请求，原来能按时完成的训练作业不能延误，供电也不能越限。

## 闭环评测结果

运行 `python3 paper/reproduce.py` 可从匿名题组统计复算九个智能体的结果。加上 `--json` 可查看置信区间、三种负载下的一致性与资源消耗。论文主表包含八个智能体，官网另列 Coze 2.2 Turbo。

8 个业务领域共 32 个任务组。每个任务组采用 3 个负载种子，形成 96 个场景。每个场景有 2 或 4 个平行世界，共 216 个世界。9 个智能体各在每个世界中运行一次，全部 1,944 次评测运行均经独立重放核验。

| 排名 | 模型 | 智能体执行框架 | 场景成功率 · 95% 置信区间 | 单世界成功率 | 跨种子一致性 |
|---:|:---|:---|---:|---:|---:|
| 1 | GPT-6.3-Astra | Codex | 41.7% [30.2, 53.1] | 65.1% | 21.9% |
| 2 | GPT-6.2-Sol | Codex | 16.7% [8.3, 25.0] | 43.0% | 9.4% |
| 3 | Kimi K3.1 Pro | Claude Code | 15.6% [8.3, 22.9] | 26.8% | 6.2% |
| 4 | DeepSeek V4.1-1214 | Claude Code | 11.5% [4.2, 18.8] | 28.1% | 6.2% |
| 5 | Coze 2.2 Turbo | Claude Code | 9.4% [3.1, 15.6] | 23.2% | 6.2% |
| 6 | GLM 5.4 | Claude Code | 8.3% [2.1, 15.6] | 25.5% | 6.2% |
| 7 | DeepSeek V4.1-1017 | Claude Code | 7.3% [1.0, 13.5] | 21.1% | 6.2% |
| 7 | Qwen4-35B-A3B | Claude Code | 7.3% [1.0, 13.5] | 21.9% | 6.2% |
| 9 | Doubao Seed 2.1 Pro | Claude Code | 6.2% [0.0, 12.5] | 15.9% | 6.2% |
| — | 无观测策略最高分（7 种） | — | 0.0% | 28.1% | 0.0% |

**场景成功率**要求同一场景中的所有平行世界都成功。**单世界成功率**先在各场景内计算成功的世界占比，再对 96 个场景取平均。**跨种子一致性**则统计 32 个任务组中，在 3 个负载种子下所有世界都成功的任务组占比。榜单按场景成功率排序，同分并列。7 种无观测策略均不查询监控数据。

GPT-6.3-Astra 与 Codex 组合的单世界诊断准确率为 93.8%，场景诊断准确率为 89.6%（86/96），场景成功率为 41.7%（40/96）。GPT-6.2-Sol 和 Kimi K3.1 Pro 的单世界成功率相差 16.2 个百分点，但成功的场景数仅相差 1 个（16 比 15）。这些结果同时反映模型和智能体执行框架的表现。Qwen4 采用本地长上下文部署。

[切换指标](https://happypmn.github.io/INFinit/?lang=zh#leaderboard) · [评分及区间说明](METHODS.md#leaderboard) · [汇总数据](docs/leaderboard.json)

## 接入模型

```sh
python3 factory.py --serve --api
```

在终端按提示输入支持函数调用的 Chat Completions 接口根地址、模型名和密钥。根地址需要包含版本路径。密钥在终端隐藏输入，网页不会索取密钥。确认运行后才调用所选服务。每题默认最多请求 10 次，可能产生费用。设置 `--turns` 可调整上限。请求失败或未交卷时不计成绩。

也可在宿主进程环境中配置 `OPENAI_MODEL`、`OPENAI_API_KEY` 和 `OPENAI_BASE_URL`。默认根地址为 `https://api.openai.com/v1`。使用其他服务时，请先指定与密钥匹配的地址。要直接发起单次样题评测，可运行 `python3 factory.py --api --case sizing`。使用 `audit` 或 `control` 可切换另外两道样题。

[集群仿真](https://happypmn.github.io/INFinit/?lang=zh#sim)展示 Python 对合成负载的 180 种配置的重放结果，浏览时不调用模型。先固定基线，再调整主机数、峰值请求量、网络或存储带宽。拖动曲线可以对比同一统计窗口。请求交付图中的虚线表示基线按时完成速率，下方的差值按完整十分钟计算。

左侧主集群承接高峰流量，每柜 8 台主机。右侧相邻集群固定为 24 台，两个集群共享网络和存储。机柜图展示装机规模。展开“主机分配与请求积压”，可查看每 30 秒末实际在服的主机数。配置参数 `--peak` 是每批的模拟请求数，每秒有 8 批。默认 11 对应峰值每秒 88 个请求。完整运行过程可用 `python3 factory.py --simulate` 查看。使用 `python3 factory.py --verify` 校验版本文件。

可选热模型的[第三方许可](aifactory_env/backends/LICENSE)随源码保留。该模块需另装 NumPy，样题默认关闭。此版本没有为其他代码或数据授予额外许可。
