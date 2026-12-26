"""Stable technical ownership; workflows and persisted owners are not Skill discovery."""
DOMAINS={
    'editor':'miliastra-editor','graph':'miliastra-graph-code','client':'miliastra-editor',
    'gil':'miliastra-gil','assets':'miliastra-assets'}
SKILL_DESCRIPTIONS = {
    'miliastra-editor': '用自然语言委托 AI 开发原神千星奇域（UGC）玩法。从空白制作、接手续改，复现并修复试玩问题。',
    'miliastra-graph-code': '为原神千星奇域（UGC）实现和修复关卡规则，编写、编译与核对服务端和客户端节点图。',
    'miliastra-gil': '查看原神千星奇域（UGC）关卡 GIL 或资源 GIA 的对象、变量及引用，比较、审阅、另存或接入脚本、界面和节点图。',
    'miliastra-assets': '为原神千星奇域（UGC）将 PNG 或 GEIMG 转成界面图元及拟 L2D 动画，比较画质和控件数，生成挂载 Lua。',
}
# Rules a creator would otherwise learn only by losing work or trusting an unchecked claim.
# marketplace_release.py renders them under each Skill's frontmatter.
SAVE_RULE = '改「局内存档」先自行找到旧版制作清单，用 native_diff 的 scope=storage 比对两版，再带 storage.previous 制作副本。可能读档重置或证据不全时保留原版，只报告哪些进度有风险。离线演练不能证明真实重进。'
SKILL_RULES = {
    'miliastra-editor': [
        '创作者只需描述玩法或反馈。由你设计、制作、找对象、检查、修复并交付新副本。只问可行性时只回答，不动作品。',
        '先看本次工程授权和可用工具。通过 MCP 时用 doctor，按实际工具填写 file_tools 和 interactive。只知道插件已安装时不要承诺能制作或开窗。不要让创作者代写工程、运行命令或挑技术路线。',
        '首次制作或环境变化后，有可用画布时用 test_creation 自测写出、启动、点击和画面。无通用编辑能力但已绑定工程和输出时，用 create_game 提交自包含描述和可选的 screen_lua。常规桌面会话直接编辑隔离副本，用 produce 制作。',
        '打开已有作品先用 game resume 或 project_inspect 的 version 范围还原委托、当前成品、未制作的草稿、作者手改和上一版差异。只撤回部分时在当前版上重新开发并复测保留项。无文件工具时用 query=sources 读取自包含作品，再给 create_game 传上次清单和校验值。',
        '先做一局能判断方向的小作品。自行决定可撤销的细节，只有会改变核心玩法、扩大授权或影响已有投入的歧义才问。用玩家能看到的区别说清影响。',
        '用最终成品试正常操作、误操作和重开，核对可见反馈。失败先自行定位、修改并重放。先给一个能用的入口、已试过的结果和未验证的部分。区分亲手试玩、操作回放、静态图、离线检查和官方环境。',
        '关卡有踩区、传送、计时或多人规则时，主动写[成品路线](../../references/workflows/game.md#用成品走一遍关卡) trials，用 walk 检查实际能走的路，覆盖绕路、每名玩家的结果和实际提示。用 game trial 或 simulate 定位失误，按原要求修复再测。只跑过单图时不声称整关可玩。',
        'docs_search 只返回索引时，打开官方链接核对；打不开就说明未查到规则依据，不凭记忆补充。',
        '界面要处理传送、断线重连或多人信号时，先用 docs_search 查目标版本的「客户端控件和客户端脚本」，按容器重建和信号方向设计状态恢复。',
        SAVE_RULE,
        '作者按效果描述旧关卡时，用 project_inspect 的 effects 范围按执行动作或事件查找，再核对位置、条件和实际目标。仍无法区分才问画面中的位置或给出两张图。不要索要编号、变量归属、挂载位置或版本代号。',
        '有可访问的 continuation.playtest.path 时先交付本地试玩页。收到网页反馈或桌面试玩记录时按[试玩复盘](../../references/workflows/playtest-recording.md)核对原版，复现后按委托补预期和回归。普通一句反馈也可直接续改。',
        '用[行为接口](../../references/workflows/gameplay-components.md#声明入口依赖与行为接口)核对必需实例、控件角色和下游关系。以脚本主动报告判断接受或拒绝，未观察的动作保留待验。预期从委托和旧约定推导，只有玩家体验存在实质歧义才追问。中断现场只作排查。',
        '复用客户端行为时在游戏描述的 ui.components 里写[玩法组件](../../references/workflows/gameplay-components.md)。多种行为可按版本组合，实例分别绑定控件。调参或恢复默认值后，重放同一局，核对目标成员、同组其他成员和其他实例。用 game update --review 把复盘页导出的修改合并到新副本。',
        '创作者要的是一个能直接打开的关卡时，用 produce 把 level 和 scene（含白盒元件 models）做成同一个 GIL；只在他们要单独素材时才单独导出 GIA。',
        '创作者要一个能玩的完整游戏时，写一份[游戏描述](../../references/workflows/game.md)交给 produce：场景、物件的触发区和规则、玩家变量、信号和界面写在一起，按名字互相引用，一次出一个 GIL。敌人、技能、状态、商店、按钮、选择、队伍、天空也写在里面，[写法](../../references/workflows/game-systems.md)。常见规则用动作写，规则写不出的逻辑再手写 Graph Code 挂上。',
        '先定位创作者正用的版本。把上次交付的 source 复制到隔离目录再改，用 game update 或 miliastra-game-update/v1 合并到最新关卡副本。复测旧约定和本次反馈，保留原版。',
        '要改进创作者已有的关卡（编辑器做的、别人做的都算）时，先用 miliastra-game-read/v1 任务把关卡读回成游戏描述，改其中的 existing 物件、source/records 里的设置（技能、状态、怪物、道具、界面等，能写哪些看 settings.md）和新增内容，再用 miliastra-game-update/v1 写回；没改的内容保持原样。',
        'produce 和 game update 的结果里有 trial，是关卡做好后[自动试玩](../../references/workflows/level-play.md)的报告：error 改掉再交付；某个结局没有玩到时按给出的图、判断和数值找原因，确实是模拟的玩家打不过再放行，并告诉创作者。输赢只在 Lua 里判断的游戏在描述里写 goals。',
        '用白盒零件建模或摆布景时，交付前先看 preview.png 四视图核对比例和穿插；物件目录里的模型尺寸来自第三方记录，导入后以编辑器为准。',
        '建模或布景的结果要给创作者看时，把 preview.html 交给他们：浏览器里能转动缩放，手机也能打开，不用先导入编辑器。',
        '活动部件的支点放在元件原点。需要触发才动时，在摆放上设置 motion.active=false，用 start_motion 指定物件、on_motion_stop 等待完成。预览初态不能证明能走通。',
        '要高地、水塘、道路这类地形时，在布局里写 environment.terrain，让 produce 一起写进关卡；摆在抬高地面上的物件按 top_m 调高，交付前在 preview.html 里核对物件有没有悬空或埋进地里。',
        '创作者想改自己在编辑器里拼好的元件时，先用 scene unpack 从关卡 GIL 或元件 GIA 读回 model.json，在上面改零件，再交给 scene model；不要从头重拼。',
        '优先延续作品原有风格。新作未指定时按题材先做一版可改的预览，用实际效果征求反馈。',
        '创作者说导入后画面闪烁时，先查同一平面上重叠的面和与高度 0 地面齐平的地板；scene model 和 scene build 已自动错开白盒面，官方模型叠放需要手动错开几毫米。',
        '搭整片场景或庭院时，用布局的 builder 引用建模脚本：内容和风格按创作者的要求定，构图方法可参考随包疯狂世界技能的 scenic-composition；用到的官方模型配 fit() 按实测包围盒落地，再从入口视角检查草图。',
        '做机甲、载具、雕塑等复杂模型时，写建模脚本交给 scene model：造型按创作者的要求定，拼法可参考随包疯狂世界技能的 hero-props 和 shape-language，对称的部分拼一侧再镜像，每轮看 hero.png 和四视图改到成品程度再交付；不要依赖 Blender，它只是可选加强。',
        '交付时写明变更、保存位置、用法和本次实际做过的检查。',
    ],
    'miliastra-graph-code': [
        '节点签名只说明编译器接受什么；涉及游戏内行为时，用 docs_search 查目标版本的官方说明。',
        '修改已有图时，先读回关卡（game read，或把 miliastra-game-read/v1 任务交给 produce），改 source/graphs 里的代码，再写回（game update 或 miliastra-game-update/v1）；没改到的节点原样保留，不要重写整张图。',
        SAVE_RULE,
        '图写进关卡后用 game play（MCP 是把 GIL 交给 simulate）自动试玩一遍，看节点有没有失败、事件有没有来、判断走没走到。',
        '交付时分别记录编译、写入后的读回、自动试玩、指定场景验证、编辑器导入和游戏内运行，只写本次实际做到的。',
    ],
    'miliastra-gil': [
        SAVE_RULE,
        '改现有关卡时自己用 native_plan 核对原件校验值、实际影响和授权范围，再用 native_apply 另存副本。保留未知字段。超出委托的联动、覆盖、发布和存档风险须先说明影响并取得同意。',
        '接手旧关卡时，用 project_inspect 的 effects 范围查事件、执行动作、挂载来源和位置。先区分触发物与受影响物，单条静态路径无法证明实机效果。无法唯一决定时只问玩家看到的区别，禁止要求创作者查编号。',
        '交付时写明变更、保存位置、用法和实际核对结果；编辑器导入和游戏内运行按本次证据分别记录。',
    ],
    'miliastra-assets': [
        '预算内的候选都丢了关键笔画或轮廓时，把丢失的细节指给创作者看，由他们决定简化还是换图。',
        '结果分别说明实际控件数、软件预览和已执行的检查；游戏内显示与设备性能以实测为准。',
    ],
}
DOMAIN_TOOLS={
    'editor':['docs','platform','project','resources','ids','ui','scene'],
    'graph':['nodes','graph','build'],'client':['client','simulate'],
    'gil':['native','level','inspect','verify'],'assets':['assets']}
