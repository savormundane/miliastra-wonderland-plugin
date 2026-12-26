# 原生结构维护

用 `qianxing.py native` 检查 GIL/GIA 或对关卡执行局部修改。原生读写使用包内节点类型定义，读取原件并写出新文件。从 Graph Code 生成节点图用构建配置。 [原生读写实现](../../scripts/miliastra/native) · [图构建流程](../graph-code/node-graph-workflow.md)

```text
python scripts/qianxing.py inspect CURRENT.gil
python scripts/qianxing.py native audit CURRENT.gil
python scripts/qianxing.py native apply CURRENT.gil --spec PATCH.json --out NEW.gil
```

PATCH 采用 `schema=2`、`base_sha256`、`allowed_top_level_fields` 及 `operations`。基底摘要不符、目标重复、保护字段变化或最终类型错误均拒绝输出。原生 GIL 写入须匹配样本校准的容器头 `(1, 806, 2)`，其中的数值只标识本工具接受的序列化格式。未知格式可先尝试只读结构检查。节点图来源还可使用校准的 GIA 容器头 `(1, 806, 3)`。图以 `graph_id` 定位，替换源以 `source` 及可选 `source_graph_id` 选择唯一图。`replace_graph` 保留目标图标识和名称。`section_from` 仅从另一份经校准的 GIL 读取唯一指定字段，执行显式授权的整段替换。

需要先审阅变更时使用[原生差异与修改计划](native-changes.md)：native plan在内存执行补丁，绑定外部来源、预期结果和差异摘要；native apply --plan核对同一内容后写新文件。native diff比较已识别语义与完整原始字节变化，未知组件不被当作无变化。produce native.plan及portable复用同一合同。

`rewire` 使用 `graph_id`、`node`、`input:[kind,index]`、`source_node` 和 `source_port`。`mount` 使用 `section`（4 模板或 5 实例）、`entity_id`、`graph_id` 和 `category`，目标须有已校准图组件。`optimize` 是默认关闭的维护实验，用于在副本上比较内置读取节点类型的序列化结构，要求显式指定 `fanout_cap`。静态回读只核对节点与连线形状。读值时机、状态变化和宿主性能仍待实测，常规制作保留原图。

构建配置的 `replace_graphs:[{graph_id,graph_name}]` 用新代码重写关卡里已有的图，编号、挂载和其他图不变。`graph_ids:{图名:编号}` 给新图指定编号，编号已占用时报错。节点图只写入节点图段和图库、挂载所在的段，其他段逐字节比较，有变化就不保存。

信号和结构体由 [declarations.py](../../scripts/miliastra/native/declarations.py) 按编辑器的存法写入。每个信号有四个节点：发送、监听、从技能图发送、发送给客户端脚本，同时登记到信号登记表和声明索引。每个结构体有服务端和客户端的拼装、拆分节点，以及服务端的修改节点。复合节点写成一份节点声明加一张内部图。

最终审计读取实际连接和声明，包括隐式输出；未知类型列入unresolved，不能冒充通过。GIA与GIL对照区分字面常量与已连接端口的类型载体。设置自定义变量的隐藏布尔输入4仅在它与原GIA显式触发输入3完全一致时允许新增，读取变量的隐藏布尔输入2仅允许已校准的false默认值；不放行任意新增常量。最终审计同时拒绝触发输入3与镜像输入4的常量冲突。编辑器展开计数和真实执行另验，不将stored_nodes等同于展开数。

scripts/miliastra/native/ports.py按声明判断端口存在性，不能以实例中出现了某个端口作为其合法依据。内置数据口读取类型表，流程口通过包内语义映射和节点源码的AST声明核对；不执行第三方节点实现。动态声明检查流程、数据及元数据端口和已提供的UID，拒绝重复槽位与声明组不一致。允许声明存在而实例省略的隐式端口；仅记录在输出端的连接也检查远端端口、类型及结构体身份。

拼装列表按原生计数输入限定实际数据端口，计数范围0至100；多分支按已编码的分支标签列表限定流程出口。列表取项的序号输入按节点声明补足旧类型表遗漏。结构体修改声明中没有端口描述的编辑选项不占用输入口0；信号名元数据在没有端口描述时使用元数据声明顺序，不与数据口混淆。这些规则来自包内写回实现和校准文件，不推测未校准结构。

审计识别编辑器保存的完整 100 项服务端列表槽位，依据节点家族的具体类型核对类型。存在显式数量时，超出数量的槽位可作为存储记录读取，连接仍受实际数量约束。服务端的实体类型和结算状态端口按原生枚举读取。图注册核对包含图库文件夹与未分类页签。类型冲突在 `native audit` 的 `issues` 中定位至图类别、节点、原生定位器和端口，并给出实际值与采用的合同。无法确认的合同列为 `unresolved`，均会阻止严格写入。

