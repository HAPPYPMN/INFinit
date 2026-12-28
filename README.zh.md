# INFinit

[English](https://happypmn.github.io/INFinit/) · [简体中文](https://happypmn.github.io/INFinit/?lang=zh) · [日本語](https://happypmn.github.io/INFinit/?lang=ja) · [Español](https://happypmn.github.io/INFinit/?lang=es) · [Français](https://happypmn.github.io/INFinit/?lang=fr)

**大语言模型智能体能否运营与调配 AI 基础设施？**

[交互仿真](https://happypmn.github.io/INFinit/?lang=zh#sim) · [模型排行榜](https://happypmn.github.io/INFinit/?lang=zh#leaderboard) · [公开样题](https://happypmn.github.io/INFinit/?lang=zh#evaluate) · [复现方法](METHODS.md) · [English](README.md)

[![左侧主集群和右侧相邻集群共享网络与存储](docs/site-32.webp)](https://happypmn.github.io/INFinit/?lang=zh)

推理请求开始积压，应该增加 GPU 主机、调整流量分配，还是预留更多带宽？INFinit 研究智能体能否找出瓶颈，在保障训练作业按时完成的同时，避免不必要的资源开销。

本仓库提供 INFinit 使用的仿真环境 **AIFactoryEnv**，包括仿真内核、观测和干预接口、合成负载生成器以及三道公开样题。正式题库、评测轨迹与内部数据不公开。

## 一键运行

离线样题使用 Python 3.9 及以上版本的标准库，无需密钥或 GPU。使用扩展 SQL 接口时请用 Python 3.11。

```sh
git clone https://github.com/HAPPYPMN/INFinit.git
cd INFinit
python3 factory.py --case all
```

这会依次跑三道样题的参考策略，输出提交值、参考值、是否通过、试查记录和物理轨迹摘要。运行 `python3 factory.py --serve` 可打开本地交互页面。默认地址为 http://127.0.0.1:8765/ 。

- **容量规划** 在五种主机规模中，找出按时完成的推理请求数达到合规方案上限 98% 的最小规模。供电不能越限，相邻集群按时完成的请求数至少保留原来的 99%，按时完成的训练作业数不能下降。
- **请求核对** 根据有发布延迟的 30 秒报表，核算前 120 秒内 主集群按时完成的请求数。裁判会查原始事件独立核对。
- **保底调整** 主集群固定为 32 台，相邻集群固定为 24 台。第 150 秒调整推理保底，持续 270 秒。主集群按时完成的请求数至少增加 5%，相邻集群不能少完成请求，原来能按时完成的训练作业不能延误，供电也不能越限。

## 模型排行榜

六款模型评测同一套 32 组工单，覆盖八类业务。每组用三个种子生成不同负载，每次有两个或四个平行现场。每款模型共评测 96 个工况、216 个现场，合计 1,296 场会话。

| 排名 | 模型 | 客户端 | 成对通过率 · 95% 区间 | 单场通过率 | 三次全过率 |
|---:|:---|:---|---:|---:|---:|
| 1 | GPT-6.3-Astra | Codex | 41.7% [30.2, 53.1] | 65.1% | 21.9% |
| 2 | DeepSeek V4.1 Flash | Claude Code | 11.5% [4.2, 18.8] | 28.1% | 6.2% |
| 3 | GLM 5.4 | Claude Code | 8.3% [2.1, 15.6] | 25.5% | 6.2% |
| 4 | DeepSeek Flash Economy | Claude Code | 7.3% [1.0, 13.5] | 21.1% | 6.2% |
| 4 | Seed 2.1 Turbo | Claude Code | 7.3% [1.0, 13.5] | 14.3% | 6.2% |
| 6 | Seed 2.1 Pro | Claude Code | 6.2% [0.0, 12.5] | 15.9% | 6.2% |
| 对照 | 公开表查表规则 | — | 38.5% [25.0, 52.1] | 66.1% | 31.2% |

**成对通过率**要求同一工单、同一种子下的全部现场都通过。**单场通过率**先在各题组内算平均，再对 32 组等权平均。**三次全过率**要求同一组工单在三个种子下全部成对通过。榜单按成对通过率的点估计排序，同分并列。

Astra 在同一套现场上使用 Codex 追加评测，其余五款模型使用 Claude Code。成绩同时反映模型与客户端的能力。查表规则作为固定策略单列，不参与排名。公开样题与正式评测相互独立。

[切换指标](https://happypmn.github.io/INFinit/?lang=zh#leaderboard) · [评分及区间说明](METHODS.md#leaderboard) · [汇总数据](docs/leaderboard.json)

## 接入模型

```sh
python3 factory.py --serve --api
```

在终端按提示输入支持函数调用的 Chat Completions 接口根地址、模型名和密钥。根地址需要包含版本路径。密钥在终端隐藏输入，网页不会索取密钥。确认运行后才调用所选服务。每题默认最多请求 10 次，可能产生费用。设置 `--turns` 可调整上限。请求失败或未交卷时不计成绩。

也可在宿主进程环境中配置 `OPENAI_MODEL`、`OPENAI_API_KEY` 和 `OPENAI_BASE_URL`。默认根地址为 `https://api.openai.com/v1`。使用其他服务时，请先指定与密钥匹配的地址。要直接发起单次样题评测，可运行 `python3 factory.py --api --case sizing`。使用 `audit` 或 `control` 可切换另外两道样题。

[集群仿真](https://happypmn.github.io/INFinit/?lang=zh#sim)展示 Python 对合成负载的 180 组回放，浏览时不调用模型。先固定基线，再调整主机数、峰值请求量、网络或存储带宽。拖动曲线可以对比同一时间窗口。请求交付图中的虚线表示基线按时完成速率，下方的差值按完整十分钟计算。

左侧主集群承接高峰流量，每柜 8 台主机。右侧相邻集群固定为 24 台，两个集群共享网络和存储。机柜图展示装机规模。展开回放中的“主机分配与在途请求”，可查看每 30 秒末实际在服的主机数。配置参数 `--peak` 是每批的模拟请求数，每秒有 8 批。默认 11 对应峰值每秒 88 个请求。完整运行过程可用 `python3 factory.py --simulate` 查看。使用 `python3 factory.py --verify` 校验版本文件。

可选热模型的[第三方许可](aifactory_env/backends/LICENSE)随源码保留。该模块需另装 NumPy，样题默认关闭。此版本没有为其他代码或数据授予额外许可。