CLIENT_ASSEMBLY_CLI = (
    'client assemble SPEC.json --out DIR',
    'client check DIR/client.lua --source-map DIR/source-map.json',
)
TASK_ENTRYPOINTS = {
    'game': {
        'domain': 'editor',
        'label': '制作一局、测试、续改或修复玩法',
        'steps': [
            '要整关可玩的游戏时，写一份游戏描述（场景、物件行为与规则、敌人、技能、商店、队伍、信号、界面）交给 produce，一次出 GIL',
            '只做屏幕上的玩法时游戏描述只写 ui；规则动作写不出的逻辑再手写节点和协议，挂进游戏描述',
            '用 produce 装配关卡，看结果里 trial 的自动试玩报告，先改掉错误和走不到的结局，再试玩交付关卡',
            '在隔离副本中修改 source/game.json，用 game update 写进关卡；接入已有 GIL 时先生成并审阅修改计划',
            '改进已有关卡时，先把它读回成游戏描述，改完再写回',
        ],
        'cli': ['produce GAME_DESCRIPTION.json --out NEW_DIR', 'game read LEVEL.gil --out NEW_DIR',
                'game trial LEVEL.gil CASES.json --out NEW_DIR',
                'game update GAME_DESCRIPTION.json --from READ_OR_BUILD_DIR [--review EXPORT.json] --out NEW_DIR',
                'game play LEVEL.gil --out REPORT.json',
                'project components', 'ids plan INPUT SPEC.json --out DIR', 'produce JOB.json --out DIR'],
        'mcp': ['test_creation', 'create_game', 'produce', 'native_plan', 'native_apply', 'simulate', 'verify'],
    },
    'editor': {
        'domain': 'editor',
        'label': '定位作品里的目标和限制',
        'steps': ['核对本次作品和版本', '按行为、位置与引用确认目标。需要时再查平台约束'],
        'cli': [
            'project search INPUT QUERY',
            'docs search --version VERSION QUERY',
            'platform profile --version VERSION --mode MODE',
        ],
        'mcp': ['project_inspect', 'docs_search'],
    },
    'nodes': {
        'domain': 'graph',
        'label': '制作、检查与接入关卡规则',
        'steps': [
            '查询时返回作用域、签名与端口依据',
            '需制作图时检查源码并编译 GIA',
            '需装入已有工程时再审阅挂载',
        ],
        'cli': [
            'nodes QUERY',
            'graph check SOURCE.py',
            'build SOURCE.py --out DIR',
            'build GRAPHS.json --out DIR',
        ],
        'mcp': ['nodes_lookup', 'graph_check', 'graph_build'],
    },
    'lua': {
        'domain': 'client',
        'label': '定位并复检界面脚本故障',
        'steps': [
            '查询正式 API 或检查选定的脚本',
            '根据源码行和诊断修改后复检',
            '需要观察实际交互时运行软件预览',
        ],
        'cli': [
            'knowledge api SYMBOL',
            'client check INPUT --check-api',
            'client check INPUT --check-types',
            *CLIENT_ASSEMBLY_CLI,
        ],
        'mcp': ['api_lookup', 'client_check', 'simulate'],
    },
    'gil': {
        'domain': 'gil',
        'label': '检查、比较或审阅并另存关卡',
        'steps': [
            '读取对象、引用或两份文件的差异',
            '要修改时先审阅针对原文件的计划',
            '确认后另存并核对读回结果',
        ],
        'cli': [
            'project search INPUT QUERY',
            'native audit INPUT',
            'native plan INPUT --spec PATCH.json --out PLAN.json',
            'native apply INPUT --plan PLAN.json --out EDITED.gil',
            'native diff INPUT EDITED.gil',
            'level scripts INPUT --out DIR',
            'level graphs INPUT',
        ],
        'mcp': [
            'project_inspect',
            'level_inspect',
            'native_audit',
            'native_diff',
            'native_plan',
            'native_apply',
        ],
    },
    'assets': {
        'domain': 'assets',
        'label': '按预算制作图标与素材',
        'steps': [
            '按显示尺寸和同屏额度比较候选',
            '生成选中的图元与可挂载脚本',
            '需要看成品时运行交付脚本并报告成本',
        ],
        'cli': [
            'assets preview INPUT --out DIR',
            'assets generate --from-preview REPORT.json --candidate NAME --out DIR',
            'assets fit SOURCE.png --spec SPEC.json --out DIR',
            'assets check INPUT',
            'assets diff BEFORE AFTER',
            'assets import-gia INPUT --spec SPEC.json --out DIR',
            'assets ui-gia PICTURE.png --shapes N --out DIR',
            'assets gia-mode INPUT.gia --to classic --out DIR',
        ],
        'mcp': ['resources_lookup', 'asset_preview', 'asset_generate', 'asset_fit'],
    },
    'animation': {
        'domain': 'client',
        'label': '制作图层动画并检查播放',
        'steps': [
            '确认活动图层与同屏预算',
            '用拟合生成挂载 Lua 或装配已有脚本',
            '在指定时刻观察动作和控件变化',
        ],
        'cli': [
            'assets fit LAYERS.json --spec FIT.json --out DIR --preview',
            *CLIENT_ASSEMBLY_CLI,
            'simulate preview SPEC.json --out DIR',
        ],
        'mcp': ['asset_fit', 'client_check', 'simulate'],
    },
    'scene': {
        'domain': 'editor',
        'label': '查物件、用白盒建模、搭布景，单独出 GIA 或直接写进完整关卡',
        'steps': ['查物件目录或从当前版本样本取模板', '用白盒零件建模、摆布景，看四视图草图',
                  '单独导出 GIA，或与关卡一起 produce 成一个 GIL'],
        'cli': [
            'resources search QUERY --type model --version VERSION',
            'scene catalogue SAMPLE --version VERSION --mode MODE --out MODELS.json',
            'scene model MODEL.json|BUILD.py --out DIR',
            'scene unpack LEVEL.gil|MODEL.gia --out DIR',
            'scene preview INPUT --out DIR',
            'scene build SPEC.json --out DIR',
            'scene pixel-art IMAGE --blocks whitebox --out DIR',
        ],
        'mcp': ['resources_lookup', 'scene_catalogue', 'scene_preview', 'scene_build'],
    },
    'simulation': {
        'domain': 'client',
        'label': '自动试玩关卡、检查界面交互或联合场景',
        'steps': ['自动试玩检查关卡能否从头玩到尾', '用实际挂载和玩家身份联测，tap 从画面位置点击，expect 检查文字', '先修首处失败。区分交互试玩、关键画面回放与真实环境验证'],
        'cli': [
            'game play LEVEL.gil --out REPORT.json',
            'simulate check SOURCE.lua',
            'simulate preview SPEC.json --out DIR',
            'simulate play SPEC.json [--level LEVEL.gil] [--record DIR]',
            'simulate review SPEC.json --recording RECORDING.json --out DIR [--level LEVEL.gil] [--compare]',
            'simulate run SCENE.json',
            'simulate replay REPORT.json',
        ],
        'mcp': ['simulate', 'logs_diagnose'],
    },
    'experiment': {
        'domain': 'client',
        'label': '运行离线实验、比较两组结果',
        'steps': ['已有观察报告时直接配对比较', '尚无观测时先按相同种子、指标与策略运行'],
        'cli': [
            'experiment run SPEC.json --out DIR',
            'experiment compare BEFORE.json AFTER.json --out REPORT.json',
        ],
        'mcp': ['experiment_run', 'experiment_compare'],
    },
    'diagnosis': {
        'domain': 'editor',
        'label': '定位工程故障、分析已有日志',
        'steps': ['按现有日志或诊断配置选择入口', '将异常或证据缺口定位到具体文件和对象'],
        'cli': ['diagnose SPEC.json', 'logs diagnose SPEC.json'],
        'mcp': ['diagnose', 'logs_diagnose'],
    },
    'storage': {
        'domain': 'editor',
        'label': '保护老玩家进度，制作并验证存档',
        'steps': ['自行定位原版制作清单，核对实际存档布局', '在副本制作时传 storage.previous', '检查旧版进度、断线重试和异常记录。真实重进需另验'],
        'cli': [
            'storage inspect INPUT',
            'storage compare PREVIOUS CANDIDATE',
            'storage build SPEC.json --out DIR [--previous MANIFEST]',
            'produce JOB.json --out DIR',
        ],
        'mcp': ['project_inspect', 'native_diff', 'produce'],
    },
    'protocol': {
        'domain': 'graph',
        'label': '连接客户端与服务端信号',
        'steps': [
            '读取工程两端现有信号定义',
            '按名称、方向和类型装配',
            '用声明的场景检查收发行为',
        ],
        'cli': ['project search INPUT QUERY', 'client check INPUT --contract CONTRACT.json',
                'produce JOB.json --out DIR', 'simulate run SCENE.json'],
        'mcp': ['project_inspect', 'client_check', 'produce', 'simulate'],
    },
    'delivery': {
        'domain': 'gil',
        'label': '核验交付、从可信输入重建',
        'steps': ['检查指定交付清单', '请求重建时确认可信输入并比较产物'],
        'cli': ['verify DIR', 'verify DIR --portable', 'verify DIR --portable --rebuild --trusted-inputs-sha256 SHA256'],
        'mcp': ['verify'],
    },
}
# Capability IDs remain those published by capabilities.py. Empty ownership means
# a shared tool. The client domain shares the Editor Skill.
OWNERS={
    'knowledge':('editor','client'),'diagnosis':(), 'asset_fit':('assets',),'asset_inspection':('assets',),'asset_batch':('assets',),
    'mcp':(), 'native':('gil',),'storage':('editor','graph','client','gil'),
    'protocol':('graph','client'),'ui':('client',),'assembly':('client',),
    'simulation':('graph','client'),'algorithms':('client',),'native_assets':('assets','gil'),
    'production':(), 'platform':('editor',),'project':('editor',),'native_changes':('gil',),'scene':('editor','gil','assets')}
