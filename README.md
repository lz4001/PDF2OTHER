# PDFHub

内网共享的文档转换服务：组员用浏览器，管理员用本机运维面板。

当前版本 **0.4.0（M4 完成）**，已打通：

## 从别的格式转成 PDF

- 图片 → PDF（img2pdf 无损嵌入，支持 jpg/png/bmp/webp/tif/gif，透明底自动铺白）
- Word / Excel / PPT → PDF（本机 Office 走 COM，否则走 LibreOffice）

## 从 PDF 转到别的格式

| 输出 | 说明 |
|---|---|
| Word（可编辑） | pdf2docx 重建真实段落与表格，能改字；失败自动降级 |
| Word（版面保真） | 每页渲图铺满页面，视觉一致但不可编辑，适合画册/标书 |
| Excel（抽表格） | pdfplumber 抽表格，一张表一个工作表，自动列宽、冻结首行 |
| PPT（每页一图） | 幻灯片尺寸跟随原页面比例，图片铺满 |
| 图片（PNG/JPG） | 可选 150/200/300 DPI，多页自动打包 ZIP |
| 纯文本 / Markdown | 按版面块还原阅读顺序，MD 按字号推断标题层级 |

**扫描件处理**：没有文字层的 PDF 可以走 OCR（见下节）；但如果你选的是「Word（可编辑）」，它仍会自动降级为版面保真模式并提示你改用 OCR 目标。加密 PDF 直接拦截并提示先解密。

## 扫描件 OCR（M3）

RapidOCR（PP-OCRv6 + onnxruntime），模型随安装包分发，**不联网**，300 DPI 识别。

| 输出 | 说明 |
|---|---|
| 可搜索 PDF | 保留原图，按识别位置叠一层不可见文字（`render_mode=3`）；版面不动，能搜能复制能选中 |
| Word（扫描件 OCR） | 只取文字重排成可编辑文档，相邻行合并成段，中文之间不留空格；图片不保留 |

细节：

- 已有文字层的页面默认跳过，不重复识别；任务提示里会说明跳了几页
- 置信度低于 0.45 的碎块不写进文字层，避免污染检索
- 整份都识别不出文字（空白页、糊成一片、手写体）会直接失败并说明原因，不会给你一个空文档
- 速度参考：约 8 秒/页（300 DPI，未计算首次模型加载的 3 秒）
- 服务器没装 rapidocr 时，界面上这两种输出去向自动隐藏，不会让你选到一个注定失败的功能

## PDF 工具箱

| 功能 | 说明 |
|---|---|
| 合并 | 按提交顺序拼成一个 PDF，至少 2 个文件 |
| 拆分 | 每 N 页一份 / 每页一份 / 按自定义区间，结果自动打包 ZIP |
| 提取指定页 | `1-3,5,8-10` 写法，超出页数直接提示不静默截断 |
| 删除指定页 | 删完为空会拒绝执行 |
| 旋转 | 90/180/270，可只转指定页 |
| 压缩 | 轻度（无损）／标准（重压图片）／极限（整页转图，文字不可搜索） |
| 加密 | AES-256，可关掉打印与复制权限 |
| 解密 | 密码错误明确提示 |
| 水印 | 文字水印，平铺或居中 |
| 页码 | 底部居中或右下角，起始页码可调 |
| 统一纸张 | A4/A3/Letter，横版自动按横版排 |
| 提取内嵌图片 | 同图多页引用只导一次，可设最小体积阈值 |

## 运维面板（M4）

服务器上跑 `.\.venv\Scripts\python.exe panel.py`（或 `.\deploy\start-panel.ps1`）：

- 顶部五块指标：服务状态、排队/转换中、数据盘剩余、Office 引擎、OCR 引擎
- 任务表：所有人的最近 200 条任务（时间、类型、提交人、状态、进度、体积、失败原因）
- 一键启停服务；停止优先发 Ctrl+Break 走优雅退出，超时才强杀
- 清理过期文件、清空历史任务（都带二次确认）、打开数据目录
- 日志区滚动显示 `logs/server.log` 尾部

面板直接读 SQLite 和日志文件，不走 HTTP——**服务挂了它照样能开**，这是排查问题时最需要的。关掉面板不影响正在跑的服务。

## 平台能力

- 任务队列（SQLite 持久化 + 独立子进程 + 超时强杀 + 重启后中断任务标记失败可重试）
- 网页界面：拖拽、批量、进度、失败原因、下载、重试、删除
- 轻量身份（姓名/工号）、磁盘保护、单次上传上限、7 天自动清理（连库记录一起删）

## 双击启动（推荐）

打包好的版本里有两个 exe，和程序放在同一目录：

| 文件 | 用途 |
|---|---|
| `PDFHub启动器.exe` | 双击即用：首次自动建 `.venv`、装依赖（3～6 分钟），之后每次几秒；装完自动开浏览器并显示组内访问地址 |
| `PDFHub运维面板.exe` | 打开运维面板（启停、队列、磁盘、日志、清理） |

exe 只是启动器（约 9MB），不含 Python 运行时——程序目录必须带上，单独拿 exe 出去跑不了。
需要给没有 Python 的机器部署时，先装 Python 3.11+（勾选 Add to PATH），再双击。

## 手动部署

