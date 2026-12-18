"""Official MCP SDK stdio adapter for the shared fixed-operation bridge."""
from importlib.metadata import version
import asyncio
import json
from typing import Annotated, Any, Literal
from mcp import types
from mcp.server import MCPServer
from mcp.server.mcpserver import Context
from mcp.server.mcpserver.exceptions import ToolError
from mcp.shared.exceptions import MCPError
from pydantic import BaseModel, ConfigDict, Field, StrictInt
from authoring_io import DiagnosticError, PLUGIN, read_json
from miliastra.mcp.bridge import BUILTIN_OPERATIONS
from runtime_policy import REQUIREMENTS


READ_ONLY = types.ToolAnnotations(readOnlyHint=True, openWorldHint=False)
NEW_OUTPUT = types.ToolAnnotations(readOnlyHint=False, destructiveHint=False, openWorldHint=False)
MAY_DOWNLOAD = types.ToolAnnotations(readOnlyHint=False, destructiveHint=False, openWorldHint=True)

InputChecksum = Annotated[str, Field(description='input 文件的 SHA-256 校验值，用 64 个小写十六进制字符。')]
OptionalInputChecksum = Annotated[
    str | None, Field(description='input 文件的 SHA-256 校验值。省略时由工具计算。')
]
SpecChecksum = Annotated[str, Field(description='spec 文件的 SHA-256 校验值，用 64 个小写十六进制字符。')]
OptionalSpecChecksum = Annotated[str | None, Field(description='spec 文件的 SHA-256 校验值。')]
TargetVersion = Annotated[str, Field(description='要查阅或面向的千星奇域版本。')]
TargetMode = Annotated[str, Field(description='目标模式，可用 classic 或 beyond。')]
OutputDirectory = Annotated[str, Field(description='已授权输出目录下的新目录名或绝对路径。')]
PreviousKit = Annotated[str | None, Field(description='模板升级时工程创建所用的原版 kit.json。')]
NextKit = Annotated[str | None, Field(description='版本比较或升级的目标 kit.json。')]
PreviousDigest = Annotated[str | None, Field(description='原版模板文件的 SHA-256。应用升级时必填。')]
NextDigest = Annotated[str | None, Field(description='目标模板文件的 SHA-256。应用升级时必填。')]
AssetRender = Annotated[bool, Field(description='运行本次生成的挂载 Lua，把素材实际绘制的画面直接返回对话。首次渲染可能下载画布依赖。')]


class ClientGame(BaseModel):
    model_config = ConfigDict(extra='forbid')

    kit: Annotated[str | dict | None, Field(description='starter=kit 时选择 starter_kits 中的版本，如 progress@1，或提供含 recipes、instances、界面、Lua 和用例的完整模板对象。')] = None
    defaults: Annotated[dict | None, Field(description='从模板新建时按类型和版本配置工程默认参数。用 edits 配置实例覆盖和绑定。')] = None
    wiring: Annotated[dict | None, Field(description='完整手写入口依赖。required、optional 指定实例，links 以 from、to、reason 描述基础行为的联动。trace 开启已声明动作的规则观察。')] = None
    regressions: Annotated[dict | None, Field(description='独立回归用例全集。每条含 events 和非空 asserts。binding 指定实例与角色。文字预期可用 expected_from 引用整数参数。decision 核对指定动作第几次接受或拒绝。')] = None
    additional_regressions: Annotated[dict | None, Field(description='从复盘页追加新的命名回归用例。续改时保留原有用例，标识不能重复。')] = None
    components: Annotated[dict | None, Field(description='instances 按实例名配置 type、overrides 和 controls。compositions 声明 parameters、members 和可选 lua。definitions 和组合可用 interface 声明 actions、reset 及 startup 角色。defaults 设置工程默认值。')] = None
    edits: Annotated[dict | None, Field(description='按实例名提供 add、remove=true、新参数 set 或恢复列表 reset。组合用 members 按成员名传 set、reset，用 bind 指定控件名，unbind 列出恢复默认绑定的角色。')] = None
    base_script_sha256: Annotated[str | None, Field(description='复盘页导出的参数修改或新增用例附带组件脚本摘要，须与续改工程匹配。')] = None
    id: Annotated[str | None, Field(description='新玩法的唯一标识，以英文字母开头，可含字母、数字、连字符和下划线。')] = None
    lua: Annotated[str | None, Field(description='按玩法编写的完整千星客户端 Lua。自定义玩法通过 TEMPLATES[名称] 取得本工程的控件模板索引。')] = None
    templates: Annotated[list[dict] | None, Field(description='游戏要使用的界面控件模板。每项含唯一 name、kind（text、area、image 或 container）和可选 size=[宽,高]。')] = None
    case: Annotated[dict | None, Field(description='实际操作与验收条件。填写 qxqy-autotest 的 events 和非空 asserts，检查本轮玩法结果。')] = None
    render_checks: Annotated[list[dict] | None, Field(description='可选画面检查，每项给出控件 name 与期望的 text、width 或 height。')] = None
    canvas: Annotated[Literal['pc-16-9', 'mobile-16-9'] | None, Field(description='试玩画布预设。新建默认 pc-16-9，续改时保留上版设置。')] = None


