# AIFactoryEnv 公开版

[进入交互主页](https://happypmn.github.io/AIFactoryEnv-Open/) · [复现方法](METHODS.md)

这套环境模拟两座共享网络与存储的计算站点。两站同时承担推理请求和有截止期的训练作业。你可以改变主站的规模、峰值流量、共享网络和后端存储带宽，观察按期交付、训练作业、积压和能耗如何变化。

公开版包含仿真内核、观测和干预接口、合成负载生成器及三道教学样题。完整题库、非公开轨迹、答卷和内部评测记录均未附带。这里的成绩只说明公开样题表现。

## 一键运行

离线样题使用 Python 3.9 及以上版本的标准库，无需密钥或 GPU。使用扩展 SQL 接口时请用 Python 3.11。

```sh
git clone https://github.com/HAPPYPMN/AIFactoryEnv-Open.git
cd AIFactoryEnv-Open
python3 factory.py --case all
```

这会依次跑三道样题的参考策略，输出提交值、参考值、是否通过、试查记录和物理轨迹摘要。运行 `python3 factory.py --serve` 可打开本地交互页面。默认地址为 http://127.0.0.1:8765/ 。

- **容量规划** 在五种主机规模中，找出交付量达到安全方案上限 98% 的最小规模。供电不能越限，B 站至少保住原交付量的 99%，按时完成的训练作业数不能下降。
- **交付核对** 根据有发布延迟的 30 秒报表，核算前 120 秒内 A 站结算成功的请求份数。裁判会查原始事件独立核对。
- **保底调整** 固定 A 站 32 台、B 站 24 台。第 150 秒调整推理保底，持续 270 秒。A 站交付至少增加 5%，同时保护对站、每项原本按时完成的训练作业和供电安全。

## 接入模型

```sh
python3 factory.py --serve --api
```

在终端按提示输入支持函数调用的 Chat Completions 接口根地址、模型名和密钥。根地址需要包含版本路径。密钥在终端隐藏输入，网页不会索取密钥。确认运行后才调用所选服务。每题默认最多请求 10 次，可能产生费用。设置 `--turns` 可调整上限。请求失败或未交卷时不计成绩。

也可在宿主进程环境中配置 `OPENAI_MODEL`、`OPENAI_API_KEY` 和 `OPENAI_BASE_URL`。默认根地址为 `https://api.openai.com/v1`。使用其他服务时，请先指定与密钥匹配的地址。要直接发起单次样题测评，可运行 `python3 factory.py --api --case sizing`。使用 `audit` 或 `control` 可切换另外两道样题。

静态主页展示 Python 实际运行的 180 组结果，浏览时不调用模型。每个节点的亮条表示该站在服主机总数，机柜内的位置仅为示意。配置参数 `--peak` 是每批的份数，每秒有 8 批。默认 11 对应峰值每秒 88 份。完整运行过程可用 `python3 factory.py --simulate` 查看。使用 `python3 factory.py --verify` 校验版本文件。

可选热模型的[第三方许可](aifactory_env/backends/LICENSE)随源码保留。该模块需另装 NumPy，样题默认关闭。此版本没有为其他代码或数据授予额外许可。
