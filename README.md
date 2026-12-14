# cdr-model-write

把菜单、海报、展板等位图原稿重建为可编辑 CorelDRAW 文档的技能包（CDR63SK03 · v1.2）。

核心思路：大模型自己看图、判断层级、尺寸、颜色、字形与素材清晰度，把意图写成 `draw.py` 的绘制指令；本地 Python 程序只负责把这些指令通过 COM 依次写进 CorelDRAW。这样重建结果的对象归属、文字、遮挡关系都保持可编辑，而不是整图贴回。

## 目录结构

```
cdr-model-write/
├── SKILL.md              # 技能说明：拆图规则、素材处理、写入流程、draw.py 接口
├── install.py            # 安装与环境自检（验证 COM、CDR 版本、绘制、图片嵌入、保存与导出）
├── agents/
│   └── openai.yaml       # 代理声明
└── scripts/
    ├── deploy.py         # 部署脚本
    ├── runtime.py        # 运行时配置读写
    ├── writer.py         # CDR 写入器（prepare / write / deliver / cancel）
    └── requirements.txt  # 依赖：pywin32、Pillow
```

## 环境要求

- Windows
- CorelDRAW（安装阶段默认探测 `CorelDRAW.Application.21`，其他版本用 `--progid` 指定）
- Python 3，依赖 `pywin32`、`Pillow`

## 安装

在技能根目录执行：

```powershell
python -B -X utf8 install.py
```

其他 CDR 版本：

```powershell
python -B -X utf8 install.py --progid CorelDRAW.Application.21
```

安装阶段会用临时文档验证 COM 连接、CDR 版本、绘制、图片嵌入、保存与导出，并把本机配置缓存下来，日常使用不再重复探测。

## 基本用法

```powershell
$writer = Join-Path $skill 'scripts/writer.py'
$cfg = Join-Path $env:LOCALAPPDATA 'cdr-model-write/runtime-v2.json'
$py = (Get-Content -Raw -Encoding utf8 $cfg | ConvertFrom-Json).python
& $py -B -X utf8 $writer prepare $image $job
& $py -B -X utf8 $writer write $job
```

- `prepare` 保留原图并建立 assets 目录
- `write` 按 `draw.py` 指令写入 CDR 并保存
- `deliver` 把生成好的素材原件送进任务目录
- `cancel` 结束等待中的写入进程

`draw.py` 可用接口：`layer`、`rect`、`ellipse`、`poly`、`line`、`text`、`asset`、`crop`。坐标为原图像素坐标，左上原点，后画覆盖先画。

完整规则见 [SKILL.md](cdr-model-write/SKILL.md)。

## 注意

- 写入期间不要操作 CorelDRAW，避免和其他写入任务冲突
- 脚本执行环境不是沙箱，只运行可信的 `draw.py`
- 精确身份、标志、证件、二维码等不能靠猜补，缺少可靠原件时会如实说明缺项

## License

[MIT](LICENSE) © 2026 wiqe1314-dev