class ControlContext(BaseModel):
    model_config = ConfigDict(extra='forbid')

    screen_used: Annotated[StrictInt, Field(ge=0, description='目标玩家同屏已占用的控件数，包含现有界面。')]
    screen_budget: Annotated[StrictInt | None, Field(ge=0, description='整个界面的自定总预算，可低于官方单屏上限。')] = None
    group_used: Annotated[StrictInt | None, Field(ge=0, description='若写入同一个界面控件组，填写该组已占用的控件数。')] = None
    reserve: Annotated[StrictInt, Field(ge=0, description='为其他界面内容预留的控件数。')] = 0
    instances: Annotated[StrictInt, Field(ge=1, description='目标玩家同屏同时显示几份此素材。')] = 1


def _preview_result(response, *, summary=None, error_on_failure=True, images_first=False):
    previews = response.get('result', {}).pop('_inline_previews', [])
    json_text = types.TextContent(type='text', text=json.dumps(response, ensure_ascii=False))
    content = [] if summary or images_first else [json_text]
    for preview in previews:
        content.extend([
            types.TextContent(type='text', text=preview['caption']),
            types.ImageContent(type='image', mime_type='image/png', data=preview['data']),
        ])
    if summary:
        content.append(types.TextContent(type='text', text=summary))
    if summary or images_first:
        content.append(json_text)
    return types.CallToolResult(
        content=content, structured_content=response, is_error=error_on_failure and response['status'] == 'failed',
    )


def _asset_delivery_result(response, preview):
    summary = None
    if preview and response['status'] == 'failed':
        reasons = [row['message'] for row in response.get('diagnostics', [])]
        summary = '素材预览失败。' + '\n'.join(reasons or [response.get('error', '请查看生成报告。')])
    return _preview_result(response, images_first=preview, summary=summary)