`native audit` 的 `advisories`（交叉引用提示）和 `limits`（数量与上限）不改变主审计的 `status`。提示分 `warn`（很可能出错）和 `info`（值得一看）。跨文件的信号或运行时才确定的名称需要另行确认。

- **图变量**按普通图核对。`declared-but-unused` 表示未发现按字面名称读写的节点，存在动态名称时附 `note`。`used-but-undeclared` 表示按字面名称读写了本图未声明的变量。复合节点内的读写计入每个调用图的使用记录。
- **信号与未调用的复合节点**只在完整 GIL 中检查。提示包括 `signal-sent-never-listened`、`signal-listened-never-sent`、`signal-never-used` 和 `composite-never-called`。旧 GIL 没有登记客户端发送端时，沿用资源审计核实的声明和对端关系。
- **节点数量**在 GIL 和 GIA 中按自身节点加上每次调用展开后的数量计算。`limits.graph_nodes.largest` 列出可计算的普通图前五名，超限时提示 `graph-node-count-exceeded`。`composite-circular-call` 列出参与循环的复合节点。直接或间接依赖循环的普通图列在 `limits.graph_nodes.undetermined` 中，`effective_nodes` 为 `null`，不参与排名和超限判断。

GIL 另记信号名与复合节点数量，超限时追加 `*-count-exceeded`。规则名称与参考上限沿用 [miliastra-search](https://github.com/klee-windtrace/miliastra-search/tree/d264ea5695ae508ed67434a97e761a2f40a8099d)（0BSD）列出的 7.1.0 数据，每图 3000 个节点、99 个信号、1000 个复合节点。检查使用[本插件的原生模型](../../scripts/miliastra/native/lint.py)，暂不支持节点注释里的屏蔽写法。

节点的编号、名称、端口、枚举选项和泛型内核只有一份资料，即[节点表](../../scripts/native-nodes.json)（游戏 7.3.0，832 种节点）。查询、编译和审计都读它，由 [node_table.py](../../scripts/node_table.py) 提供。它由 [prepare_node_table.py](../../scripts/prepare_node_table.py) 从 [miliastra-search](https://github.com/klee-windtrace/miliastra-search) 的节点数据生成，保留其[许可声明](../platform/miliastra-search.LICENSE.txt)。更新时换上新的上游数据重新生成，再用编辑器保存的关卡核对端口。

端口在列表里的位置是界面序号，`kernel` 是它在内核里的序号，两者不同时才写出。`hidden` 标记编辑器不显示的端口，`literal` 标记只能填常量的端口。服务端与客户端的类型编号不同，分别见 `SERVER_TYPES` 和 `CLIENT_TYPES`。现有表已与 20 个编辑器关卡中约 7.1 万个端口和 2 万条连线逐一核对。旧模板的特殊端口另有原生描述符、局部变量类型选择或同文件结构声明作为依据。

[node_build.py](../../scripts/node_build.py) 在内存里把节点图写进关卡，没有基底时用空关卡，全部写完并通过审计后才保存。代码由 [graph_source.py](../../scripts/miliastra/native/graph_source.py) 读成图，名称、端口和默认值来自节点表，其中 `code` 一栏记没有名称的端口叫什么，以及漏写时填的值。漏写时填的值取编辑器存档里同类端口的多数值，由 [prepare_node_table.py](../../scripts/prepare_node_table.py) 的 `--levels` 从资产中心的官方模板算出。`a += 1`、`列表[0]`、`max(a, b)` 这类写法先由 [graph_sugar.py](../../scripts/miliastra/native/graph_sugar.py) 换成节点调用。项目里的信号、结构体和复合节点由 [graph_project.py](../../scripts/graph_project.py) 写入。单独导出 GIA 时，[graph_package.py](../../scripts/miliastra/native/graph_package.py) 从写好的关卡里取出这张图和它用到的声明，所以 GIA 与 GIL 里的节点相同。

新图和[改已有节点图](../graph-code/edit-graphs.md)用同一套读写代码。[graph_ir.py](../../scripts/miliastra/native/graph_ir.py) 把存储的节点读成类型、常量和连线，也负责写出单个节点；[graph_text.py](../../scripts/miliastra/native/graph_text.py) 把图写成代码，[graph_source.py](../../scripts/miliastra/native/graph_source.py) 把代码读成图；[graph_edit.py](../../scripts/miliastra/native/graph_edit.py) 找出改动前后对应的节点，只替换改到的端口，写完重新读取并与代码比对。使用结构体的泛型节点要在图里登记，由 [graph_registration.py](../../scripts/miliastra/native/graph_registration.py) 写出，其中四种节点的内部图取自 [native-struct-nodes.json](../../scripts/native-struct-nodes.json)。增加写法时，写代码和读代码两边一起改。

## 已有内容的读写表

`game read` 和 `game update` 用同一套读写表。每类记录一张表，写明每项设置的名字、位置和类型；读、写、找出读不懂的内容都用它，不另写解析代码。[views.py](../../scripts/miliastra/native/views.py) 是引擎，[record_views.py](../../scripts/miliastra/native/record_views.py) 是配置类记录，[component_views.py](../../scripts/miliastra/native/component_views.py) 是元件和物件的组件，[section_views.py](../../scripts/miliastra/native/section_views.py) 是关卡设置和界面控件，[value_views.py](../../scripts/miliastra/native/value_views.py) 是自定义变量。

[readback.py](../../scripts/miliastra/native/readback.py) 管整个关卡：按名字找记录，只改写不同的位置，把同一改动带到编辑器保存的其他副本（配置的镜像、控件的模板和图库副本、没有单独设置过的摆放），删除前找出谁还在用。没有改动时，写回的关卡和原来逐字节相同。

加一项设置，就在对应的表里加一行，再重新生成[编辑器常值表](../../scripts/native-usual-values.json)。常值表列出编辑器自己填的编号、标签和固定值；表里没有、读写表也没解释的内容，读回时列为读不懂的设置。名字没有把握时不加，留在读不懂的列表里。

节点未写信号或复合节点声明的版本号，图变量默认值未写类型，都按声明理解，不算错误；写了但不一致的仍会报出。

通用发送/监听信号节点通过常量信号名和本文件信号登记解析实际角色声明；审计使用临时读取视图，不改原始节点字节。声明缺失、角色未登记、名称/引用冲突及非法端口拒绝；通用结构体节点必须绑定实际声明。未知数据口合同与未知流程口合同均列入unresolved。实体按section与entity_id建立身份，区段内重复ID、缺ID和同实体重复图挂载拒绝，模板与实例同号不直接视为重复。

GIA 没有 GIL 信号登记表，`native_signals` 按声明行为、类别及同组引用识别角色并核对其唯一性、资源依赖、定位器、版本、固定监听输出及参数。旧 GIL 的客户端发送角色也可能只在声明内保存两个同名服务端对端。审计通过登记表、对端定位器、版本和端口描述符核对该关系。

内置节点的具体类型ID必须属于该节点自身的TypeMappings，不能仅因它是文件中的另一个已知节点或动态声明而放行。用户声明的两份引用必须一致；实例版本和声明版本均按省略值0比较，不能用省略实例版本绕过非零版本要求。没有校准合同的内置元数据端口也列入unresolved，默认严格审计拒绝；显式strict_audit=false仅放宽未解析合同，不放宽已确认错误。

结构体检查不依赖是否有连线或消费者。scripts/miliastra/native/structures.py核对声明端口、结构体辅助节点目标、实例值载体与结构体登记；同一端口多处身份冲突、未使用声明的悬空引用也失败。结构体正文1/2若同时存在，标识必须一致；各正文独立核对成员序号和类型。已校准的结构体／结构体列表默认值核对描述符、值容器及列表元素的结构体引用，并检查嵌套结构体默认值。值实例的引用ID不当作结构体定义ID；正文默认值可以不同，不要求两份正文逐字节相同。

结构体成员为字典时，分别核对成员声明和默认值描述中的键/值类型与结构体目标；空字典也检查目标存在性。默认值的37/503、37/504是键/值类型，描述符子类型504才是值结构体ID。非空默认值检查并行键值列表及已校准键值对载体的类型、数量和身份，递归检查其中的结构体、结构体列表和嵌套字典引用。字典键值对自身的局部载体身份（原始字符串/布尔样本为64）不是全局结构体定义ID。支持后端的空bytes默认值与并行列表表示；未知身份列入unresolved，不能静默放行。此检查不等于完整字典执行、所有标量值语义或任意编码形态支持。

局内存档模板和槽位即使没有挂载任何图，也核对各自命名空间中的重复标识及槽位的结构体引用。仅按已校准的结构体槽位描述解析，未知槽位种类列入unresolved。诊断包含声明、图/节点、正文/成员或模板/槽位位置；检查不修改输入字节。

[自定义变量读取](../editor/native-variables.md)分别处理模板默认值与实例覆盖，核对重复名称、类型/默认值及深层结构体引用，并将声明、继承/覆盖和结构体消费者接入工程索引。动态创建与变量访问仍需按工程合同分析，不能将未声明变量一律视作悬空，也不能将声明索引当成完整访问索引。

GIA结构体资源从unit/22/1读取到同一结构体模型，外层资源身份必须为class=1、type=15、Which=29，且ID与正文相符；缺失包装、错误身份及重复定义拒绝。原始结构体GIA携带的客户端拼装/拆分辅助声明，在 `20001`、`20002`、`20007` 类别中引用内核 `1060/1061`。按已校准的类别与行为核对，允许已核验的 `shell/kernel` 定位器差异。其它内核、类别或定位器变化仍拒绝。结构体列表端口既可在104直接携带身份，也可通过102/1的元素类型描述携带身份；两处冲突或元素不是结构体均失败。inspect、连线和复合接口检查共用这项身份读取。

普通图与复合内部图分别读取：GIL对应10/1和10/4，GIA按图定位器kind区分；inspect增加composite_graphs，普通graphs保持普通图范围，instances中的graph_kind区分同号普通/复合图节点。复合图内部节点进入同样的端口、连接、版本与结构体检查，不作为模型独立事件入口。声明signature的两份类型引用按身份核对；校准的客户端发送角色允许自身shell与内核2000的特定引用关系，其他不一致或缺失失败。空的非复合图引用是已校准占位，不当作悬空复合图。

复合声明必须指向实际内部图。外部映射核对声明槽位、内部节点、方向、端口和类型。数据输出须有唯一映射。旧版「修改结构体」调用以声明端口 UID 核对已存端口，可在相邻写入开关的 UID 和内核索引均匹配时解析已校准的复合输入偏移。其他无法确认的索引和缺失的声明、图库或 GIA 依赖仍阻止严格写入。

apply的图操作可显式给graph_kind:composite，默认为 `ordinary`。普通图与复合图即使同号，也按类别分别选择。替换保留目标定位器与名称的存在状态；依赖声明不隐式复制。复合图优化会同步映射中的内部节点引用。编译回读分别比较普通图和复合依赖；两个后端独立分配复合ID与端口UID，因此跨格式按唯一声明名称、类型接口、节点/连线、常量和映射核对，各文件内部身份关系独立审计。存储节点预算包含去重后的复合内部节点，无关既有复合图正文保持原字节。此支持不表示原生模型已实现复合调用执行。

build schema 2的required_mounts使用graph_name、entity_id及可选section（4模板／5实例）。未指定section时实体必须在这两个区段中唯一；同名图或跨区段同号应明确消歧，不能用模板挂载满足实例要求。当前检查仍只覆盖校准的图组件与已支持节点，其他元数据和跨资源引用需要按实际合同继续扩展。

修改字段、ID和结构体绑定必须来自当前文件或明确新建配置。原生字段规则和校准定义保留来源；不恢复完整游戏模板。验收覆盖两组图标识、错接结构体列表、保护字段、现有图替换及挂载，分别记录静态、编译回读和宿主状态。

可用两个示例分别检查读取整数的图和读取结构体列表的图。先通过 `inspect` 取得图 ID 与基底摘要，再只允许字段 10 并执行 `rewire`。追加消费者后会重新核对实际输出类型和结构体身份。`replace_graph` 只替换图正文，新增声明须通过明确的 `section_from` 或完整构建资源阶段处理。挂载还需允许实例或模板字段及图库字段 6。错误摘要、重复 ID、错接端口、动态端口 UID 不符或缺挂载均拒绝输出。

[节点图变量检查](../graph-code/native-graph-variables.md)在最终GIL/GIA图正文核对声明与VarBase默认值、列表/字典子类型及显式结构体依赖；不套用实体变量编码，不把读取通过当作运行模型通过。

数据输入按图内节点及端口检查唯一提供端：连接可记录在输入端、输出端或两端，同一连线的双端记录视为一个来源。不同节点或同一节点的不同输出连接同一数据输入时返回multiple data input providers，直接audit、apply及produce均拒绝；strict=False不豁免已确认的冲突。输出扇出仍允许，不将这项规则套用到执行线汇合，也不把静态唯一来源证明当作运行顺序证明。

[自动试玩](../workflows/level-play.md)采用相同的连线方向归一规则，读取最终产物时建立图内数据输入来源索引，不改原文件。输出端独有记录、双端镜像和隐式输入口均可取值；连线优先于输入口残留默认值。