WORKFLOWS={
    'multiplayer':{'domains':['graph','client'],'capabilities':['protocol','simulation'],'guide':'references/workflows/protocol-v2.md'},
    'animation':{'domains':['client','assets'],'capabilities':['ui','assembly'],'guide':'references/assets/animation.md'},
    'storage':{'domains':['editor','graph','client','gil'],'capabilities':['storage'],'guide':'references/workflows/storage-authoring.md'},
    'gil-assembly':{'domains':['gil','graph','client'],'capabilities':['native','production'],'guide':'references/gil/native-authoring.md'},
    'catalog-merge':{'domains':['client','assets'],'capabilities':['assembly','native_assets'],'guide':'references/editor/lua/client-assembly.md'},
    'diagnosis':{'domains':list(DOMAINS),'capabilities':['diagnosis','project','native_changes'],'guide':'references/workflows/project-diagnosis.md'}}

def route(kind='game', interface='lua', multiplayer=False, output='gil', task_mode=None, target_domain=None):
    from qianxing_workflow import DOMAIN, guide

    if kind not in TASK_ENTRYPOINTS:
        raise ValueError('Unknown task kind')
    if interface not in ('lua', 'html', 'native', 'none') or output not in ('gia', 'gil', 'both', 'source'):
        raise ValueError('Unknown UI implementation or output format')
    if target_domain is not None and (kind != 'diagnosis' or target_domain not in DOMAINS):
        raise ValueError('Target domain requires a known diagnosis domain')

    task = TASK_ENTRYPOINTS[kind]
    primary = DOMAINS[task['domain']]
    diagnosis_domain = target_domain or {'ui': 'client', 'delivery': 'gil', 'assets': 'assets'}.get(task_mode)
    if kind == 'diagnosis' and diagnosis_domain:
        primary = DOMAINS[diagnosis_domain]

    shared = {'animation': 'animation', 'diagnosis': 'diagnosis', 'storage': 'storage', 'protocol': 'multiplayer'}
    workflows = [shared[kind]] if kind in shared else []
    if multiplayer and 'multiplayer' not in workflows:
        workflows.append('multiplayer')
    helpers = [DOMAINS[domain] for name in workflows for domain in WORKFLOWS[name]['domains']]
    if kind == 'game':
        helpers.append(DOMAINS['graph'])
    if kind in ('game', 'nodes') and output in ('gil', 'both'):
        helpers.append(DOMAINS['gil'])
    if task_mode or kind == 'game':
        workflow = guide(task_mode or 'feature')
    else:
        workflow = {'domain': DOMAIN, 'kind': 'direct', 'phases': [], 'automatic_gameplay_validation': False}

    result = {
        'domain': DOMAIN, 'workflow': workflow, 'primary': primary,
        'support': [skill for skill in dict.fromkeys(helpers) if skill != primary],
        'decisions': {'kind': kind, 'interface': interface, 'multiplayer': multiplayer, 'output': output},
        'routing_schema': 2, 'shared_workflows': workflows,
        'entrypoints': {key: task[key] for key in ('cli', 'mcp')},
        'loading': '从当前任务选择入口。只有用到另一个领域的产物时才继续下一步。',
        'steps': task['steps'],
        'missing_contract_policy': '读取工程已有定义。新玩法可定义自己的数据；平台字段、端口和写入方式须有对应版本依据。',
        'implementation_policy': {
            'new_contracts': 'design_and_implement', 'existing_contracts': 'inspect_and_preserve_or_explicitly_migrate',
            'custom_ids': 'allocate_in_verified_namespace_and_check_collisions', 'platform_ids': 'read_from_verified_resources',
            'missing_tool': 'report_unsupported_operation', 'mounts': 'use_calibrated_binding_then_verify',
            'host_validation': 'report_separately_and_continue_offline_work',
        },
        'contract_resolution_steps': ['inspect_existing_definitions', 'verify_platform_evidence',
                                      'design_project_owned_data_if_needed', 'report_missing_platform_evidence'],
    }
    if kind == 'diagnosis':
        result['diagnosis'] = {'entrypoint': 'diagnose', 'target_domain': diagnosis_domain,
                               'primary': DOMAINS[diagnosis_domain] if diagnosis_domain else None}
        result['loading'] = '先按日志或诊断配置定位问题，再按出错对象选择领域。'
    return result