def server(bridge):
    if version('mcp')!=REQUIREMENTS['mcp']:raise ValueError('MCP service requires pinned mcp=='+REQUIREMENTS['mcp'])
    app = MCPServer('Miliastra Wonderland', version=read_json(PLUGIN / 'plugin.json')['version'])
    async def call(operation,ctx,**args):
        try:
            args = {k: v for k, v in args.items() if v is not None}
            roots = ()
            roots_error = None
            needs_workspace = operation == 'doctor' or operation not in BUILTIN_OPERATIONS or 'catalogue' in args
            if needs_workspace and not bridge.project and ctx.session.check_client_capability(
                    types.ClientCapabilities(roots=types.RootsCapability())):
                try:
                    listed = await asyncio.wait_for(ctx.session.list_roots(), 5)
                    roots = tuple(str(root.uri) for root in listed.roots)
                except (MCPError, TimeoutError) as exc:
                    unsupported = isinstance(exc, MCPError) and exc.code == types.METHOD_NOT_FOUND
                    if operation != 'doctor' and not unsupported:
                        raise DiagnosticError('mcp.roots_unavailable', '无法读取客户端的工程目录。请重新打开并授权实际工程目录后重试。',
                                              phase=operation, detail=str(exc) or 'Roots request timed out') from exc
                    roots_error = str(exc) or 'Roots request timed out'
            response = await bridge.call(operation, args, ctx.report_progress, roots=roots)
            if operation == 'doctor' and roots_error and 'result' in response:
                response['result']['project_context']['roots_error'] = roots_error
            return response
        except DiagnosticError as exc:
            raise ToolError(json.dumps({'error':str(exc),'diagnostics':exc.diagnostics},ensure_ascii=False)) from exc
        except (ValueError,OSError) as exc:
            raise ToolError(str(exc)) from exc

    @app.tool(structured_output=True, annotations=READ_ONLY)
    async def api_lookup(
        symbol: Annotated[str, Field(description='API 正式名称、英文片段或中文用途。')],
        ctx: Context,
        version: Annotated[str | None, Field(description='可选的目标平台版本，用于选择对应的官方用法依据。')] = None,
    ) -> dict[str, Any]:
        """查客户端 Lua API 签名。已核对的成员给出官方用法、章节和来源版本。"""
        return await call('api_lookup',ctx,symbol=symbol,version=version)
    @app.tool(structured_output=True, annotations=READ_ONLY)
    async def diagnose(
        spec: Annotated[str, Field(description='诊断清单或平台配置 JSON 的路径。')],
        ctx: Context,
        sha256: OptionalSpecChecksum = None,
    ) -> dict[str, Any]:
        """检查工程文件，或直接用平台配置检查目标版本和模式的官方规则。"""
        return await call('diagnose',ctx,spec=spec,sha256=sha256)
    @app.tool(structured_output=True, annotations=READ_ONLY)
    async def doctor(ctx: Context) -> dict[str, Any]:
        """检查插件依赖、加载版本和已绑定的工程目录。"""
        return await call('doctor',ctx)
    @app.tool(structured_output=True, annotations=READ_ONLY)
    async def capabilities(ctx: Context) -> dict[str, Any]:
        """查看插件版本、任务分组和可用工具。详细验证报告见返回的 CLI 命令。"""
        return await call('capabilities',ctx)
    @app.tool(structured_output=True, annotations=MAY_DOWNLOAD)
    async def project_kit(
        input: Annotated[str, Field(description='当前组件工程的 job.json 路径。')],
        output: OutputDirectory,
        ctx: Context,
        sha256: OptionalInputChecksum = None,
        selection: Annotated[dict | None, Field(description='省略时生成离线选择页和清单。保存时提交调整后的完整 selection，保留 expected_files，按实例选择组合、默认值、绑定、入口和回归用例。')] = None,
        spec: Annotated[str | None, Field(description='可直接提供离线选择页导出的清单 JSON 文件路径，与 selection 二选一。')] = None,
        spec_sha256: OptionalSpecChecksum = None,
    ) -> dict[str, Any]:
        """从组件工程提取 Starter Kit。保存前在临时新工程运行可信的 Lua 和回归用例，首次可能下载画布依赖。

        使用新的输出目录。只需 kit.json 即可复用，把 start_arguments 和新 output 交给 project_start。
        """
        return await call('project_kit', ctx, input=input, output=output, sha256=sha256, selection=selection,
                          spec=spec, spec_sha256=spec_sha256)

    @app.tool(structured_output=True, annotations=NEW_OUTPUT)
    async def project_start(
        output: OutputDirectory,
        ctx: Context,
        starter: Annotated[Literal['custom', 'board', 'components', 'kit'], Field(description='kit 用模板生成独立组件工程，components 直接装配行为，custom 创建普通玩法，board 体验井字棋样例。')] = 'custom',
        game: Annotated[ClientGame | None, Field(description='模板只需指定 kit，可改 id、defaults 和 edits。普通新建填 id、lua、templates、case，组件另填 components.instances。后续沿用 revision_arguments。')] = None,
        spec: Annotated[str | None, Field(description='starter=kit 可用 project_kit 返回的 kit.json 及 sha256 新建。续改时使用 revision_arguments 返回的原工程 job.json。')] = None,
        sha256: OptionalSpecChecksum = None,
        expected_files: Annotated[dict[str, str] | None, Field(description='上一轮 revision_arguments 返回的完整文件名和 SHA-256，组件工程包含生成的脚本。')] = None,
        before: PreviousKit = None,
        before_sha256: PreviousDigest = None,
        other: NextKit = None,
        other_sha256: NextDigest = None,
    ) -> dict[str, Any]:
        """根据需求创建可试玩的客户端界面玩法，或按 revision_arguments 另存修改。用返回的 produce_arguments 生成关卡与预览。

        模板升级时先用 project_inspect 的 upgrade 范围核对冲突，再使用返回的 start_arguments 和新 output。
        同时打开多个工程时，新建用 doctor 的 project_context.output_roots 选定工程，output 填该输出根下新目录的绝对路径。
        """
        return await call('project_start', ctx, starter=starter, output=output, spec=spec, sha256=sha256,
                          expected_files=expected_files, game=game.model_dump(exclude_none=True) if game else None,
                          before=before, before_sha256=before_sha256, other=other, other_sha256=other_sha256)
    @app.tool(structured_output=True, annotations=READ_ONLY)
    async def docs_search(
        version: TargetVersion,
        query: Annotated[str, Field(description='中文提问、术语、文档 ID 或奇匠学院文章链接。')],
        ctx: Context,
    ) -> dict[str, Any]:
        """查询随包规则要点及官方链接。结果标为 index_only 时需查原文，无法访问时说明未查到规则依据。"""
        return await call('docs_search',ctx,version=version,query=query)
    @app.tool(structured_output=True, annotations=READ_ONLY)
    async def nodes_lookup(
        ctx: Context,
        query: Annotated[str, Field(description='节点名称、调用名称或端口关键词。留空列出节点。')] = '',
        scope: Annotated[str, Field(description='节点作用域，all 为全部，client 为客户端，server 为服务端。')] = 'all',
        limit: Annotated[StrictInt, Field(description='最多返回的节点数，范围 1 到 100。')] = 20,
    ) -> dict[str, Any]:
        """查节点签名和端口。需要确认平台版本时，读取结果中该节点的 port_evidence。"""
        return await call('nodes_lookup',ctx,query=query,scope=scope,limit=limit)
    @app.tool(structured_output=True, annotations=READ_ONLY)
    async def graph_check(
        input: Annotated[str, Field(description='待检查的节点图或复合节点定义 .py 文件。')],
        ctx: Context,
        sha256: OptionalInputChecksum = None,
        job: Annotated[str | None, Field(description='可选的图构建配置或制作任务 JSON，用于读取工程声明。')] = None,
        job_sha256: Annotated[str | None, Field(description='job 文件的 SHA-256 校验值。')] = None,
        bindings: Annotated[str | None, Field(description='具名对象绑定配置 JSON 路径。')] = None,
        bindings_sha256: Annotated[str | None, Field(description='bindings 文件的 SHA-256 校验值。')] = None,
    ) -> dict[str, Any]:
        """检查 Graph Code 源文件及工程声明，返回诊断和实际读取文件的校验值。"""
        return await call('graph_check',ctx,input=input,sha256=sha256,job=job,job_sha256=job_sha256,
                          bindings=bindings,bindings_sha256=bindings_sha256)

    @app.tool(structured_output=True, annotations=NEW_OUTPUT)
    async def graph_build(
        spec: Annotated[str, Field(description='单个节点图 .py，或声明多图、复合节点库等依赖的 schema 1 构建配置 JSON。若填写 formats，使用 ["gia"]。')],
        output: OutputDirectory,
        ctx: Context,
        sha256: Annotated[str | None, Field(description='spec 文件的 SHA-256 校验值。省略时由工具计算。')] = None,
    ) -> dict[str, Any]:
        """编译独立 GIA。按输出文件返回回读到的图名、图 ID 和节点数。

        使用可信的工程源文件和静态信号声明。要加入已有 GIL，先将生成的 GIA
        作为 native_plan 中 append_graph 操作的 source，并允许顶层字段 10。
        """
        return await call('graph_build', ctx, spec=spec, output=output, sha256=sha256)
    @app.tool(structured_output=True, annotations=READ_ONLY)
    async def resources_lookup(
        version: TargetVersion,
        ctx: Context,
        query: Annotated[str, Field(description='资源名称、编号或分类关键词。')] = '',
        mode: TargetMode = 'beyond',
        limit: Annotated[int, Field(description='最多返回的资源数，范围 1 到 100。')] = 20,
        catalogue: Annotated[str | None, Field(description='补充查询的本地资源目录 JSON 路径。')] = None,
        catalogue_sha256: Annotated[str | None, Field(description='catalogue 文件的 SHA-256 校验值。')] = None,
        resource_type: Annotated[str | None, Field(description='资源类型，例如 model、sound、effect 或 image。')] = None,
    ) -> dict[str, Any]:
        """按目标版本和模式查询模型、模板、音效或特效。可读取额外的本地资源目录。"""
        return await call('resources_lookup',ctx,version=version,query=query,mode=mode,limit=limit,
                          catalogue=catalogue,catalogue_sha256=catalogue_sha256,resource_type=resource_type)
    @app.tool(structured_output=True, annotations=READ_ONLY)
    async def native_inspect(
        input: Annotated[str, Field(description='待查看的 GIL 或 GIA 文件路径。')],
        ctx: Context,
        sha256: OptionalInputChecksum = None,
    ) -> dict[str, Any]:
        """读取原生文件中的对象和声明，并返回文件校验值。"""
        return await call('native_inspect',ctx,input=input,sha256=sha256)

    @app.tool(structured_output=True, annotations=NEW_OUTPUT)
    async def scene_preview(
        input: Annotated[str, Field(description='场景草案 JSON 或当前布局 GIL 文件路径。')],
        output: OutputDirectory,
        ctx: Context,
        before: Annotated[str | None, Field(description='可选的旧版布局 GIL 路径，用于对比。')] = None,
        sha256: OptionalInputChecksum = None,
        before_sha256: Annotated[str | None, Field(description='before 文件的 SHA-256 校验值。')] = None,
    ) -> Annotated[types.CallToolResult, dict[str, Any]]:
        """将场景草案或 GIL 布局画成俯视图和侧视图，另存图片和报告。可按同一比例对比旧版布局。

        先展示附带的图，再说明检查结果和下一步。
        """
        response = await call('scene_preview', ctx, input=input, output=output, before=before,
                              sha256=sha256, before_sha256=before_sha256)
        summary = None
        if response['status'] == 'passed':
            count = response['result']['objects']
            summary = f'布局预览已生成，报告记录了 {count} 个已定位对象。请核对点位和轮廓后再继续调整。'
        return _preview_result(response, summary=summary, error_on_failure=False)

    @app.tool(structured_output=True, annotations=NEW_OUTPUT)
    async def scene_catalogue(
        input: Annotated[str, Field(description='用于见证布景模板的 GIL 或 GIA 样本路径。')],
        version: TargetVersion,
        mode: TargetMode,
        output: OutputDirectory,
        ctx: Context,
        sha256: OptionalInputChecksum = None,
    ) -> dict[str, Any]:
        """从选定的原生样本提取静态布景模板，保存模板目录和来源依据。"""
        return await call('scene_catalogue',ctx,input=input,sha256=sha256,version=version,mode=mode,output=output)

    @app.tool(structured_output=True, annotations=NEW_OUTPUT)
    async def scene_build(
        spec: Annotated[str, Field(description='绑定布局与已见证模板 ID 的布景配置 JSON 路径。')],
        sha256: SpecChecksum,
        output: OutputDirectory,
        ctx: Context,
    ) -> dict[str, Any]:
        """按照布景配置导出独立静态 GIA。"""
        return await call('scene_build',ctx,spec=spec,sha256=sha256,output=output)

    @app.tool(structured_output=True, annotations=NEW_OUTPUT)
    async def asset_preview(
        input: Annotated[str, Field(description='PNG 图片或素材图形源 JSON（schema=1、size、shapes）的路径。')],
        output: OutputDirectory,
        ctx: Context,
        sha256: OptionalInputChecksum = None,
        target: Annotated[Literal['rectangles', 'text', 'compare'] | None, Field(description='compare 在一份报告中比较图片与文本模板。已有白色图片模板选 rectangles，已有文本框选 text。省略沿用图片模板。')] = None,
        max_bytes: Annotated[StrictInt | None, Field(ge=1, description='每个文本框的 UTF-8 字节预算，颜色标签也计入。按目标工程限制填写，控件数随拆分变化。')] = None,
        max_controls: Annotated[StrictInt | None, Field(ge=0, description='每份素材可使用的控件上限。剩余额度为零时填 0。')] = None,
        control_context: Annotated[ControlContext | None, Field(description='按当前界面用量推算每份素材预算。与 max_controls 同时填写时取较小值。')] = None,
        step: Annotated[StrictInt | None, Field(description='采样步长。省略时优先使用原尺寸，大图自动缩到网格上限。')] = None,
        display: Annotated[list[StrictInt] | None, Field(min_length=2, max_length=2, description='在界面中显示的 [宽, 高]，用于预览、误差比较和生成挂载脚本。')] = None,
        alpha_min: Annotated[StrictInt | None, Field(ge=1, le=255, description='显式裁剪低于该 Alpha 的像素（1–255）。省略时传统网格以 128 为阈值，RGBA 候选保留半透明细节。')] = None,
    ) -> types.CallToolResult:
        """按目标尺寸并排展示原图、首选图元及更省控件的方案。省控件方案优先在至少节省四分之一的可用候选中选误差最低者。"""
        response = await call('asset_preview', ctx, input=input, output=output, sha256=sha256, target=target, max_bytes=max_bytes,
                              max_controls=max_controls, step=step, display=display, alpha_min=alpha_min,
                              control_context=control_context.model_dump(exclude_none=True) if control_context else None)
        return _preview_result(response, images_first=True)

    @app.tool(structured_output=True, annotations=MAY_DOWNLOAD)
    async def asset_generate(
        input: Annotated[str, Field(description='与试算报告绑定的 PNG 或素材图形源 JSON 路径。')],
        sha256: Annotated[str, Field(description='asset_preview 返回的 inputs_sha256.input。')],
        report: Annotated[str, Field(description='试算输出中的 report.json 路径。')],
        report_sha256: Annotated[str, Field(description='asset_preview 返回的 outputs_sha256["report.json"]。')],
        candidate: Annotated[str, Field(description='试算报告中的候选名称。')],
        output: OutputDirectory,
        ctx: Context,
        template_index: Annotated[StrictInt | None, Field(ge=1, le=2147483647, description='当前关卡的图片或文本框模板索引，用于生成可挂载的 Lua。查看成品预览时须填写。')] = None,
        preview: AssetRender = False,
    ) -> types.CallToolResult:
        """生成选定的素材，保存图元数据和参考图。带模板索引和 preview=true 时，直接展示挂载后的素材。"""
        response = await call('asset_generate', ctx, input=input, sha256=sha256, report=report,
                              report_sha256=report_sha256, candidate=candidate, output=output,
                              template_index=template_index, preview=preview)
        return _asset_delivery_result(response, preview)

    @app.tool(structured_output=True, annotations=MAY_DOWNLOAD)
    async def asset_fit(
        input: Annotated[str, Field(description='图片、基础图形 JSON 或分层清单。清单可混用 PNG、基础图形与 GEIMG v1 图元；PNG 和基础图形层可设 render="rgba-rows"。')],
        spec: Annotated[str, Field(description='设定拟合参数、控件预算和可选挂载目标的 JSON 路径。')],
        output: OutputDirectory,
        ctx: Context,
        sha256: OptionalInputChecksum = None,
        spec_sha256: OptionalSpecChecksum = None,
        resume: Annotated[str | None, Field(description='从此前拟合继续计算所用的检查点路径。')] = None,
        resume_sha256: Annotated[str | None, Field(description='resume 文件的 SHA-256 校验值。')] = None,
        initial: Annotated[str | None, Field(description='只复用图元作为初始形状的检查点路径。与 resume 二选一。')] = None,
        initial_sha256: Annotated[str | None, Field(description='initial 文件的 SHA-256 校验值。')] = None,
        steps: Annotated[StrictInt | None, Field(description='本次拟合最多执行的步数。')] = None,
        preview: AssetRender = False,
    ) -> types.CallToolResult:
        """在整图预算内拟合素材、接入 GEIMG 图层并生成可播放平移动画的挂载 Lua。

        对于绑定 GIL 的挂载，用 result.mount.gil_binding.control_guid 定位 native_plan
        的 bind_client_lua 目标。source 和 fit_catalog 使用输出目录内的 mounted.lua 和
        catalog.json。配置 mount 并设 preview=true 时，直接展示挂载脚本绘制的素材。
        """
        response = await call('asset_fit',ctx,input=input,spec=spec,output=output,sha256=sha256,
                              spec_sha256=spec_sha256,resume=resume,resume_sha256=resume_sha256,
                              initial=initial,initial_sha256=initial_sha256,steps=steps,preview=preview)
        return _asset_delivery_result(response, preview)

    @app.tool(structured_output=True, annotations=READ_ONLY)
    async def native_audit(
        input: Annotated[str, Field(description='待审计的原生文件路径。')],
        ctx: Context,
        sha256: OptionalInputChecksum = None,
    ) -> dict[str, Any]:
        """只读审计原生文件中的类型和引用，返回检查结果。

        advisories 列出不影响 status 的提示：未声明或未使用的图变量、只发不收的信号、
        未调用或循环调用的复合节点等；limits 给出编辑器上限余量。
        """
        return await call('native_audit',ctx,input=input,sha256=sha256)
    @app.tool(structured_output=True, annotations=READ_ONLY)
    async def project_inspect(
        input: Annotated[str, Field(description='待查看的 GIL、GIA、工程索引配置、源工程 job.json、组件库目录或旧版模板文件。')],
        ctx: Context,
        sha256: OptionalInputChecksum = None,
        selector: Annotated[dict[str, str | StrictInt] | None, Field(description='定位已知对象的选择器。与 query 二选一。')] = None,
        transitive: Annotated[bool | None, Field(description='给出 selector 时，可包含间接引用。')] = None,
        scope: Annotated[Literal['scene', 'gameplay', 'source', 'library', 'kit', 'upgrade'] | None, Field(description='scene 查场景，gameplay 查玩法，source 读工程。library 检索 input 目录，kit 比较 input 与 other 模板，upgrade 按 input 工程、before 原版和 other 新版预检升级。')] = None,
        before: PreviousKit = None,
        before_sha256: PreviousDigest = None,
        other: NextKit = None,
        other_sha256: NextDigest = None,
        expected_files: Annotated[dict[str, str] | None, Field(description='scope=source 或 upgrade 时可核对先前 revision_arguments 中所有文件的 SHA-256。')] = None,
        composition: Annotated[str | None, Field(description='scope=source 时可按类型和版本提取组合。recipe 包含组合及用到的自定义定义，用于其他工程。与 summary 互斥。')] = None,
        summary: Annotated[bool, Field(description='返回工程概览。与 query 互斥。')] = False,
        query: Annotated[str | None, Field(description='用对象名或关键词查找工程对象。')] = None,
        kind: Annotated[str | None, Field(description='给出 query 时，按对象类型筛选。')] = None,
        limit: Annotated[StrictInt | None, Field(description='给出 query 时，限制返回的对象数。')] = None,
    ) -> dict[str, Any]:
        """查看工程与对象引用，检索本地组件库，比较模板或预览升级。检索和比较不会执行模板 Lua。"""
        return await call('project_inspect',ctx,input=input,sha256=sha256,selector=selector,transitive=transitive,
                          scope=scope,summary=summary,query=query,kind=kind,limit=limit,expected_files=expected_files,
                          composition=composition, before=before, before_sha256=before_sha256,
                          other=other, other_sha256=other_sha256)
    @app.tool(structured_output=True, annotations=READ_ONLY)
    async def client_check(
        input: Annotated[str, Field(description='待检查的 Lua 源文件或包含 Lua 的 GIL 路径。')],
        ctx: Context,
        sha256: OptionalInputChecksum = None,
        contract: Annotated[str | None, Field(description='可选的客户端 API 检查约定 JSON 路径。')] = None,
        contract_sha256: Annotated[str | None, Field(description='contract 文件的 SHA-256 校验值。')] = None,
        mapping: Annotated[str | None, Field(description='GIL 内要检查的 Lua 映射名称。')] = None,
        check_api: Annotated[bool, Field(description='同时按随包 API 签名检查调用，动态类型会标为待确认。')] = False,
        check_types: Annotated[bool, Field(description='同时用本机的 lua-language-server 按随包类型注解检查参数类型、拼错的方法和未定义变量；结果仅供参考，不影响检查结论。')] = False,
        source_map: Annotated[str | None, Field(description='装配生成的 source-map.json，用于定位原始 Lua 片段。')] = None,
        source_map_sha256: Annotated[str | None, Field(description='source_map 文件的 SHA-256 校验值。')] = None,
    ) -> dict[str, Any]:
        """定位 Lua 或关卡内脚本的语法错误，按需检查 API 调用并定位回原始片段。"""
        return await call('client_check',ctx,input=input,sha256=sha256,contract=contract,
                          contract_sha256=contract_sha256,mapping=mapping,check_api=check_api,
                          check_types=check_types,source_map=source_map,source_map_sha256=source_map_sha256)
    @app.tool(structured_output=True, annotations=MAY_DOWNLOAD)
    async def produce(
        spec: Annotated[str, Field(description='描述制作步骤及输入文件的任务配置 JSON 路径。')],
        sha256: SpecChecksum,
        output: OutputDirectory,
        ctx: Context,
        summary: Annotated[bool, Field(description='只返回制作概览，详细报告仍保存到输出目录。')] = False,
    ) -> Annotated[types.CallToolResult, dict[str, Any]]:
        """按可信的任务配置制作产物并另存。提交前取消会停止交付。

        continuation 给出原制作配置、读取的工程输入与交付关卡，供下一轮修改。任务已生成画面时会附图，
        并标明其来自本次关卡或独立场景。首次渲染可能下载依赖。信号和结构体使用静态声明。
        交付到已发布关卡时，改动存档模板或结构体可能让老玩家读档重置，交付前先向创作者说明。
        """
        response = await call('produce', ctx, spec=spec, sha256=sha256, output=output, summary=summary)
        return _preview_result(response, images_first=True, error_on_failure=False)
    @app.tool(structured_output=True, annotations=NEW_OUTPUT)
    async def native_apply(
        input: Annotated[str, Field(description='审阅修改计划时使用的基底 GIL 路径。')],
        sha256: InputChecksum,
        plan: Annotated[str, Field(description='已审阅的 plan.json 路径。')],
        plan_sha256: Annotated[str, Field(description='已审阅的 plan.json 的 SHA-256 校验值。')],
        output: OutputDirectory,
        ctx: Context,
    ) -> dict[str, Any]:
        """确认修改计划后另存 GIL。返回实际变更、磁盘副本的 SHA-256 校验值、变化字段和已识别引用的检查结果。"""
        return await call('native_apply',ctx,input=input,sha256=sha256,plan=plan,plan_sha256=plan_sha256,output=output)
    @app.tool(structured_output=True, annotations=READ_ONLY)
    async def native_diff(
        input: Annotated[str, Field(description='作为基准比较的原生文件路径。')],
        other: Annotated[str, Field(description='与基准比较的另一份原生文件路径。')],
        ctx: Context,
        sha256: OptionalInputChecksum = None,
        other_sha256: Annotated[str | None, Field(description='other 文件的 SHA-256 校验值。')] = None,
        allowed_top_level_fields: Annotated[list[StrictInt] | None, Field(description='可变化的顶层字段编号。其余字节纳入保护校验。')] = None,
    ) -> dict[str, Any]:
        """比较两份原生文件，可检查允许范围外的字节是否原样保留。"""
        return await call('native_diff',ctx,input=input,sha256=sha256,other=other,other_sha256=other_sha256,
                          allowed_top_level_fields=allowed_top_level_fields)
    @app.tool(structured_output=True, annotations=NEW_OUTPUT)
    async def native_plan(
        input: Annotated[str, Field(description='用于生成修改计划的基底 GIL 路径。')],
        sha256: InputChecksum,
        output: OutputDirectory,
        ctx: Context,
        patch: Annotated[dict[str, Any] | None, Field(description='直接提供的 schema 2 修改配置。与 spec 二选一。')] = None,
        spec: Annotated[str | None, Field(description='schema 2 修改配置 JSON 路径，须同时提供 spec_sha256。')] = None,
        spec_sha256: OptionalSpecChecksum = None,
        summary: Annotated[bool, Field(description='返回计划概览，完整计划仍保存到输出目录。')] = False,
    ) -> dict[str, Any]:
        """预演 GIL 修改并生成待审计划。向创作者说明目标、预期变动及影响范围，等确认后使用 result.apply_arguments 并指定新的输出目录调用 native_apply。

        将已试玩的客户端原型接入已有 GIL 时，patch 可传 schema=2 与 prototype。
        prototype 取上次制作的 integration_report 路径（report）和 sha256，并指定目标 mount_guid。
        单独追加界面也可用 append_client_ui 传原始 Lua、templates 与 templates_as。
        这类操作和 bind_client_lua 都允许顶层字段 [9, 50]。为拟合素材的 bind_client_lua
        提供 control_guid、source、含 .lua 的 mapping 及 fit_catalog。control_guid 取自
        result.mount.gil_binding。审阅 result.difference 后再应用计划。
        计划改动已发布关卡的存档模板或结构体时，可能让老玩家读档重置，先向创作者说明受影响的字段。
        """
        return await call('native_plan',ctx,input=input,sha256=sha256,output=output,patch=patch,spec=spec,spec_sha256=spec_sha256,summary=summary)
    @app.tool(structured_output=True, annotations=MAY_DOWNLOAD)
    async def simulate(
        spec: Annotated[str, Field(description='Lua 或 GIL 可直接检查启动。联合模拟或界面预览使用对应的场景配置 JSON。')],
        sha256: SpecChecksum,
        output: OutputDirectory,
        ctx: Context,
        preview: Annotated[bool, Field(description='在插件中运行挂载的客户端 Lua，生成界面预览并返回图片。')] = False,
        mapping: Annotated[str | None, Field(description='直接检查 GIL 启动时选定的脚本映射名称。')] = None,
        recording: Annotated[str | None, Field(description='可选的桌面试玩 recording.json。用 preview=true 和本轮预览配置重放。')] = None,
        recording_sha256: Annotated[str | None, Field(description='recording 文件的 SHA-256，提供记录时必填。')] = None,
        compare: Annotated[bool, Field(description='允许在相同画布上对照新版产物。默认严格匹配原版。')] = False,
    ) -> Annotated[types.CallToolResult, dict[str, Any]]:
        """直接运行 Lua 或 GIL 脚本的离线启动检查，或按场景配置运行联合模拟。preview=true 时按预览配置绘制界面，可能下载渲染依赖。

        先展示附带的图，再说明检查结果或失败原因和下一步。失败时也可能附图，是否通过看 status。
        """
        response = await call('simulate', ctx, spec=spec, sha256=sha256, output=output, preview=preview,
                              mapping=mapping, recording=recording, recording_sha256=recording_sha256, compare=compare)
        summary = None
        if recording and response['status'] == 'passed':
            result = response['result']
            difference = result['first_difference']
            detail = (f"首处差异在 {difference['at']:.3f} 秒。" if difference else '关键帧未发现画面、控件文字或按下目标差异。')
            if (difference and 'control_text' in difference['fields'] and result['original']['image']
                    and result['original']['image'] == result['observation']['image']):
                detail += '两版控件文字不同，截图相同，请检查文字是否被裁剪或遮挡。'
            target = result['first_target_difference']
            if target and target != difference:
                detail += f"首次按下目标变化在 {target['at']:.3f} 秒。"
            if scope := result.get('component_scope'):
                if scope['status'] == 'not_comparable':
                    detail += scope['reason']
                else:
                    detail += '按实例比较已绑定控件和已报告的动作。'
                    if scope['targets']:
                        detail += '参数生效值有变化的实例为 ' + '、'.join(scope['targets']) + '。'
                    elif scope['changes'] or scope.get('composition_changes'):
                        detail += '参数来源或默认值有调整，生效值保持不变。'
                    if scope['outside']:
                        detail += '另有控件变化，请检查实例 ' + '、'.join(scope['outside']) + '。'
                    if scope.get('linked'):
                        detail += '声明的下游行为也有变化，实际因果待确认。' + '、'.join(scope['linked']) + '。'
                    if scope['status'] == 'within_observations':
                        detail += '这局中仅目标实例的观察结果发生变化。'
                    elif scope['status'] == 'incomplete':
                        detail += '存在未操作或无法唯一观察的实例，修改范围待确认。'
                    elif scope['status'] == 'no_effect':
                        detail += '部分参数改动未观察到差异。'
            if result.get('rules', {}).get('enabled'):
                detail += (f"共观察到 {result['rules']['observed']} 个动作，"
                           f"其中拒绝 {result['rules']['rejected']} 次。规则差异 {result['rule_difference_count']} 帧。")
                if result['rule_difference_count'] and not result['visual_difference_count']:
                    detail += '规则反馈有变化，画面与文字未发现差异。'
            summary = (f"软件复盘完成，共 {result['release_count']} 次松开、{result['mark_count']} 处标记。"
                       f"{detail}可打开输出目录的 review.html 查看。玩法结果、千星导入和游戏内表现仍待确认。")
            if suite := result.get('regressions'):
                passed = sum(row['status'] == 'passed' for row in suite['cases'])
                summary += suite.get('message') or f"本版独立回归通过 {passed} / {len(suite['cases'])}。"
        elif preview and response['status'] == 'passed':
            checks = response['result']['checks']
            labels = {'passed': '通过', 'failed': '失败', 'not_checked': '未检查'}
            results = '，'.join(f"{name}{labels[checks[key]['status']]}" for key, name in (
                ('lua', 'Lua 执行'), ('assertions', '行为断言'), ('render_assertions', '绘制断言'),
            ))
            summary = f'{results}。请核对画面后再继续调整。'
            if suite := checks.get('regressions'):
                summary += f"另有 {len(suite['cases'])} 条独立回归用例通过。"
        elif preview:
            reasons = '\n'.join(row['message'] for row in response.get('diagnostics', []))
            reasons = reasons or response.get('error', '未生成预览。')
            summary = f'预览失败。\n{reasons}\n处理报错后，用新的输出名称重试。'
        return _preview_result(response, summary=summary, error_on_failure=False)
    @app.tool(structured_output=True, annotations=NEW_OUTPUT)
    async def experiment_run(
        spec: Annotated[str, Field(description='指定 Lua 入口、种子、策略、观测指标的实验配置 JSON 路径。')],
        sha256: SpecChecksum,
        output: OutputDirectory,
        ctx: Context,
    ) -> dict[str, Any]:
        """按种子分组和策略运行离线 Lua 模拟，保存 observations.json 并返回其校验值。用例失败后仍可用报告配对比较。"""
        return await call('experiment_run',ctx,spec=spec,sha256=sha256,output=output)
    @app.tool(structured_output=True, annotations=READ_ONLY)
    async def experiment_compare(
        input: Annotated[str, Field(description='基准实验生成的 observations.json 路径。')],
        other: Annotated[str, Field(description='用于配对比较的另一份 observations.json 路径。')],
        ctx: Context,
        sha256: OptionalInputChecksum = None,
        other_sha256: Annotated[str | None, Field(description='other 文件的 SHA-256 校验值。省略时由工具读取。')] = None,
    ) -> dict[str, Any]:
        """读取两份已有观察报告，用相同种子、策略和指标配对比较，返回数值差异。"""
        return await call('experiment_compare',ctx,input=input,sha256=sha256,other=other,other_sha256=other_sha256)
    @app.tool(structured_output=True, annotations=READ_ONLY)
    async def logs_diagnose(
        spec: Annotated[str, Field(description='指定结构化 JSONL 或编辑器调试日志及关联产物的配置 JSON 路径。')],
        ctx: Context,
        sha256: OptionalSpecChecksum = None,
    ) -> dict[str, Any]:
        """分析支持的日志文件，结合产物校验值定位问题。"""
        return await call('logs_diagnose',ctx,spec=spec,sha256=sha256)
    @app.tool(structured_output=True, annotations=MAY_DOWNLOAD)
    async def verify(
        input: Annotated[str, Field(description='交付目录内的 manifest.json 路径。')],
        sha256: InputChecksum,
        ctx: Context,
        rebuild: Annotated[bool, Field(description='用可信的可移植输入在临时目录重建，并对比产物。')] = False,
        portable: Annotated[bool, Field(description='检查交付内一并保存的可移植输入。重建时设为 true。')] = False,
        trusted_inputs_sha256: Annotated[str | None, Field(description='重建时显式确认的可信输入集 SHA-256 校验值。')] = None,
        artifacts_only: Annotated[bool, Field(description='仅校验产物。与 portable、rebuild 及 trusted_inputs_sha256 互斥。')] = False,
    ) -> dict[str, Any]:
        """校验产物与来源。可从已确认可信的输入重建，重建可能下载并缓存渲染依赖。"""
        return await call('verify',ctx,input=input,sha256=sha256,rebuild=rebuild,portable=portable,
                          trusted_inputs_sha256=trusted_inputs_sha256,artifacts_only=artifacts_only)
    return app
