"""Stable technical ownership; workflows and persisted owners are not Skill discovery."""
DOMAINS={
    'editor':'miliastra-editor','graph':'miliastra-graph-code','client':'miliastra-editor',
    'gil':'miliastra-gil','assets':'miliastra-assets'}
SKILL_DESCRIPTIONS = {
    'miliastra-editor': '查询原神千星奇域（UGC）平台资料和客户端 API，定位工程对象，制作或试玩原型，编写及检查界面 Lua。',
    'miliastra-graph-code': '查询原神千星奇域（UGC）节点签名、端口与事件，检查或编译服务端和客户端 Graph Code、复合节点与 GIA。',
    'miliastra-gil': '查看原神千星奇域（UGC）关卡 GIL 或资源 GIA 的对象、变量及引用，比较、审阅、另存或接入脚本、界面和节点图。',
    'miliastra-assets': '为原神千星奇域（UGC）将 PNG 或 GEIMG 转成界面图元及拟 L2D 动画，比较画质和控件数，生成挂载 Lua。',
}
# Rules a creator would otherwise learn only by losing work or trusting an unchecked claim.
# marketplace_release.py renders them under each Skill's frontmatter.
SKILL_RULES = {
    'miliastra-editor': [
        'docs_search 只返回索引时，打开官方链接核对；打不开就说明未查到规则依据，不凭记忆补充。',
        '界面要处理传送、断线重连或多人信号时，先用 docs_search 查目标版本的「客户端控件和客户端脚本」，按容器重建和信号方向设计状态恢复。',
        '制作或修改会写进已发布关卡的变量、结构体或存档模板时，用 docs_search 查目标版本的「局内存档」，与旧版逐项比较。改动可能让老玩家读档重置时，先向创作者说明受影响的字段，再决定是否写入。',
        '对象不唯一或缺少目标版本依据时，请创作者补选，不替他们猜。',
        '收到桌面试玩记录时，按[试玩复盘](../../references/workflows/playtest-recording.md)核对版本，先看标记和首次差异。用确认过的规则判断预期，分别说明软件观察、千星导入和设备实测。',
        '从空目录起步时用 [Starter Kit](../../references/workflows/gameplay-components.md#starter-kit) 选择组合和默认值。生成后按普通组件工程续改，用独立回归用例和同局复盘核对交付关卡。',
        '从已有工程[提取模板](../../references/workflows/gameplay-components.md#从现有工程提取模板)时用 project_kit。先选组合和用例，再审阅手写入口，试制通过后只需 kit.json 即可复用。',
        '用[行为接口](../../references/workflows/gameplay-components.md#声明入口依赖与行为接口)核对必需实例、控件角色和下游关系。以脚本主动报告判断接受或拒绝，未观察的动作保留待验。从问题标记新增回归时由创作者确认预期。中断现场只作排查。',
        '复用[本地库](../../references/workflows/gameplay-components.md#浏览本地库与升级)时按版本和摘要选择。升级先用 project_inspect 的 upgrade 范围比较，确认冲突已解决后用返回的 start_arguments 在新目录创建，再制作并复盘。',
        '复用客户端行为时用[玩法组件](../../references/workflows/gameplay-components.md)。多种行为可按版本组合，实例分别绑定控件。调参或恢复默认值后，重放同一局，核对目标成员、同组其他成员和其他实例。',
        '创作者要的是一个能直接打开的关卡时，用 produce 把 level 和 scene（含白盒元件 models）做成同一个 GIL；只在他们要单独素材时才单独导出 GIA。',
        '创作者要一个能玩的完整游戏时，写一份[游戏描述](../../references/workflows/game.md)交给 produce：场景、物件的触发区和规则、玩家变量、信号和界面写在一起，按名字互相引用，一次出一个 GIL。常见规则用 on_enter 动作写，规则写不出的逻辑再手写 Graph Code 挂上。',
        '游戏生成后要改，先改上次交付里的 source/game.json：关卡还没在编辑器里动过就重新 produce；已经导入并改过，就用 miliastra-game-update/v1 任务把改动写进创作者导出的关卡，不要推倒重来覆盖他们在编辑器里的修改。',
        '要改进创作者已有的关卡（编辑器做的、别人做的都算）时，先用 miliastra-game-read/v1 任务把关卡读回成游戏描述，改其中的 existing 物件和新增内容，再用 miliastra-game-update/v1 写回；已有节点图、信号和界面保持原样。',
        '用白盒零件建模或摆布景时，交付前先看 preview.png 四视图核对比例和穿插；物件目录里的模型尺寸来自第三方记录，导入后以编辑器为准。',
        '建模或布景的结果要给创作者看时，把 preview.html 交给他们：浏览器里能转动缩放，手机也能打开，不用先导入编辑器。',
        '风车、门、转台这类要动的部件，单独做成元件并把转轴放在原点，在布局里给它的摆放加 motion（spin、swing、move 或 path），用 produce 写进关卡；交付前在 preview.html 里看动作。',
        '要高地、水塘、道路这类地形时，在布局里写 environment.terrain，让 produce 一起写进关卡；摆在抬高地面上的物件按 top_m 调高，交付前在 preview.html 里核对物件有没有悬空或埋进地里。',
        '创作者想改自己在编辑器里拼好的元件时，先用 scene unpack 从关卡 GIL 或元件 GIA 读回 model.json，在上面改零件，再交给 scene model；不要从头重拼。',
        '做界面、场景或模型前，创作者没说风格时不要套用默认风格：先问游戏的风格（色调、题材、参考作品），或先出两三套差别明显的预览让创作者挑，确认后再生成整套。',
        '创作者说导入后画面闪烁时，先查同一平面上重叠的面和与高度 0 地面齐平的地板；scene model 和 scene build 已自动错开白盒面，官方模型叠放需要手动错开几毫米。',
        '搭整片场景或庭院时，用布局的 builder 引用建模脚本：内容和风格按创作者的要求定，构图方法可参考随包疯狂世界技能的 scenic-composition；用到的官方模型配 fit() 按实测包围盒落地，再从入口视角检查草图。',
        '做机甲、载具、雕塑等复杂模型时，写建模脚本交给 scene model：造型按创作者的要求定，拼法可参考随包疯狂世界技能的 hero-props 和 shape-language，对称的部分拼一侧再镜像，每轮看 hero.png 和四视图改到成品程度再交付；不要依赖 Blender，它只是可选加强。',
        '交付时写明变更、保存位置、用法和本次实际做过的检查。',
    ],
    'miliastra-graph-code': [
        '节点签名只说明编译器接受什么；涉及游戏内行为时，用 docs_search 查目标版本的官方说明。',
        '修改已有图时，先从目标工程核对图 ID、作用域和引用；编译后交给 native_plan 审阅，另存后再读回核对。',
        '节点图要读写玩家存档或改动其使用的结构体时，用 docs_search 查目标版本的「局内存档」，与已发布版本逐项比较。改动可能让老玩家读档重置时，先向创作者说明受影响的字段，再决定是否写入。',
        '交付时分别记录编译、写入后的读回、模型测试、编辑器导入和游戏内运行，只写本次实际做到的。',
    ],
    'miliastra-gil': [
        '修改已发布关卡的玩家存档前，用 docs_search 查目标版本的「局内存档」，把旧模板和结构体与目标逐项比较。改动可能让老玩家读档重置时，先向创作者说明受影响的字段，再决定是否写入。',
        '写入现有关卡先用 native_plan 给出计划，创作者确认后再用 native_apply 另存到新位置，不覆盖原文件；沿用原文件校验值，保留未知字段和保护范围。',
        '样本或目标不明确时，请创作者指定文件或对象。',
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
        'label': '组合制作玩法原型',
        'steps': [
            '要整关可玩的游戏时，写一份游戏描述（场景、物件行为与规则、玩家变量、信号、界面）交给 produce，一次出 GIL',
            '只做客户端界面玩法时用 project_start；规则动作写不出的逻辑再手写节点和协议，挂进游戏描述',
            '用 produce 装配关卡，运行交付关卡中的脚本并试玩',
            '从同一份工程源修改；接入已有 GIL 时先生成并审阅修改计划',
            '改进已有关卡时，先把它读回成游戏描述，改完再写回',
        ],
        'cli': ['produce GAME_DESCRIPTION.json --out NEW_DIR', 'game read LEVEL.gil --out NEW_DIR',
                'game update GAME_DESCRIPTION.json --from READ_OR_BUILD_DIR --out NEW_DIR', 'project start custom --game GAME.json --out NEW_DIR', 'project components',
                'project kits', 'project kit JOB.json --out NEW_DIR', 'project kit JOB.json --selection PLAN.json --out NEW_DIR',
                'project library DIR [--query QUERY] [--out NEW_DIR]', 'project compare OLD.json NEW.json',
                'project upgrade JOB.json --before OLD.json --other NEW.json --save-plan PLAN.json',
                'project upgrade JOB.json --from-plan PLAN.json --out NEW_DIR',
                'project start kit --kit TYPE@1 --out NEW_DIR', 'project start kit --kit-file KIT.json --out NEW_DIR',
                'project assemble JOB.json --out NEW_DIR',
                'project start components --game GAME.json --out NEW_DIR',
                'project inspect JOB.json --scope source --composition TYPE@1 --out RECIPE.json',
                'level create SPEC.json --out LEVEL.gil', 'ids plan INPUT SPEC.json --out DIR', 'produce JOB.json --out DIR'],
        'mcp': ['project_start', 'project_kit', 'produce', 'native_plan', 'native_apply', 'verify'],
    },
    'editor': {
        'domain': 'editor',
        'label': '查平台资料、找工程对象',
        'steps': ['查随包规则或工程对象', '给出来源、适用版本或对象引用，按提问范围结束'],
        'cli': [
            'project search INPUT QUERY',
            'docs search --version VERSION QUERY',
            'platform profile --version VERSION --mode MODE',
        ],
        'mcp': ['project_inspect', 'docs_search'],
    },
    'nodes': {
        'domain': 'graph',
        'label': '查节点端口、检查或编译图',
        'steps': [
            '查询时返回作用域、签名与端口依据',
            '需制作图时检查源码并编译 GIA',
            '需装入已有工程时再审阅挂载',
        ],
        'cli': [
            'nodes QUERY',
            'graph check SOURCE.py',
            'build SOURCE.py --out DIR',
            'build SPEC.json --out DIR',
        ],
        'mcp': ['nodes_lookup', 'graph_check', 'graph_build'],
    },
    'lua': {
        'domain': 'client',
        'label': '查 Lua API、定位并复检脚本报错',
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
            'native inspect INPUT',
            'native audit INPUT',
            'native plan INPUT --spec PATCH.json --out PLAN.json',
            'native apply INPUT --plan PLAN.json --out EDITED.gil',
            'native diff INPUT EDITED.gil',
            'level scripts INPUT --out DIR',
            'level graphs INPUT',
        ],
        'mcp': [
            'project_inspect',
            'native_inspect',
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
            'assets batch preview SPEC.json --out DIR',
            'assets batch generate REPORT.json --out DIR',
            'assets fit SOURCE.png --spec SPEC.json --out DIR',
            'assets check INPUT',
            'assets diff BEFORE AFTER',
            'assets import-gia INPUT --spec SPEC.json --out DIR',
            'assets ui-gia SHAPES.json --out DIR',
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
        'label': '检查界面交互或联合模拟',
        'steps': ['绑定实际脚本、模板或联合模拟配置', '说明画面、断言、日志及观察范围'],
        'cli': [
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
        'label': '检查存储配置并生成读写逻辑',
        'steps': ['在既有关卡定位存储模板、槽位及引用', '核对字段、版本与读写双方', '需要生成时使用存储配置或制作任务'],
        'cli': [
            'storage inspect INPUT',
            'storage build SPEC.json --out DIR',
            'produce JOB.json --out DIR',
        ],
        'mcp': ['project_inspect', 'produce'],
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
LEGACY_OWNERS={
    'qianxing-multiplayer':'multiplayer','qianxing-animation':'animation',
    'qianxing-gil-assembly-pipeline':'gil-assembly','generated-lua-catalog-merge':'catalog-merge',
    'qianxing-release-integrity-triage':'diagnosis'}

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
    if owner=='client-controls-lua':return {'kind':'domain','id':'client','skills':[DOMAINS['client']]}
    # Saved workflow records can use the earlier domain owners.
    skill = 'miliastra-' + owner.removeprefix('qianxing-') if isinstance(owner,str) and owner.startswith('qianxing-') else owner
    if skill in DOMAINS.values():return {'kind':'domain','id':next(k for k,v in DOMAINS.items()if v==skill),'skills':[skill]}
    workflow=LEGACY_OWNERS.get(owner,owner)
    if workflow in WORKFLOWS:
        return {'kind':'workflow','id':workflow,'skills':list(dict.fromkeys(DOMAINS[d] for d in WORKFLOWS[workflow]['domains']))}
    if owner in OWNERS:return {'kind':'capability','id':owner,'skills':list(dict.fromkeys(DOMAINS[d] for d in OWNERS[owner]))}
    raise ValueError('Unknown workflow owner: '+str(owner))

def describe():
    from capabilities import CAPABILITIES,SUPPORT
    if set(CAPABILITIES)!=set(OWNERS):raise ValueError('Capability ownership registration differs')
    return {'schema':1,'domains':DOMAINS,'domain_tools':DOMAIN_TOOLS,'task_entrypoints':TASK_ENTRYPOINTS,
            'shared_tools':['knowledge','diagnose','logs','doctor','capabilities','produce','workflow','experiment','beyond','mcp'],
            'workflows':WORKFLOWS,'legacy_owners':LEGACY_OWNERS,
            'capabilities':{key:{'domains':list(OWNERS[key]),'entry':'scripts/'+entry,'guide':guide,
                                 'operations':SUPPORT[key].get('operations',[])}for key,(entry,guide)in CAPABILITIES.items()},
            'scope':'implementation and task ownership only; no execution or host evidence'}
