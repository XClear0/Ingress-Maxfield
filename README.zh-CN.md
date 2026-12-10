# Ingress Maxfield

[English](README.md) | [简体中文](README.zh-CN.md)

一个以**最高 AP 与真正可执行**为目标的
[Ingress](https://ingress.com/) 多重与连线排程生成器。

![Maxfield 连线方案示例](example/link_map.png)

[查看生成的逐步行动动画](example/plan_movie.gif)。

## Maxfield 能做什么

输入 Portal 列表和参与 Agent 数量后，Maxfield 会生成一套完整行动方案：

- 多重几何结构与有向 Link；
- Portal 归属和 Key 准备清单；
- 符合项目所实现 Ingress 规则的出链顺序；
- 每位 Agent 的移动和出链任务；
- Portal 地图、最终连线图和逐步行动图；
- 可选的机器可读 CSV 输出。

方案按以下优先级选择：

1. 新建 Field 数和总 AP 最高；
2. 启用 `--prefer_key_portal` 时，尽量增加指定 Portal 的 Key 用量；
3. 单 Agent 时步行距离最短，多 Agent 时实际完工时间最早。

场型生成包含随机搜索。因此重复运行可能得到 AP 相同、但几何结构或路线不同的方案。

## 主要特性

- **最高 AP 场型搜索**：结合有界束搜索、并行独立盆地跳跃 restart，以及使用
  独立随机种子的场型候选。
- **数学 AP 上限**：输出当前 AP、安全的平面图理论上界，以及仍可能存在的最大
  AP 差距。
- **可选指定 Key 偏好**：同 AP 的可执行候选中优先增加指定 Portal 的 Key 用量，
  同时满足出链上限与场内出链规则。
- **根 Anchor 试建**：选定场树前提前暴露不可反转 Jet Link 的方向约束。
- **实现项目采用的场内出链规则**：严格短于 2,000 米的出链可在所属 Control Field
  建成后执行；更长的 Link 仍保留先于成场的依赖。
- **可执行性验证**：按最终顺序重放整套操作，检查活动场状态与依赖关系。
- **多 Agent 完工时间优化**：只在最高 AP 候选中选择实际完工最早的排程。
- **中国大陆地图对齐**：高德底图使用独立 GCJ-02 显示坐标层，不修改规划使用的
  WGS-84 原始坐标。

## 使用 Docker 快速开始

Docker 是运行当前依赖组合最稳定、最容易复现的方式。Docker 使用
`constraints.txt` 固定 Python 包版本，`pyproject.toml` 则保留普通安装所需的
兼容版本范围。

```bash
git clone https://github.com/XClear0/maxfield.git
cd maxfield
docker build -t maxfield .
```

Linux 或 macOS：

```bash
docker run --rm \
  -v "$PWD:/workspace" \
  maxfield /workspace/example/example_portals.txt \
  --num_agents 3 \
  --output_csv \
  --verbose
```

PowerShell：

```powershell
docker run --rm `
  -v "${PWD}:/workspace" `
  maxfield /workspace/example/example_portals.txt `
  --num_agents 3 `
  --output_csv `
  --verbose
```

结果会写入容器的 `/workspace/output/example_portals/`，通过以上挂载对应本地的
`output/example_portals/` 目录。

镜像中保存的是构建时的代码副本。拉取或修改 Maxfield 后，需要重新构建镜像再运行：

```bash
docker build -t maxfield .
```

使用自己的 Portal 文件时，应将文件放在被挂载的目录内，并保证容器路径中的文件名
完全一致。例如，仓库根目录存在 `maxfield-portals.txt` 时：

```powershell
Test-Path .\maxfield-portals.txt

docker run --rm `
  -v "${PWD}:/workspace" `
  maxfield /workspace/maxfield-portals.txt `
  --num_agents 1 `
  --output_csv `
  --verbose
```

`Test-Path` 必须输出 `True`。宿主机上位于挂载目录之外的文件无法被容器访问。

## 本地安装

项目要求 Python 3.9 或更高版本。建议在独立虚拟环境中使用 Python 3.12，这与
Docker 镜像保持一致。生成逐步 GIF 还需要安装
[`gifsicle`](https://www.lcdf.org/gifsicle/) 可执行程序。

创建虚拟环境：

```bash
python -m venv .venv
```

Linux 或 macOS：

```bash
source .venv/bin/activate
python -m pip install --upgrade pip
python -m pip install .
```

Windows PowerShell：

```powershell
.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install .
```

安装后检查命令是否可用：

```bash
maxfield-plan --help
```

如果尚未安装 `gifsicle`，可使用 `--skip_step_plots` 跳过
`plan_movie.gif`，或先安装该程序。

## 基本用法

```bash
maxfield-plan PORTALS_FILE [选项]
```

示例：

```bash
maxfield-plan example/example_portals.txt \
  --num_agents 3 \
  --outdir output \
  --output_csv \
  --verbose
```

请运行 `maxfield-plan --help` 查看以当前代码为准的完整参数列表。

### 重要参数

| 参数 | 默认值 | 作用 |
| --- | ---: | --- |
| `-n`, `--num_agents` | `1` | 参与行动的 Agent 数量。 |
| `--prefer_key_portal ID` | 关闭 | 在同 AP 的可执行候选中，优先消耗指定数字 ID 的 Portal Key。 |
| `--num_field_iterations` | 自动 | 根据内部 Portal 数量和有效工作进程选择候选数；最终高质量搜索可显式增大。 |
| `-c`, `--num_cpus` | 自动 | 用于独立随机场型候选和盆地跳跃 restart 的进程数；根据 CPU 亲和性和可用/cgroup 内存选择，小于 `1` 时强制使用全部可见 CPU。 |
| `--splitter_beam_width` | 自动 | 小输入使用宽束搜索，中等输入收窄，大量内部 Portal 时使用随机分割。 |
| `--route_candidate_plans` | 自动 | 单 Agent 为 `1`；多 Agent 时按输入规模限制实际路由候选数。 |
| `--max_field_attempts` | 自动 | 每个场型候选的重试预算，避免不可行场树长期占用一个工作进程。 |
| `--topology_search_runtime` | 自动 | 密集既有 Link 的 AP 拓扑搜索秒数；自动值为 `2` 至 `1650` 秒，`0` 表示只做正收益贪心翻转。 |
| `--max_route_solutions` | `1000` | 路由搜索的大致总解数量预算。 |
| `--max_route_runtime` | `60` | 路由搜索的大致总时间预算，单位为秒。 |
| `-o`, `--outdir` | `/workspace/output/<规划名>/` | 规划名为输入文件名去掉最后一个扩展名。显式指定时，按完整目录原样使用。 |
| `--skip_plots` | 关闭 | 跳过全部地图与动画输出。 |
| `--skip_step_plots` | 自动 | 显式保留静态地图并跳过帧与 GIF；过大的 GIF 默认会自动跳过。 |
| `--step_plots` | 关闭 | 即使自动内存保护建议跳过，仍强制生成帧与 GIF。 |
| `-r`, `--res_colors` | 关闭 | 使用 Resistance 配色；默认使用 Enlightened 配色。 |
| `--output_csv` | 关闭 | 在文本文件之外，为支持的结果生成 CSV。 |
| `-v`, `--verbose` | 关闭 | 输出进度和耗时信息。 |

### 优先消耗指定 Portal 的 Key

例如已有较多 Portal `#12` 的 Key，可以运行

```powershell
docker run --rm `
  -v "${PWD}:/workspace" `
  maxfield /workspace/input/shu.txt `
  --prefer_key_portal 12 `
  --output_csv
```

ID 从 `0` 开始，与地图和 Key 清单中的编号一致。`A → #12` 消耗一把 `#12` 的
Key，因此该选项会在合法方向中增加连向它的新 Link，并在同 AP 的可执行候选中优先
选择用量更多的方案，最后再比较路线。既有 Link 的方向固定，也不计入新增 Key 用量。

该偏好适用于搜索到的候选，不保证全局最大 Key 用量。库存数量仍用于生成备 Key
清单，不构成使用上限。运行结束会输出实际用量，`key_preparation.txt` 也会注明该
偏好。启用后，达到 AP 理论上限仍会继续比较配置预算内的候选，以寻找更多指定 Key
的用法。Docker 用户需重新构建镜像以使用新增参数。

### 自动运行时调参

省略搜索参数时，Maxfield 会针对每份输入重新计算默认值：

- 根据 Portal 总数和凸包大小计算内部 Portal 数量，用于选择递归分割束宽和独立
  候选数量。
- Docker 内会遵守 CPU 亲和性；自动并行进程数同时受可见 CPU 和预估单进程内存
  限制。
- 候选数量使用有限的并行“批次”计算，因此 16 核机器会比 4 核机器搜索更多候选，
  但不会简单地把预计墙钟时间扩大四倍。
- 每个候选还具有随输入规模调整的重试/工作量预算；多进程结果按完成顺序接收，
  因此一个较慢的早期任务不会再遮挡其他进程已经完成的进度。
- 密集既有 Link 方案按照 Portal 数量分配墙钟拓扑预算：极小输入为 2 秒，随后
  逐级增加，超过 110 个 Portal 时为 1650 秒。最大档为路由和输出预留 150 秒，
  使默认目标保持在 30 分钟内。
- 在预算内，续规划器会测量本机实际搜索速度，自适应调整下一轮深度，使用多个
  确定性随机种子，并反复从已存档的高分前沿继续搜索。因此更快的 CPU 会在相同
  截止时间内检查更多邻域。
- `--verbose` 模式会以约 10% 的粒度报告场型生成进度。
- 路由完成后，根据实际排程估算动画帧数和 GIF 工作内存；自动跳过不安全的 GIF
  时仍会生成静态 Portal 与 Link 地图。

任何显式参数都会覆盖自动值。例如，下面的命令强制扩大搜索并生成 GIF：

```bash
maxfield-plan portals.txt \
  --num_field_iterations 500 \
  --num_cpus 0 \
  --splitter_beam_width 4 \
  --step_plots
```

## Portal 文件格式

输入是 UTF-8 文本文件，每行一个 Portal，各字段使用分号分隔：

```text
Portal 名称; Intel URL; 可选的现有 Key 数量; 可选的 SBUL
```

示例：

```text
Portal Alpha; https://intel.ingress.com/intel?ll=39.900000,116.390000&z=18&pll=39.900000,116.390000
Portal Bravo; https://intel.ingress.com/intel?ll=39.910000,116.400000&z=18&pll=39.910000,116.400000; 3
Portal Charlie; https://intel.ingress.com/intel?ll=39.920000,116.410000&z=18&pll=39.920000,116.410000; SBUL; 5
```

规则：

- Intel URL 必须在 `pll=纬度,经度` 中包含 Portal 坐标。
- Key 数量和 `SBUL` 都是可选项，二者顺序不限。
- `SBUL` 表示该 Portal 已完整部署两颗 SoftBank Ultra Link；Maxfield 会将其
  模拟出链上限从 8 提升到 24。
- 空行和以 `#` 开头的行会被忽略；行内 `#` 之后的内容视为注释。
- Portal 名称不能包含 `;` 或 `#`。
- 坐标重复的 Portal 会被跳过。

### 基于 Intel 现有 Link 继续规划

需要保留的己方 Link 可以写在同一文件的任意位置（端点 Portal 行之前或之后均可）：

```text
EXISTING_LINK; 0; 1
```

这表示有向 Link `Portal 0 → Portal 1`。Portal ID 从 0 开始，按照文件中有效
Portal 行的顺序分配，并与地图和结果文件中显示的 `#` 编号一致。注释、空行和
`EXISTING_LINK` 行不占用编号；因坐标重复而跳过的 Portal 也不会获得编号。两个
端点 ID 都必须存在于本次规划的 Portal 列表中，否则 Maxfield 会提示所在行和
有效 ID 范围。现有 Link 会作为当前 Intel 状态参与计算：

- 方向固定、不可反转，并占用起点 Portal 的出链容量；
- 如果 Portal 的既有出链已超过当前容量，仍可继续规划，但不能再由它建立新 Link；
- 新方案可以把它复用为 Field 边，但不会重复建立或穿过它；
- 不再需要相应 Key、Link 动作、行走步骤或 Link AP；
- 完全由现有 Link 构成的三角 Field 从行动开始时即为激活状态，其内部出链必须
  遵守 2,000 米规则；
- 现有 Field 以及现有 Link 端点的占领/部署 AP 不会计入新增 AP；
- 静态图和动画使用灰色虚线显示现有 Link。

如果这些 Link 已经组成密集的闭合网格，Maxfield 会识别出传统堆叠场树不再适合
表示当前 Intel 状态，并直接使用 AP 优先的受约束续规划器：保留现有图，先完成
最大平面 Link 图并通过正收益翻转到达局部最优，再在截止时间内进行多随机种子
盆地跳跃；搜索允许经过中性或暂时降低 Field 的中间拓扑，以尝试到达更高 Field
方案，并在自适应轮次间保留、复用高分前沿。每个候选拓扑仍必须能排出“每条
Link 最多生成两个 Field”的顺序。精确优化出链方向
后，带可行性前瞻的调度器会集中同一 Portal 的操作，并在其他可执行 Link 中选择
最近起点。最后按完整顺序重放依赖、成场数和 2,000 米场内出链规则。对于稀疏
既有 Link，程序仍会将这个可执行基线与有界堆叠场候选比较，并保留 AP 更高的方案。

该指令只适用于行动期间需要保留的己方 Link。两个端点都必须在 Portal 列表中，
并会作为候选 Portal 参与规划；外部端点会被明确拒绝。应加入所有位于列表端点
之间、可能限制或穿过规划区域的保留 Link；Maxfield 无法校验输入中未提供的
Intel 状态。

完整的续接规划示例见
[`example/example_existing_links.txt`](example/example_existing_links.txt)。

完整输入示例见 [`example/example_portals.txt`](example/example_portals.txt)。

可以使用 [Maxfield Portal Exporter](https://github.com/XClear0/Maxfield-Portal-Exporter)
直接从 IITC Draw Tools 或 Portal Bookmarks 生成该文件，并可加入 C.O.R.E.
Inventory 中的 Key 数量。

## 地图底图与中国大陆坐标

Maxfield 支持无底图、Google Maps 和高德地图：

| 提供器 | 所需参数 | 显示坐标 |
| --- | --- | --- |
| `none` | `--map_provider none` | 原始 WGS-84 坐标。 |
| `google` | `--map_provider google --google_api_key KEY` | 原始 WGS-84 坐标；可选 `--google_api_secret`。 |
| `amap` | `--map_provider amap --amap_api_key KEY` | 在显示层将 WGS-84 转换为 GCJ-02。 |
| `auto` | 默认值 | 有高德 Key 时优先高德，其次 Google，否则不使用底图。 |

中国大陆 Portal 建议使用高德地图的 **Web 服务 API Key**：

```bash
maxfield-plan portals.txt \
  --map_provider amap \
  --amap_api_key YOUR_AMAP_KEY \
  --outdir output
```

Linux 或 macOS 中使用 Docker 与高德地图：

```bash
export AMAP_API_KEY="your-web-service-key"

docker run --rm \
  -v "$PWD:/workspace" \
  maxfield /workspace/maxfield-portals.txt \
  --num_agents 1 \
  --map_provider amap \
  --amap_api_key "$AMAP_API_KEY" \
  --output_csv \
  --verbose
```

PowerShell 中使用 Docker 与高德地图：

```powershell
$env:AMAP_API_KEY = "your-web-service-key"

docker run --rm `
  -v "${PWD}:/workspace" `
  maxfield /workspace/maxfield-portals.txt `
  --num_agents 1 `
  --map_provider amap `
  --amap_api_key $env:AMAP_API_KEY `
  --output_csv `
  --verbose
```

不要把 API Key 提交到仓库，也不要将其写入 Portal 文件。

坐标转换只影响显示，不参与算法：

```text
WGS-84 Portal 原始坐标
├── 规划层：场型、距离、Link 合法性、路线
└── 显示层：WGS-84 → GCJ-02 → 高德像素投影 → 静态地图
```

Portal 标记、Link、Field 和动画帧均使用这套独立显示层。高德静态地图采用自己的
512 像素 Web Mercator 世界尺度，Google 风格地图使用 256 像素。区分服务商的
像素尺度，可避免覆盖层在高德静态图上向图心压缩。坐标转换和显示投影都不会改变
AP、Key、距离、Link 合法性或路线计算。

坐标转换或底图加载失败时，Maxfield 会取消底图，而不是继续输出错位地图。API
配置与配额信息请参考高德官方的
[坐标转换文档](https://lbs.amap.com/api/webservice/guide/api/convert)和
[静态地图文档](https://lbs.amap.com/api/webservice/guide/api/staticmaps/)。

### 地图与 Docker 故障排查

| 现象 | 检查方法 |
| --- | --- |
| `FileNotFoundError: /workspace/...` | 确认宿主机文件真实存在且位于挂载目录内；容器路径中的拼写、连字符和扩展名必须与实际文件完全一致。 |
| `Unable to load amap map` 或没有底图 | 使用高德 **Web 服务** Key，检查配额和网络，并通过 `--verbose` 查看信息。服务请求失败时 Maxfield 会按设计取消底图并继续运行。 |
| Portal 整体向同一方向偏移数百米 | Intel URL 应提供原始 WGS-84 Portal 坐标。不要预先转换为 GCJ-02，否则会重复叠加国内坐标偏移。 |
| Portal 向图像中心压缩 | 运行 `docker build -t maxfield .`，确保镜像包含当前的高德 512 像素投影修复。仅挂载仓库不会替换旧镜像内已经安装的包。 |
| Portal 与附近的高德 POI 标签有少量差异 | Portal 坐标来自 Intel URL，标签则来自高德独立的 POI 数据。应对比 Portal 的精确位置，而不是附近标签或建筑中心点。 |
| 场型生成长时间没有结束 | 重新构建镜像以包含有界候选搜索和带截止时间的密集网格续规划；使用 `--verbose` 查看选定预算和进度。密集既有 Link 方案可降低 `--topology_search_runtime`（或设为 `0` 仅做贪心），其他方案可降低 `--max_field_attempts`。 |

## 方案如何选择

1. 先载入需要保留的 Intel 现有 Link 并拒绝与其交叉的候选。密集闭合 Intel
   网格使用受约束的增量续规划：先用正收益边翻转达到局部 AP 极值，再通过允许
   暂时等收益或负收益翻转的独立盆地跳跃 restart 寻找更高 Field 拓扑；restart
   按配置的工作进程并行执行，同时保持既有 Link 与总 Link 数不变。其他输入也会
   将使用独立随机种子的外部/内部场型候选分发到同一进程池。
2. 有界束搜索和重试预算依据 Portal 度数、执行压力和子三角形平衡度保留较优分割；
   随机构造仍作为回退，Key 库存不参与优化。
3. 试建所有合法根 Anchor，在选定场树前评估固定 Jet Link 方向和出链压力。
4. 使用精确网络流求可反转 Link 的合法方向；可选的 Portal 偏好会增加其 Key
   用量并验证排程，Key 库存数量不参与方向选择。
5. 续规划排程使用可行性前瞻，在不改变 AP、Field 数和依赖的前提下降低合法
   Link 起点之间的行走距离。
6. 首先按 Field/AP 排名，其次比较可选的指定 Key 用量，再用步行距离做候选预筛。
7. 多 Agent 模式会在共享预算内，对保留的同 AP 方案进行实际路由，按
   最终完工时间选择。
8. 最后重放整套排程，验证依赖、成场结果和项目实现的场内出链规则。

### AP 理论上限与差距

设 Portal 数为 `N`、凸包 Portal 数为 `H`、现有 Link 数为 `E0`、现有 Field
数为 `F0`，程序使用以下必要上界：

```text
总 Link 上限       = 3N - H - 3
新 Link 上限       = min(3N - H - 3 - E0, 剩余总出链容量)
总三角形上限       = 3N - 8
新 Field 上限      = min(3N - 8 - F0, 2 * 新 Link 上限)
AP 理论上限        = 1750 * 新 Portal 数
                   + 313  * 新 Link 上限
                   + 1250 * 新 Field 上限
```

输出的 AP 差距为“理论上限减当前 AP”，代表当前方案距离真实最优值的
**最大可能差距**，不表示该理论上限必然可执行。
差距为 `0` 时可以证明已达到模型内最高 AP；差距非零时，真实最优值位于当前 AP
和理论上限之间。

该搜索是有界搜索，并非穷举；只有理论上限差距为 `0` 时才证明全局 AP 最优。
密集续规划可增加
`--topology_search_runtime`；其他方案可增加 `--num_field_iterations`、
`--max_field_attempts`、`--splitter_beam_width`、路由预算或路由候选数。这些设置
可能得到更好的结果，但也会增加运行时间。

## 输出文件

例如输入 `input/shu.txt` 时，默认输出到 `/workspace/output/shu/`，程序会自动
创建所需的父目录。可使用 `--outdir 路径` 指定其他完整目录。本地安装也使用相同
默认路径，可按需覆盖。

| 输出 | 内容 |
| --- | --- |
| `key_preparation.txt` / `.csv` | 每个 Portal 所需、现有和缺少的 Key。 |
| `agent_key_preparation.txt` / `.csv` | 每位 Agent 需要携带的 Key。 |
| `ownership_preparation.txt` | 行动前必须完整部署的 Portal。 |
| `agent_assignments.txt` / `.csv` | 全部 Agent 按时间排列的任务总表。 |
| `agent_N_assignment.txt` | Agent N 的出链任务。 |
| `drawtools.json` | 可导入 IITC Draw Tools 的新增规划 Link，始终生成。 |
| `portal_map.png` | 带编号的 Portal 地图。 |
| `link_map.png` | 最终 Link 和 Field。 |
| `frames/` | 每个行动步骤对应的一张图片。 |
| `plan_movie.gif` | 行动方案动画。 |

### 将规划导入 IITC Draw Tools

在 IITC 中打开 Draw Tools 插件的设置，选择导入 `drawtools.json` 文件，或将
完整 JSON 内容粘贴到导入窗口。每条新增 Link 对应一条折线，端点依次为起点和终点，
条目按最终 Link 顺序排列。Intel 上已有的 Link 不包含在导出中。

导出使用原始 WGS-84 经纬度，独立于高德地图的 GCJ-02 显示层。即使指定
`--skip_plots` 或未启用 `--output_csv`，也会生成该文件。Draw Tools 显示几何
连线，带编号的执行步骤请查看 `agent_assignments.txt` 或 `.csv`。

文件格式参照 [IITC-CE Draw Tools 导入器](https://github.com/IITC-CE/ingress-intel-total-conversion/blob/master/plugins/draw-tools.js)。

[`example/`](example/) 目录提供了完整输入样例和生成结果。

## 测试

```bash
python -m unittest discover -s tests -v
```

## 参与贡献

欢迎通过 [GitHub Issues](https://github.com/XClear0/maxfield/issues) 报告问题或提交
Pull Request。修改规划或路由行为时，请加入回归测试，以证明对应规则或优化目标
仍然成立。

## 致谢

Maxfield v4 是 Trey Wenger 基于 J. Peter Baker 原始构想和工作的 Python 3
重写版本。本分支继续优化算法和执行规则，重点关注最高 AP 和真正可执行的排程。

在分析和优化本分支时，还将以下项目作为算法比较与研究参考：

- [Konano/Ingress-Field-Design](https://github.com/Konano/Ingress-Field-Design)：
  参考其 BAF、HCF 和多重策略实现，以及面向实际行动的场型设计思路。
- [Nuullll/multi-field](https://github.com/Nuullll/multi-field)：参考其完美多重
  数学模型、递归分割、Key 均衡、Jet Link 可执行性和多人规划研究。

这些项目影响了本分支使用的术语、比较维度和设计分析。当前 Maxfield 修改均针对
本代码库独立实现，没有直接复制上述两个项目的源代码。

## Codex 使用声明

本分支在开发过程中使用了
[OpenAI Codex](https://developers.openai.com/codex/) 辅助完成仓库分析、算法研究
与比较、功能实现、回归测试、文档编写和 Git 工作流。

所有 AI 辅助修改在接受前均经过审核和验证。项目维护者对设计决策、正确性、
安全性和版本发布承担最终责任。本项目独立开发，与 OpenAI 不存在隶属关系，也不
代表获得 OpenAI 背书。

## 许可证

本项目采用 [GNU General Public License v3 或更高版本](LICENSE.md)。软件不提供
任何担保，详情请参阅许可证。