def resolve_owner(owner):
    if owner in DOMAINS.values():return {'kind':'domain','id':next(k for k,v in DOMAINS.items()if v==owner),'skills':[owner]}
    if owner in WORKFLOWS:
        return {'kind':'workflow','id':owner,'skills':list(dict.fromkeys(DOMAINS[d] for d in WORKFLOWS[owner]['domains']))}
    if owner in OWNERS:return {'kind':'capability','id':owner,'skills':list(dict.fromkeys(DOMAINS[d] for d in OWNERS[owner]))}
    raise ValueError('Unknown workflow owner: '+str(owner))

def describe():
    from capabilities import CAPABILITIES,SUPPORT
    if set(CAPABILITIES)!=set(OWNERS):raise ValueError('Capability ownership registration differs')
    return {'schema':1,'domains':DOMAINS,'domain_tools':DOMAIN_TOOLS,'task_entrypoints':TASK_ENTRYPOINTS,
            'shared_tools':['knowledge','diagnose','logs','doctor','capabilities','produce','workflow','experiment','mcp'],
            'workflows':WORKFLOWS,
            'capabilities':{key:{'domains':list(OWNERS[key]),'entry':'scripts/'+entry,'guide':guide,
                                 'operations':SUPPORT[key].get('operations',[])}for key,(entry,guide)in CAPABILITIES.items()},
            'scope':'implementation and task ownership only; no execution or host evidence'}