```powershell
cd pdfhub
.\deploy\setup.ps1 -WithPanel -Start    # 建 venv、装依赖（清华镜像）、直接启动
```

手动装也行：

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\deploy\start.ps1                 # 默认 0.0.0.0:8765
```

浏览器打开 `http://localhost:8765`，首次填姓名即可。

服务器本机还要装运维面板（组员机器不需要）：

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements-panel.txt
.\deploy\start-panel.ps1
```

## 开机自启（内网服务器）

```powershell
# 管理员 PowerShell
.\deploy\install-service.ps1
```

默认用「用户登录时启动」的计划任务，**不要**改成系统服务：Office 的 COM 转换在 Session 0 里会失败。服务器需设置自动登录，或保持该账号会话。

## 目录

```
panel.py           运维面板（PySide6，只在服务器本机跑）
server/
  main.py          FastAPI 入口、静态页、生命周期
  config.py        路径 / 并发 / 配额（全部可用环境变量覆盖）
  api/             session、jobs、system 三组接口
  queue/           worker（子进程入口）、scheduler（调度与回收）
  converters/      base 基类、image_to_pdf、office_to_pdf、pdf_ocr、registry
  services/        env_check 环境自检、cleanup 过期清理、ocr 引擎封装
  store/           SQLite 任务表与用户表
web/               原生 JS 单页，无构建链
deploy/            启动脚本、计划任务注册/卸载
data/              uploads（原始）/ outputs（结果）/ pdfhub.db
logs/              server.log，按日滚动保留 30 天
tests/             五个端到端测试脚本 + 样本生成器
```

## 接口

```
POST   /api/session              {name, emp_no} 轻量身份
GET    /api/me
POST   /api/jobs                 multipart: files[], type=auto, options={}
GET    /api/jobs?limit=60
GET    /api/jobs/stream          SSE 推送
GET    /api/jobs/{id}
GET    /api/jobs/{id}/download   单个直接下载，多个自动打包 ZIP
POST   /api/jobs/{id}/retry
DELETE /api/jobs/{id}
GET    /api/system/health
GET    /api/system/capabilities
```

## 常用环境变量

| 变量 | 默认 | 说明 |
|---|---|---|
| `PDFHUB_PORT` | 8765 | 监听端口 |
| `PDFHUB_HOST` | 0.0.0.0 | 绑定地址，只想本机访问改成 127.0.0.1 |
| `PDFHUB_WORKERS` | 核数−2 | 并发任务数 |
| `PDFHUB_HEAVY_MB` | 50 | 超过此体积的重任务独占运行 |
| `PDFHUB_JOB_TIMEOUT` | 600 | 单任务超时秒数 |
| `PDFHUB_RETAIN_DAYS` | 7 | 结果保留天数 |
| `PDFHUB_MIN_FREE_GB` | 5 | 剩余空间低于此值拒绝新任务 |
| `PDFHUB_MAX_UPLOAD_MB` | 500 | 单次上传总量上限，超了返回 413 |
| `PDFHUB_DATA` | ./data | 数据目录 |

## 测试

五组端到端脚本，都是打真实 HTTP 接口、跑真实转换，不是 mock：

```powershell
# 第一轮：默认配置，跑 m0 / m1 / m2 / m3
.\.venv\Scripts\python.exe run.py --host 127.0.0.1 --port 8877

$env:PDFHUB_TEST_BASE = "http://127.0.0.1:8877"
.\.venv\Scripts\python.exe tests\test_m0.py          # 15 项 骨架/队列/身份
.\.venv\Scripts\python.exe tests\test_m1.py          # 18 项 双向转换
.\.venv\Scripts\python.exe tests\test_m2.py          # 31 项 工具箱 12 项
.\.venv\Scripts\python.exe tests\test_m3.py          # 15 项 OCR
```

```powershell
# 第二轮：上限压到 1MB 才能测到 413（扫描件样本本身>1MB，所以这两轮要分开起服务）
$env:PDFHUB_MAX_UPLOAD_MB = "1"
.\.venv\Scripts\python.exe run.py --host 127.0.0.1 --port 8877
.\.venv\Scripts\python.exe tests\test_regressions.py # 12 项 已修 bug 的回归
```

```powershell
# 面板测试不用起服务，离屏跑
$env:QT_QPA_PLATFORM = "offscreen"
.\.venv\Scripts\python.exe tests\test_panel.py       #  9 项 面板
```

共 100 项。缺样本先跑 `tests\make_pdf_samples.py` 和 `tests\make_samples.py`。

## 已知限制

- 手写体、竖排、严重倾斜或低于 150 DPI 的扫描件识别率差；OCR 不做纠偏和去噪
- OCR 只处理中文简体 + 英文，暂不支持其它语种切换
- 无框表格（没有线条的表）Excel 抽取不稳，建议先用「PDF → Word」看内容
- 按文件大小拆分、插入/替换页、PDF/A 归档还没做（V2）
- 一次只能提交同一种类型的文件：PDF、图片、Office 分开提交
- 没有密码体系；对外网开放前必须补鉴权
- Office COM 转换要求服务跑在真实桌面会话，且机器上装有对应 Office
- 面板强杀服务时（优雅退出失败）正在跑的子进程可能变孤儿，下次启动会被标记为中断任务
