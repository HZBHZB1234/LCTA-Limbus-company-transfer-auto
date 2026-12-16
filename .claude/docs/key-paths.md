# LCTA Key Path Tracing

<!-- Last updated: 2026-12-02 (游戏资源更新：localize zip 地址改为游戏自身的 Assets/Resources_moved/Localize 前缀 + 根级清单文件逐文件更新) -->


Feature-to-code call chain traces. Each section maps a user-visible feature to the exact files in execution order.

> 注：`webui/app.py` 为组装薄壳，`LCTA_API` 各方法实际定义在 `webui/app_api/` 对应功能域 mixin 中；`webui/app.py LCTA_API.xxx()` 的调用链描述仍然成立（方法经继承暴露，前端 JS 无感知）。

---

## 1. Translation Installation — LLC (零协会)

```
JS: user clicks install button
  → webui/js/features.js           click handler → pywebview.api.install_llc()
  → webui/app.py                   LCTA_API.install_llc()
  → webutils/function_llc.py       download & install LLC pack
    → webFunc/GithubDownload.py    fetch from GitHub Releases API
    → webutils/utils/io.py          zip extraction, 7z integration
  → webui/app.py                   callback: progress → JS modal update
```

## 2. Translation Installation — OurPlay

```
JS: user clicks install button (PC or Android source)
  → webui/app.py                   LCTA_API.install_ourplay() or .install_ourplay_new()
  → webutils/function_ourplay_pc.py   PC source download
    OR webutils/function_ourplay_android.py  Android source download
    → webFunc/GithubDownload.py    fetch from GitHub
    → webutils/utils/io.py         extract & apply
```

## 3. LLM Auto-Translation (核心功能)

```
JS: user configures & clicks translate
  → webui/js/modals.js           startTranslation() → await checkTranslateAuHint()
      （首次点击门控，详见 3e；已看过或用户明确「我仍要自行翻译」才继续执行下方流程）
  → webui/app.py                   LCTA_API.translate()
  → webutils/function_translate.py orchestration entry
  → translateFunc/pipeline.py      TranslationPipeline.run()
    Stage 1: translateFunc/get_proper.py     fetch proper nouns from remote
    Stage 2: translateFunc/matcher/engine.py build AC automaton matcher
                                              load KR/JP/EN/CN effect names and use
                                              JP/EN entries to reject Korean substring false positives
    Stage 3: translateFunc/processor.py      process priority files first
    Stage 4: translateFunc/workers.py        WorkerPool concurrent translation
      → translateFunc/builder/prompt.py      construct LLM prompts
      → translateFunc/builder/request.py     build API requests; split by rendered
                                               input length
      → translateFunc/builder/stages.py      split Stage 0 disambiguation terms and
                                               Stage 2 source/translation pairs by
                                               rendered input length; prune per-part refs
      → translateFunc/translate_request.py   call LLM API, parse response
      → translateFunc/validator.py           rule-based post-processing (skill files only,
                                              controlled by enable_rule_validation config):
                                              validate [ID] bracket spacing → auto-fix
                                              validate effect refs from source → warning
      → translateFunc/processor.py           run split Stage 0 calls before translation;
                                               run split Stage 2 self-check calls and
                                               remap local correction IDs to global IDs
    Stage 5: translateFunc/matcher/engine.py post-translation proper matching
    Stage 6: translateFunc/pipeline.py       aggregate results → PipelineSummary
  → webutils/function_translate.py  write output files
  （进度可视化：pipeline.py 各阶段日志经 `_log_bridge.info` 同步桥接 `log_modal_process`，阶段 2 状态带「（可能耗时较长）」并推 `_on_progress(5)`、阶段 4 推 `_on_progress(10)`，模态日志可见阶段流转，专有名词阶段不再卡 0%）
  → webui/app.py                    callback: summary → JS modal
```

Files involved: `webui/app.py`, `webutils/function_translate.py`, `translateFunc/pipeline.py`, `translateFunc/config.py`, `translateFunc/processor.py`, `translateFunc/validator.py`, `translateFunc/workers.py`, `translateFunc/translate_request.py`, `translateFunc/get_proper.py`, `translateFunc/builder/prompt.py`, `translateFunc/builder/request.py`, `translateFunc/builder/stages.py`, `translateFunc/matcher/engine.py`, `translateFunc/matcher/ac_automaton.py`, `translateFunc/log_bridge.py`, `translateFunc/recorder.py`, `globalManagers/LogManager.py`

### 3b. Translation Dump Recording (转储过程记录)

When `ui_default.translator.dump` is enabled, each file's translation process is recorded to a separate JSONL file:

```
webutils/function_translate.py  sets config.dump_path → logs/translation_dump/{timestamp}.jsonl
  → translateFunc/pipeline.py   creates TranslationRecorder(config.dump_path)
  → translateFunc/processor.py  FileProcessor records each file's API calls
    → translateFunc/recorder.py TranslationRecorder.write_record() appends to JSONL
```

Each JSONL line contains: `timestamp`, `file_name`, `text_blocks` (actual input), `reference` (proper_terms/affects/models), `api_calls[]` (system_prompt, user_prompt, raw_response, parsed, status per stage), `outcome`, `elapsed_seconds`.

Log simplification: verbose data (raw LLM responses) is removed from `logs/app.log` and stored only in the dump JSONL file.

Files involved: `webutils/function_translate.py`, `translateFunc/recorder.py`, `translateFunc/pipeline.py`, `translateFunc/processor.py`, `translateFunc/config.py`

### 3c. Translation Diagnostic Viewer

```
Translation page: user clicks "查看翻译日志"
  → webui/app.py                           open_translation_log_viewer()
  → webui/translation-log-viewer.html      standalone pywebview window
  → user chooses one .jsonl in native file dialog
  → webui/js/translation-log-viewer.js     filters, pagination, detail, export
  → webui/app.py                           TranslationLogViewerAPI
  → webutils/function_translation_logs.py  v2 JSONL index/query/read/export
  → selected JSONL file                    read-only source
```

The viewer does not scan directories or provide content search. It only accepts the file explicitly selected by the user and requires current `schema_version: 2` JSONL records. Lists use cached summaries and byte offsets; full prompts, AI responses, HTTP details, and exception chains are loaded only when a record is opened.

### 3d. 翻译页 API 配置未完成提示（横幅 + 跳转）

翻译工具页顶部有红色警告横幅（`#api-config-warning`），当**所选翻译服务**的必填字段（服务 `api-setting` 中 `required: true`，对照已保存配置 `api_config` 解密后的 `currentSettings[serviceKey]`）未保存完整时显示，并列出缺失字段名；横幅内「前往配置」与「翻译服务配置」卡内的「配置汉化API」按钮均 `goAndShow('config')` 跳转「配置汉化API」页。仅警告不拦截「开始翻译」。

```
进入翻译页（section 首次加载）:
  → webui/sections/preload.js     'translate' 分支 loadAPIServicesTranslator()
  → webui/js/api-config.js        updateTranslatorApiWarning() 计算并显示/隐藏横幅
进入翻译页（后续导航，section 缓存不重载）:
  → webui/js/utils.js             initNavigation() translate-section 钩子
  → webui/js/api-config.js        updateTranslatorApiWarning() 重查（配置页保存后返回实时刷新）
切换翻译服务下拉:
  → webui/js/api-config.js        loadAPIServicesTranslator() 的 change 监听 → updateTranslatorApiWarning()
横幅/卡片「前往配置」按钮（携带当前翻译服务跳转）:
  → webui/js/api-config.js        goConfigWithTranslator() 读 .translator-service-select 当前值
                                   → 存入 pendingConfigService（一次性）→ goAndShow('config')
  → 首次进入: preload.js config 分支消费 pendingConfigService 作 cKey 回填下拉
  → 已缓存:   utils.js initNavigation config-section 钩子消费（onSectionLoaded 不重跑），
              值不同才设置 + dispatch change 刷新表单；消费后清空
核心判定:
  → getMissingRequiredSettings(serviceKey)   服务 api-setting 必填项对照 currentSettings
                                             空值/未保存 → 缺失；无必填项的服务（空翻译器/MyMemory/Linguee 等）恒通过
```

Files: `webui/sections/translate.html`（横幅 + 跳转按钮）, `webui/js/api-config.js`（`getMissingRequiredSettings`/`updateTranslatorApiWarning`/`goConfigWithTranslator`）, `webui/js/utils.js`（导航钩子）, `webui/sections/preload.js`, `webui/css/components.css`（`.api-config-warning`/`.form-group-header`）

### 3e. 首次翻译的 LCTA-AU 引导提示

自行翻译要自备 API 密钥（通常产生费用）并等待整包跑完，而作者已通过 LCTA-AU 自动翻译并发布汉化包。首次点击「开始翻译」时不直接起任务，先弹说明：

```
点击「开始翻译」
  → webui/js/modals.js             startTranslation() → checkTranslateAuHint()
      ├─ isTranslateAuHintShown()  pywebview.api.get_config_value(
      │                              'ui_default.translator.au_hint_shown', false)
      │                            （API 失败回退 configManager.getCachedValue）
      ├─ 已看过 → true，直接走原翻译流程
      └─ 未看过 → showTranslateAuHint() 弹 ModalWindow（showLog=false，
                  status 区加 .risk-modal-scroll 可滚动，footer 三个按钮）
             ├─「前往下载 LCTA-AU 汉化包」→ markTranslateAuHintShown()
             │                            → goAndShow('download', 'dl-card-lcta-au')
             │                              （锚点高亮下载页 LCTA-AU 卡片，不启动翻译）
             ├─「我仍要自行翻译」→ markTranslateAuHintShown() → resolve(true) 继续翻译
             └─「关闭」/ 标题栏 × → resolve(false)，本次不翻译且**不**标记已读
  → 重看入口：translate.html 底部 .au-hint-link → showTranslateAuHintAgain()
              （showContinue=false，不显示「我仍要自行翻译」，不改已读状态）
```

弹窗正文 `TRANSLATE_AU_HINT_HTML`：说明 LCTA-AU 每约一小时自动发布、无需密钥 → 五步操作教程（下载页 LCTA-AU 卡片 → 选下载来源 + 勾选代理加速 → 下载 → 安装已有汉化 → 可选 Launcher 更新模式设为「零协 + LCTA-AU（GitHub 源）」）→ 项目与支持（LCTA-AU 仓库、爱发电赞助页，均为 `<a target="_blank" rel="noopener noreferrer">` 交系统浏览器打开，与 `utils.js` 的 markdown link renderer 一致，无需后端桥接）。

Files: `webui/js/modals.js`（`TRANSLATE_AU_HINT_KEY`/`showTranslateAuHint`/`checkTranslateAuHint`/`showTranslateAuHintAgain`）, `webui/sections/translate.html`（重看入口）, `webui/sections/download.html`（`#dl-card-lcta-au` 锚点）, `webui/css/components.css`（`.au-hint-link`/`.risk-modal-scroll`）, `config_default.json` + `config_check.json`（`ui_default.translator.au_hint_shown: bool`）

**出口收口（易错点）**：`settled` 既是「三出口互斥」开关又是「结果只落一次」标记，必须统一走
`finish(continued)`（内部先置 `settled` 再 `modal.close()`）。若在某个出口里先 `settled = true`
再手动 `originalClose()`，`dismiss()` 会被去重逻辑吞掉，`checkTranslateAuHint()` 的 Promise
永不落定 → `startTranslation()` 静默挂住（界面无任何反馈，但 `goAndShow` 仍执行）。
因此每次改动本弹窗的出口分支，必须保证三个出口都能恰好触发一次 `resolve`。

---

## 4. CDN Optimization

```
JS: user clicks "test speed" or "optimize"
  → webui/js/cdn.js                UI logic, progress display
  → webui/app.py                   LCTA_API.cdn_test() / .cdn_optimize()
  → webutils/cdn/                  CDN logic (package)
    → subprocess: tools/cfst/cfst.exe    CloudflareSpeedTest binary
    → parse: tools/cfst/result_cf.csv    speed test results
    → modify: system hosts file    apply optimal CDN IP

Launcher mode (auto-start):
  → launcher/cdn.py                run_cdn_optimization()
    → check cache TTL              if cdn_cache_ttl > 0 and last_cdn_test_time within window → skip
    → ConfigManager.set()          store last_cdn_test_time on success
```

Files: `webui/js/cdn.js`, `webui/app.py`, `webutils/cdn/`, `launcher/cdn.py`, `tools/cfst/cfst.exe`, `tools/cfst/ip.txt`

## 5. Game Launch (with Mods)

```
Launcher mode: start_webui.py -launcher
  → start_webui.py                    _manage_launcher_console() — early console mgmt before imports
  → launcher/main.py                  ConfigManager() → LaunchPipeline()
    → launcher/pipeline.py            LaunchPipeline created; cancel_event for GUI abort
    → launcher/gui_progress.py        (if gui_mode) create_progress_window() + register_to_pipeline()
                                       renders config summary, vertical phases, overall/stage progress,
                                       expandable logs, status badge, and cancel/exit action

  Pipeline phases (emit order):
    Phase init:
      pipeline.emit(PHASE_INIT)         → GUI shows phase indicator
    Phase check_update:
      pipeline.emit(PHASE_CHECK_UPDATE) → launcher/updates.py (Factory pattern)
                                         → main.py reports network/check/install milestones to stage progress
    Phase cdn:
      pipeline.emit(PHASE_CDN)          → launcher/cdn.py (CDN optimize with cache TTL)
                                         forwards selector percentages/messages to GUI stage progress
    Phase resource_update:
      pipeline.emit(PHASE_RESOURCE_UPDATE) → resource_updater/service.py
        → resource_updater/core.py      compare SHA-256 fingerprint and configured completed scopes
                                        download official localize ZIPs + populate Unity Bundle cache
                                        → progress_callback(channel, message, fraction) updates GUI stage progress
Phase prepare_mod (if enabled):
      pipeline.emit(PHASE_PREPARE_MOD)  → launcher/game_launch.py prepare_mod(
                                         steam_argv, progress_callback, cancel_event)，
                                          各步骤间 check_cancel()（cancel_event 触发即中止）
                                          线程数读 launcher.work.mod_threads（clamp 1-10，默认 5）
                                         reports stepped progress for cleanup/detection/text/assets/audio，
                                         三个重阶段经 stage_progress(start, end, text) 按
                                         (done, total) 在阶段百分比区间内推进子进度
                                        → launcher/patch.py (Unity asset patching;
                                          threads>1 且任务数>1 时 ThreadPoolExecutor 并行，
                                          任务经 launcher/modstatus.py 注册供 GUI「活跃任务」卡片
                                          300ms 轮询渲染)
                                          1. detect_lunartique_mods   zip→carra2 转换（先经 compress.is_lunartique_zip
                                              检测 Uninstallation/Installation 结构），
                                             缓存键=源 zip 文件 sha256（modcache.carra2_convert_dir），
                                             转换产物复制回模组目录（<zip 名>.carra2）并删除源 zip；
                                              非 Lunartique 格式 zip 直接解压全部内容到模组目录根
                                              （由后续 json/carra2/bank 各加载阶段按类型消费）并删除源 zip；
                                              各 zip 线程池独立处理，单包失败记录后继续
                                          2. extract_assets           按模组目录 *.carra* 解压+展平，
                                             缓存键=carra2 内容 sha256（modcache.carra2_extract_dir）；
                                             仅并行缓存未命中的解压+展平，拷贝到资源根仍按
                                             体积降序串行（保持同名目标路径合并顺序语义）
                                          3. patch_assets             bundle 重打包缓存，键=
                                             原版 __data xxh128 + 模组目录 tree_digest + packer(lz4)
                                             （modcache.bundle_patch_dir/<digest>/__data + meta.json），
                                             bundle.save(packer="lz4") 失败回退 packer="original"；
                                             各 bundle_root 独立并行，单 bundle 失败回滚，
                                             全部结束后重抛第一个异常
                                        → launcher/sound.py (sound replacement)
                                          enabled_mod_files() 过滤 _disable 文件/目录 →
                                          等游戏校验后替换 .bank → bankmod.apply_rebanks(mod_folder)
                                        → launcher/bankmod.py (.rebank fsb 补丁)
                                          rebank.json base_bank 匹配 → patch_cache_key
                                          (原版hash|模组摘要|质量|线程) 查 %LOCALAPPDATA%/LCTA/mod-cache/bank/
                                          缓存（webutils/bank/rebank.py patch_banks 重打包，
                                          patch_options() 读 ui_default.bank.quality/threads）
                                        → launcher/changes.py (text data patches)
                                          enabled_mod_files() 过滤 _disable；单个 json 损坏仅跳过该文件
    Phase launch:
      → subprocess.Popen(steam_argv)   ← Non-blocking, stored in pipeline.context
      pipeline.emit(PHASE_LAUNCH)       → GUI shows process-creation progress
    Phase running:
      pipeline.emit(PHASE_RUNNING)      → game_launch.py start_speed_hotkey()
                                        → GUI marks overall progress complete and shows PID + uptime + hotkey hints
      → _wait_for_game(poll + cancel_event check)
    Phase exit:
      pipeline.emit(PHASE_EXIT)         → game_launch.py cleanup_mod_assets()
                                        → game_launch.py stop_speed_hotkey()
                                        → GUI shows "游戏已退出"

  Cancel flow:
    GUI FormClosing → three-way confirm dialog (YesNoCancel when game running)
      → Yes:     pipeline.cancel() → terminate game + exit launcher
      → No:      close launcher only (game continues running)
      → Cancel:  keep launcher open
      → _wait_for_game on Cancel: detects cancel_event → terminate game process
      → PHASE_EXIT callbacks still fire for cleanup
```

C launcher fallback (launcher.c):
  - Python always started with CREATE_NO_WINDOW + pipe-captured stdout/stderr
  - If Python exits with non-zero code: AllocConsole → display captured output
  - Normal exit (code 0): C exits silently, console managed by Python layer

Launcher auto-update config (与「汉化包下载」页共用一套配置):
  → webui/sections/launcher-config.html     仅保留更新模式 (launcher.work.update) 与各集成开关
                                             汉化包下载细节（压缩格式/代理/字体/基板包等）
                                             已在 Launcher 页移除，只由「汉化包下载」页配置
  → launcher/updates.py                     LLCUpdate/MachineUpdate/OurPlayUpdate/LOUpdate/LMGUpdate
                                             改读 ConfigManager().get('ui_default')
                                             .{zero,machine,ourplay}（不再读 launcher.{zero,machine,ourplay}）
                                             更新模式仅剩 LM-G（零协 + LCTA-AU，按 GitHub release
                                             发布时间选较新者）；已移除的 LM-A（公益镜像源）在
                                             create_update() 中回退为 LM-G
  → LOUpdate.get_latest_type()              零协优先：先查 LLCUpdate.check_update()，无新版才查
                                             OurPlay（OurPlay 官方接口只返回 versionCode、无时间
                                             字段，故不再比较时间戳；查询异常按「无新版」处理，
                                             让另一个源仍有机会被选中）

## 6. Game Speed Modification

```
JS: user adjusts speed slider
  → webui/js/speed.js               slider change handler
  → webui/app.py                    LCTA_API.set_speed()
  → webutils/function_speed.py      openspeedy DLL injection
    → subprocess: openspeedy        inject DLL → hook game time APIs

First-time gate (risk notice):
  → webui/js/risk-gate.js          RiskGate.gatePage('speed') — 未同意
      speed.disclaimer_accepted 时渲染 data-risk-overlay 覆盖层，
      勾选"我已了解并自愿承担上述风险"→ acceptConsent() 写配置后解锁页面

Launcher integration switch (launcher.work.speed / launcher.work.speed_factor):
  checkbox lives ONLY on webui/sections/launcher-config.html 「工作模式配置」
  → webui/js/risk-gate.js          gateLauncherSection() — 未同意时勾选回滚并
                                    就地弹出同意弹窗（showConsentModal）
  → webui/js/speed.js 游戏加速页仅保留集成介绍 + goAndShow('launcher-config') 跳转按钮

Launcher mode:
  → launcher/speed_hotkey.py        Ctrl+Shift+S → toggle speed
    → foreground check              verify LimbusCompany.exe is active
    → injection check               SpeedManager.is_injected() (self-tracked injection state)
    → log each stage                hotkey press, injection, speed toggle, DLL unload
    → .NET STA thread               WinForms slider window (System.Threading.Thread)
    → openspeedy                    inject DLL
```

Files: `webui/js/speed.js`, `webui/js/risk-gate.js`, `webui/app.py`, `webutils/function_speed.py`, `launcher/speed_hotkey.py`

## 6.4.1 首页「开启游戏」按钮（Launcher 全流程拉起）

```
首页「开启游戏」按钮（条件显隐）：
  → webui/sections/dashboard.html        #start-game-hero 卡片（onclick="startGame()"）
  → webui/js/features.js                 refreshDashboard() —— 导航到首页时调用；
                                         经 run_func('get_steam_launcher_status') 取 state，
                                         仅当 state==='lcta_current' 时显示 #start-game-hero，否则隐藏
  → webui/js/features.js                 startGame() —— apiReady 守卫后 run_func('start_game')
  → webui/app_api/core.py                CoreMixin.start_game (set_function 注册 = webutils.start_game)
  → webutils/function_steam_launcher.py  start_game()
       • ConfigManager().get('game_path') + check_game_path() 校验（缺失/无效返回 {success:False}）
       • get_steam_command() 取模板，%command% 替换为带引号的 game_path/LimbusCompany.exe
         （开发态未编译 launcher.exe 时回退 python start_webui.py -launcher "<game_exe>"）
       • subprocess.Popen(command, shell=True, CREATE_NO_WINDOW) 后台拉起独立 Launcher 进程
  → launcher/main.py                     Launcher 全流程：更新汉化 → CDN 优选 → 模组准备 → 启动游戏

可见性联动：oneClickSetup() 写入 Steam 启动项成功后调 refreshDashboard() 即时刷新按钮显隐。
```

Files: `webui/sections/dashboard.html`, `webui/js/features.js`, `webui/app_api/core.py`, `webutils/function_steam_launcher.py`, `webutils/utils/misc.py`, `launcher/main.py`

## 6.5 Input Bypass (CommonLib 输入反检测)

```
First-time gate (risk notice):
  → webui/js/risk-gate.js          RiskGate.gatePage('input_bypass') — 未同意
      input_bypass.disclaimer_accepted 时渲染覆盖层，同意后解锁页面

User toggles input bypass on Launcher config page
  → webui/sections/launcher-config.html              checkbox (launcher.work.input_bypass) +
                                                     goAndShow('launcher-config')
  → webui/js/input-bypass.js                         模式/计数/波动值配置（auto|manual）→ update_config_batch
  → webui/sections/input-bypass.html                 手动字段：4 个计数 + 波动值(%)；比例自动计算

Launcher startup:
  → launcher/main.py                                pipeline init → InputBypassManager.apply()
  → webutils/function_input_bypass.py apply()        reads launcher.work.input_bypass_* config
    → build_config(mode, armed, values)              clamp counts (≥0); volatility [0,50];
                                                      ratio auto = synth/(real+synth) (<0.9)
    → _write_config()                                writes 80-byte RHConfig to shared map
  → inject(pid)                                     remote-thread LoadLibraryW rawinput_hook.dll；
                                                      注入后经 psapi EnumProcessModules 按 DLL
                                                      文件名取真实 64 位 HMODULE（失败回退远程
                                                      线程退出码，避免句柄截断）
    → hooks/rawinput_hook.dll                        detours CommonLib RawInput exports;
                                                      auto: zero synth counts/ratios,
                                                      manual: real/synth counts from config,
                                                        ratio auto-calculated; volatility(±%)
                                                        jitters counts each RH_JITTER_MS window
                                                        so values aren't constant;
                                                      detach_hook 卸载前先恢复残留 detour
                                                      （防止跳转指向已卸载代码）
Status query (WebUI / status bar):
  → get_status()                                    running / pid / dll_exists / injected /
                                                    armed / mode / commonlib_found / installed
```

Files: `webutils/function_input_bypass.py`, `hooks/rawinput_hook.c`, `hooks/build.ps1`, `build.ps1`, `.github/workflows/release.yml`, `tests/test_input_bypass.py`

## 6.6 Cheat Toolbox (作弊工具箱, MinHook detour, 密钥门 + 私有分发 + 插件模型)

> 实现代码全部位于**私有仓库 LCTA_CheatingCore**（根目录克隆被 gitignore 排除），
> 构建期扫描 `hooks/*.c` 逐个编译为 DLL 后经 `scripts/cheat_encrypt.py` 加密为
> `cheat_core/cheat_core.bin` 随包分发；运行期需输入解密密钥（可经已知明文
> 碰撞分析恢复，属"门槛"而非"加密"，见私有仓库 README）。
> 解锁后私有仓库 `cheatcore/registry.py` 以**插件描述符**自动注册（宿主
> `webutils/cheat_plugins.py` 读取），**主仓库不感知具体工具**（工具名/API/
> 配置键/Launcher 元数据全部来自注册表）。工具箱页面 = `webui/sections/cheat.html`
> + `webui/js/cheat.js`（单页多工具卡片；当前含伤害倍率，命名空间 `cheat-damage-*`；
> 新增工具只需改私有仓库：C 源 + 管理器 + registry.py 注册 + 前端卡片）。
> 注意：工具箱页 HTML/JS 是解锁后动态注入的，其配置键不在公共 `webui/js/core.js`
> 的静态 `configKeyMap` 内，`applyConfigToUI()` 不会回填——各工具页须自行
> `get_config_value()` 读取并赋值（伤害倍率的倍率/日志/启用/API 四项即如此）。

```
Sidebar entry (常驻显示，与 speed/input-bypass 同级):
  → webui/index.html                #cheat-btn 无 display:none/data-hidden-default，
                                     侧边栏「常用工具」组内常驻；侧边栏搜索可命中
  → webui/js/utils.js               导航生命周期绑定 cheatPage.init/stop

Key gate (解锁门) + first-time gate (risk notice):
  → webui/js/cheat-shell.js               cheatPage 壳（init/stop 生命周期，
                                          utils.js 导航绑定）：cheat_core_status() 查状态
                                          → 未解锁显示密钥门；已解锁/自动解锁后经
                                          cheat_plugins_list() 遍历插件，逐个
                                          cheat_core_get_section_html/js(webui.*) 拉取
                                          解密 HTML/JS，new Function 注入后调
                                           initCheatPage()（解密 JS 挂到 window）；
                                           另暴露 cheatCoreLockAndReload()（「锁定」按钮）；
                                           renderLauncherPlugins() 按注册表动态渲染
                                           Launcher 配置页的插件集成开关（渲染前先
                                           cheat_core_status() 触发 ensure_unlocked()
                                           自动解锁 → 插件注册，见下）
  → webui/sections/cheat.html             公共版本 = 密钥门 UI（密钥输入 + 解锁按钮 +
                                          功能数据缺失提示）；完整工具箱 UI 来自私有仓库
  → webui/js/risk-gate.js          RiskGate.gatePage('cheat') → 未同意
      cheat.disclaimer_accepted 时渲染覆盖层，同意后解锁页面。
      该服务标记 hideUntilConsent：同意前 Launcher 配置页的插件集成
      区整组隐藏（refreshLauncherVisibility），需先在源页面同意；
      同意写入在 acceptConsent() 与每次进入 launcher-config 页时刷新可见性。
      cheat 服务额外带 agreementSections（作者承诺/使用者义务/服务可用性
      说明，追加于公共风险须知后）与专属 consentLabel，仅作弊工具箱显示

Launcher 集成（动态渲染，AGENTS 规则：开关仍只出现在 launcher-config.html）:
  → webui/sections/launcher-config.html            占位容器 #cheat-plugin-launcher
                                                      （data-risk-service=cheat）
  → webui/js/cheat-shell.js renderLauncherPlugins() ① 渲染前先 cheat_core_status()
                                                      触发 ensure_unlocked()（持久化
                                                      密钥自动解锁 → 插件注册），否则
                                                      新会话未打开作弊页时插件未注册、
                                                      开关不显示；② 按插件 launcher
                                                      元数据生成 checkbox（enabled_key/
                                                      checkbox_id/label/hint），并把
                                                      configManager.registerConfigKey(
                                                      checkbox_id, enabled_key) 动态登记
                                                      进 configKeyMap（纳入 bindConfig
                                                      AutoSave/applyConfigToUI/缓存管理）；
                                                      ③ change 仅做风险同意门控，值由
                                                      bindConfigAutoSave 持久化，未同意
                                                      回滚时覆盖 configManager.pendingUpdates
                                                      防止误落盘；同意后仍手动写值
  → 私有仓库 webui/sections/cheat.html         倍率(0.1-1000)、日志开关、偏移 API、
                                                      注入/弹出/立即刷新偏移、锁定按钮
                                                      （配置经 update_config_batch 落库）

Unlock (解锁链路) + 插件注册:
  → webui/app_api/cheat_core.py CheatCoreMixin        cheat_core_status/unlock/lock/
                                                      get_section_html/get_script_js/
                                                      cheat_plugins_list/cheat_plugin_invoke
  → webutils/cheat_core.py
      ensure_unlocked()           dev 克隆存在 → 直接解锁（source=dev）；
                                  否则 blob 缺失 → blob_missing；数据损坏 → blob_corrupt
                                  （保留密钥不清除）；配置有持久化密钥 → 自动 unlock；
                                  否则 need_key
      unlock(key)                 解析 blob → 解密 → anchor + 逐文件 SHA-256 校验
                                  → dest 路径净化（拒绝 .. 段/盘符/绝对路径）后
                                    释放到 %LOCALAPPDATA%/LCTA/cheat-core/
                                  → sys.path 插入 → import cheatcore（get_package）
                                  → _reload_plugins() 触发插件注册
      lock()                      清配置密钥 + 内存态 + 插件注册 + sys.path + 删除运行时目录
  → webutils/cheat_plugins.py CheatPluginHost（公共仓库，替代旧门面）
      reload()                    读 cheatcore.get_plugins() 描述符 + 播种配置默认值
      list()                      插件摘要（id/name/webui/config/launcher）
      invoke(action, args)        按注册表 api 白名单分发到声明该 action 的插件管理器（未解锁/未知操作抛错）
      run_launcher_phase(phase)   查 enabled_key + consent 后调 on_start/on_stop
      close_all()                 atexit 兜底调各插件 close

Launcher startup:
  → launcher/main.py                                PHASE_RUNNING → start_cheat_plugins()
  → launcher/game_launch.py start_cheat_plugins()   先 cheat_core.ensure_unlocked()（未解锁
                                                      log「作弊工具箱未解锁」后跳过），通过后
                                                      CheatPluginHost.run_launcher_phase('start')
  → CheatPluginHost → 私有仓库 cheat_damage_hook.py start_launcher()（注册表 on_start）
      决策点日志（INFO，供 launcher 日志面板/日志页排查）：
      未启用 enabled_key →「未启用（key），跳过注入」；未同意风险 →「未同意风险须知」
      后台线程启动时预解析偏移（预热缓存/填充状态，缓存命中零成本；不可用或
      偏移未更新（stale_offsets）则 log「偏移不可用（reason），跳过注入」提前返回）→
      等 LimbusCompany.exe（180s，检测到进程 log PID）→ apply()（缓存快路径）
      → inject(pid)（成功 log 偏移来源/版本）
  → 私有仓库 cheatcore/cheat_damage_hook.py
      resolve_offsets()                             GameAssembly.dll SHA-256 版本锚定
        - 缓存命中（hash 一致）→ 直接用缓存
        - hash 变化（游戏更新）→ 拉 API (web.lcta.top/cheat_damage.json)
          · API 已发布新版 → 更新 %LOCALAPPDATA%/LCTA/cheat-damage/offsets-cache.json
          · API 未发布 / 网络失败 → 旧缓存仅作状态展示（stale 标记「已过期」），
            success=False + reason=stale_offsets 放弃注入（不降级注入）
      apply()                                       writes 16584-byte DHConfig to shared map
                                                      (Local\LCTA_CheatDamage_Config)
        enabled 位 = _resolve_enabled()：launcher.work.cheat_damage_enabled（工具箱页
        「启用伤害倍率」）OR launcher.work.cheat_damage（Launcher 集成）——任一为真才
        装钩；两开关都关时 DLL 只加载、watcher 直接 continue（detour 也不放行）
      inject(pid)                                   remote-thread LoadLibraryW cheat_damage.dll
        _ensure_config_written() 自检：共享内存无有效配置（magic≠DHGD 或 RVA=0）时
        先补一次 apply()，覆盖工具箱页「注入」按钮只调 inject() 的路径（此前需用户
        先点「保存并应用」，否则 DLL 读到全零段空转、页面却显示「已注入」）
  → 私有仓库 hooks/cheat_damage.dll + vendor/minhook
                                                      waits GameAssembly.dll → VerifyPrologue
                                                      (16B, from shared config) →
                                                      MH_CreateHook on
                                                      GetTakeAttackDmgMultiplier
                                                      (enemy-only ×multiplier; 0→multiplier)
      Damage log (cheat_damage_log on):
      → DLL hk_GetTakeAttackDmgMultiplier           per effective event writes
                                                      "target=.. attacker=.. crit=.. mul X -> X"
                                                      to shared ring buffer log_ring[128][128]
                                                      (slot = head%128, head monotonic)
      → _start_drain_thread()                        background 0.5s loop started by
                                                      _open_map(); _drain_and_log() reads
                                                      delta via drain_new_log_entries() →
                                                      LogManager.log() → logs/app.log;
                                                      overflow → dropped warning; close()
                                                      stops thread + final flush (atexit
                                                      registered in webui/app.py)
Runtime update recovery (game hot-updates, manual trigger):
  → DLL prologue check fails → verified=0, last_error=3
  → user triggers via WebUI「立即刷新偏移」(refresh_offsets force) or relaunch
  → refresh_offsets() (force) → apply() with retry_requested=1
  → DLL MH_DisableHook → re-verify → re-install with new offsets (no restart)
  → 偏移未更新（游戏更新后 API 未发布新版）→ resolve 返回 reason=stale_offsets
    success=False，Launcher 跳过注入；WebUI 手动「注入」按钮经 inject() 的
    stale 守卫（_offsets.stale）抛「偏移未更新，已放弃注入」兜底拒绝
Status query (WebUI):
  → get_status()                                    running / pid / injected / gameassembly_found /
                                                    verified / installed / last_error_text /
                                                    log_count / last_log / offsets_source /
                                                     offsets_stale / game_version
```

构建（build.ps1 与 release.yml 同步）：
- 源码来源：根目录 `LCTA_CheatingCore/` 克隆（CI 用 `secrets.LCTA_CHEAT_TOKEN`
  git clone 到 `cheat_core/`）；缺失则跳过（产物不含作弊工具箱功能）
- 扫描 `hooks/*.c` 逐个 gcc 编译同名 DLL（含 vendor/minhook）→ `python scripts/cheat_encrypt.py
  build --src <clone> --key <clone>/keys/current.txt --out cheat_core.bin`
- 复制到三个目录 `code/cheat_core/cheat_core.bin`

Files: `webutils/cheat_core.py`, `webutils/cheat_plugins.py`（插件宿主）, `scripts/cheat_encrypt.py`, `webui/app_api/cheat_core.py`（含 cheat_plugins_list/invoke）, `webui/sections/cheat.html`（密钥门）, `webui/sections/launcher-config.html`（#cheat-plugin-launcher 占位）, `webui/js/cheat-shell.js`, `webui/js/risk-gate.js`（cheat 无 launcherCheckboxId）, `launcher/game_launch.py`, `tests/test_cheat_core.py`；私有仓库：`cheatcore/registry.py`（插件契约）, `cheatcore/cheat_damage_hook.py`（含 start/stop_launcher）, `hooks/cheat_damage.c`, `vendor/minhook/`, `webui/*`, `tools/gen_cheat_damage_json.py`（自动生成偏移 JSON）, `keys/current.txt`, `manifest.json`, `docs/CHEAT_TOOLBOX.md`, `tests/test_cheat_damage_hook.py`, `tests/test_registry.py`

## 6.6.1 静态数据编辑器（static-mod，通用插件独立窗口 + CodeMirror 文本编辑）

```
入口（工具箱页介绍卡）:
  cheat.html #staticmod-open-btn → pywebview.api.pw_open('staticmod-editor')
    → webui/app_api/cheat_core.py pw_open()
      → cheat_core.ensure_unlocked()                     未解锁拒绝
      → CheatPluginHost.find_window('staticmod-editor')  注册表 PLUGIN["windows"][] 元数据
      → consent 风险门（cheat.disclaimer_accepted）
      → webview.create_window(path_/webui/plugin-window.html,
                              js_api=PluginWindowAPI('staticmod-editor'), 1360x860)
      → evaluate_js 预注入主题 + _plugin_windows 跟踪（events.closed 清理）

窗口引导（壳，工具无关）:
  plugin-window.js 等 pywebviewready → api.pw_get_bootstrap()
    → webui/plugin_window_api.py PluginWindowAPI.pw_get_bootstrap()
      → find_window 元数据 + ConfigManager theme
      → cheat_core._read_webui_file('webui/windows/staticmod-editor.js')   解密/开发目录
    → 设标题/主题 → new Function(js)() → window.initPluginWindow() 构建 UI

编辑器业务（私有仓库功能脚本 staticmod-editor.js）:
  get_status / list_static_files        数据源状态 chip + 容器路径文件管理器视图
                                        （env.container 索引：面包屑/.. 上级/文件夹计数徽标；
                                        rel=相对 static-data 根的唯一标识，可区分同名不同目录文件）
  文件名筛选                             跨全目录平铺 + 所在路径副标题
  search_content                        全文搜索（懒解码脚本 + 字节预算缓存），结果带 rel
  load_file(rel|container|m_Name)       三级寻址（重名安全，按 path_id 读取）→ CodeMirror 6 (JSON)
  记录修改(Ctrl+S)                       客户端深度 diff(baseline vs 当前) → 底部待应用变更列表
                                        （切换文件前自动记录；stagedDocs 存快照）
  导出 .staticmod                        按 file 分桶 → make_pathset 服务端逐文件校验
                                        → 模态窗确认（名称/版本/描述/目标：模组目录|自定义目录，
                                          可记住目录写 launcher.work.cheat_staticmod_export_dir）
                                        → export_staticmod(patches, fulls, out_dir)
                                        patch/full 条目携带 container（bundle 容器路径）
                                        根为数组的文件自动路由 fullFiles 整文件替换形态
                                        包文件名 _sanitize_pkg_name：仅清洗 \/:*?"<>|
                                        与控制字符，中文等 Unicode 保留（manifest 存原文）
  应用侧(launcher/staticmod.py)          功能总开关 launcher.work.staticmod（默认关闭，
                                        Launcher 配置页勾选经 RiskGate staticmod 门控，
                                        同意态 staticmod.disclaimer_accepted）未开启时
                                        apply_staticmods 直接返回 disabled；
                                        _read_textasset_json 优先按 container 精确匹配
                                        （缺失即失败）；旧包无 container 按名字首中兼容
                                        restore_staticmods 不受开关影响（关闭后清理残留）
  导出成功                               不改动任何修改状态（同一模组可反复导出测试，
                                        重复导出覆盖同名包）；手动收尾走底部面板
                                        「清除当前文件修改 / 清除全部修改」：
                                        移除待应用变更 + advanceBaselineToCurrent 推进基线

主题同步: sync_theme_to_rule_editor 链尾 → sync_theme_to_plugin_windows(theme) → 各窗口 applyTheme()
```

Key files: `webui/plugin-window.html`, `webui/js/plugin-window.js`, `webui/plugin_window_api.py`, `webui/app_api/cheat_core.py`（pw_open/sync_theme_to_plugin_windows）, `webutils/cheat_plugins.py`（find_window/is_empty）, `.github/InitCode.py`（HTML_RESOURCE_TRANSFERS['plugin-window.html']）, `tests/test_plugin_window.py`, `launcher/staticmod.py`（应用链 container 精确匹配）, `tests/test_staticmod_apply.py`；私有仓库：`webui/windows/staticmod-editor.js`, `webui/sections/cheat.html`（入口卡）, `webui/js/cheat.js`（initStaticModEntry）, `cheatcore/cheat_staticmod_editor.py`（classmethod 化 + 缓存 + 容器路径索引 + search_content/get_export_targets）, `cheatcore/registry.py`（windows[] + 白名单扩容）, `manifest.json`, `tests/test_staticmod_editor.py`

## 6.6.2 BepInEx 挂载（LimiNex）——**已于 2026-11-02 移除**

> ⚠️ 本节仅作历史记录。BepInEx 框架（含 mapping 维护）已统一由「订阅工具」的
> 底座 **Zylarnex** 接管（签名清单 + 季目录 + 版本化，mapping 由底座自愈），
> `cheatcore/liminex_mount.py` / `cheatcore/il2cpp_mapping_a4.py` 已删除，
> `launcher_extras` 现为空列表。存量用户磁盘上的 `BepInEx/lcta-liminex.json`
> 等遗留痕迹由 `webutils/toolbox/install.detect_conflicts()["liminex_legacy"]`
> 识别，由用户在订阅工具页显式接管（覆盖安装会 journal 备份原文件）。
> 客户端生命周期见 `webutils/toolbox/install.uninstall_runtime`。

```
WebUI（作弊工具箱页「BepInEx 挂载（LimiNex）」卡片，命名空间 liminex-*）:
  cheat.html（私有仓库）状态卡        挂载状态 / 游戏版本锚定（GA SHA-256 前 12 位）/
                                      mapping 一致性（含「待验证」标记）/ mapping 来源
                                      （基础包内置 | 本地 A4 构建）/ A4 参考快照 / capstone
  cheat.js LiminexMountPage          2s 轮询 liminex_get_status + 构建日志滚动；
                                      按钮 → cheat_plugin_invoke 分发到 liminex_mount 管理器：
    liminex_mount                      幂等挂载（后台线程）：未挂载 → 下载/解压基础包 →
                                       按需构建 mapping 三件套
    liminex_rebuild_mapping            强制重建（重跑 metadata 解密 + A4，修复用）
    liminex_unmount                    同步卸载（游戏运行中拒绝；删 MOUNT_TARGETS 5 项 +
                                       doorstop 自写产物 best-effort）
    liminex_cancel                     取消（metadata 流水线阶段边界响应）
  下载直链配置                        liminex-base-url / liminex-ref-url 输入框 change →
                                      update_config_batch 落 launcher.work.liminex_{base,ref}_url

Launcher 集成（PHASE_PREPARE_MOD，游戏启动前同步执行）:
  launcher/main.py                   pipeline.on(PHASE_PREPARE_MOD, _prepare_cheat_plugins_handler)
    → launcher/game_launch.py prepare_cheat_plugins()
      ensure_unlocked()（未解锁静默跳过）→ CheatPluginHost.run_launcher_phase('prepare')
    → CheatPluginHost 按注册表 launcher_extras[].on_prepare 门控（enabled_key +
      launcher.work.liminex_mount + consent）分发 → 私有仓库 liminex_mount.prepare_launch()
    → LiminexMountManager.ensure_ready_sync()（阻塞管线线程直至就绪；失败仅记日志，
      mapping 过期时 BepInEx 静默不生效、游戏裸跑无害）

挂载/构建链（私有仓库 cheatcore/liminex_mount.py，任务经 _task_lock 串行）:
  基础包                              内置双源（蓝奏云解析首选 + mods.lcta.top 备用，逐源尝试
                                      直到 zip 校验通过）→ 流式下载（进度映射进度带）→ 缓存
                                      %LOCALAPPDATA%/LCTA/liminex/base/（meta.json 记 sha/size/
                                      命中 url）→ zip 解压到游戏根（_strip_zip_root_prefix 剥包装
                                      目录 + _safe_extract_target 防 zip-slip）→ 部署完整性抽查
  标记                                <游戏>/BepInEx/lcta-liminex.json（基础包 sha / mapping 锚定
                                      GA 哈希 / 来源 / 校验门结果）；基础包锚定版本命中
                                      （BASE_MAPPING_GA_SHA256）→ 直接视为新鲜并现场快照参考
  mapping 构建（GA 哈希 ≠ 标记时）:
    ① capstone 检查                    缺失 → webutils.metadata_recovery.install_capstone
    ② metadata 解密                    run_recovery(加密 global-metadata.dat, GA) →
                                       standard-rebuilt.dat（产物在 liminex/runs/，保留 3 次）
    ③ A4 映射恢复                      il2cpp_mapping_a4.generate_mapping(ref_ga, ref_mapping,
                                       new_ga)（地址无关签名 + RVA 保序单调 DP）；
                                       参考三级回退：本地快照（liminex/ref/，meta.sha 校验）
                                       → 下载参考种子包（liminex_ref_url，仅此一次）
    ④ 校验门                           validate_mapping（映射值全命中新 GA 导出表）+
                                       report.unmatched 空 + low_confidence=0
    ⑤ 安装（两步均成才装，防版本错配）  il2cpp_mappings.txt（游戏根）+ mapping-source.dat
                                       （BepInEx/，恰好 262,144 B = 零填充 + 文本止于 EOF，
                                       doorstop 尾窗扫描语义）+ decrypted-metadata.dat（BepInEx/）
    ⑥ 自链化                           校验门全过 → 快照当前 (GA, 映射) 为下一轮参考
                                       （origin=local_a4）；未过 → 安装但标记待验证、不刷新快照
  卸载                                删 winhttp.dll / doorstop_config.ini / il2cpp_mappings.txt /
                                      BepInEx/（含用户插件）/ dotnet/ + .doorstop_version 等
                                      doorstop 自写产物；游戏本体零改动

Launcher 集成开关渲染:
  cheat-shell.js renderLauncherPlugins()   主 launcher + launcher_extras[] 逐项渲染
                                            （registerConfigKey 动态登记 + consent 门控）
```

Key files: `launcher/main.py`（PHASE_PREPARE_MOD 注册）, `launcher/game_launch.py`（prepare_cheat_plugins）, `webutils/cheat_plugins.py`（prepare 阶段分发 + launcher_extras）, `webui/js/cheat-shell.js`（extras 渲染）, `webui/sections/launcher-config.html`（#cheat-plugin-launcher）; 私有仓库：`cheatcore/liminex_mount.py`（管理器 + prepare_launch）, `cheatcore/il2cpp_mapping_a4.py`（A4 移植 + build_mapping_source/validate_mapping）, `cheatcore/registry.py`（managers + launcher_extras + 配置 schema）, `webui/sections/cheat.html` + `webui/js/cheat.js`（LiminexMountPage）, `manifest.json`, `tests/test_liminex_mount.py`, `tests/test_registry.py`

## 6.7 Steam 启动器设置（写入/清除 LaunchOptions 到 localconfig.vdf）

```
WebUI Launcher配置页 steam命令旁「写入Steam启动选项」/「清除启动项」按钮
  → webui/js/modals.js applySteamLaunchOptions() / clearSteamLaunchOptions()
      → pywebview.api.run_func('get_steam_launcher_status')
      → webui/app_api/core.py CoreMixin.get_steam_launcher_status（set_function 注册）
      → webutils/function_steam_launcher.py get_steam_launcher_status()
          → get_steam_path()              注册表 HKCU\SOFTWARE\Valve\Steam\SteamPath（分隔符归一化）
          → resolve_localconfig_path()    主: config/loginusers.vdf MostRecent==1 账号
                                          回退: 扫描 userdata\*（含 1973530 条目优先）
          → is_lcta_launch_options()      ' -launcher %command%' 判定 LCTA 型
          → get_current_launch_command()  当前 LCTA 命令（get_steam_command，异常→None）
          → state: missing/unconfigured/lcta_current/lcta_stale/lcta/other + is_current_lcta
          → is_steam_running()            tasklist 检测 steam.exe
  → 弹窗确认（只显示状态文本；Steam 运行中先警告）
  → 写入: run_func('set_steam_launch_options', command)
    webutils/function_steam_launcher.py set_steam_launch_options()
      → 备份 localconfig.vdf → localconfig.vdf.lcta.bak
      → vdf.load → apps["1973530"].LaunchOptions = get_steam_command()（utils/misc.py）
      → vdf.dump 按原 BOM 状态写回
  → 清除: run_func('clear_steam_launch_options')
    webutils/function_steam_launcher.py clear_steam_launch_options()
      → 备份 → apps[GAME_ID].pop('LaunchOptions')（保留 LastPlayed 等字段）→ vdf.dump 写回；未配置时幂等
  → 结果 showMessage + refreshSteamLauncherStatus() 刷新状态文本

首页「一键配置」写入启动项前停止 Steam（oneClickSetup steam_running 分支）:
   → webui/js/features.js oneClickSetup() —— steamStatus.steam_running 时关闭进度窗并
       showConfirm('需要停止 Steam', '写入启动配置需要停止 Steam，是否继续？')
       「否」→ showMessage 提示跳过（其余配置已生效）；「是」→ oneClickStopSteamAndWrite()
   → webui/js/features.js oneClickStopSteamAndWrite() —— 新建 ProgressModal，
       run_func('stop_steam') 停止 Steam → 成功后等待 5 秒（Steam 退出落盘缓冲，
       确保写入是最后一笔）→ 复用 doOneClickSteamWrite() 写入 → refreshDashboard()
   → webui/app_api/core.py CoreMixin.stop_steam（set_function 注册）
   → webutils/function_steam_launcher.py stop_steam()
       → 未运行 → 幂等 {success:True, method:'noop'}
       → 优雅退出: 注册表 Steam 路径 steam.exe -shutdown（CREATE_NO_WINDOW Popen），
         _wait_steam_exit() 轮询 is_steam_running（0.5s 间隔，上限 15s）
       → 超时/无 steam.exe → 回退 taskkill /IM steam.exe /T /F，再轮询上限 5s
       → 仍运行 → {success:False, method:'failed'}（前端提示手动退出后重试，不写入）
   注：Launcher配置页「写入Steam启动选项」按钮保持原「仅警告继续」行为，未接入自动停止。

页面加载: webui/sections/preload.js 'launcher-config' 分支调 refreshSteamLauncherStatus()
```

Files: `webutils/function_steam_launcher.py`, `webutils/__init__.py`, `webui/app_api/core.py`（set_function 注册）, `webui/sections/launcher-config.html`, `webui/js/modals.js`, `webui/js/features.js`（oneClickSetup / oneClickStopSteamAndWrite）, `webui/sections/preload.js`, `tests/test_steam_launcher.py`

## 7. Rule Editor — File Edit → Smart Ruleset Generation

New workflow (v5.1+): user edits game JSON files directly and generates rules from changes.

```
User opens rule editor
  → webui/app.py LCTA_API.open_rule_editor()       spawn second pywebview window
  → webui/rule-editor.html + js/rule-editor.js      loads

User browses files in sidebar, double-clicks a file
  → api.get_file_content(path)                      read JSON from game Lang dir
  → webui/app.py RuleEditorAPI.get_file_content()
    → webutils/rule_editor/browser.py get_file_content()

User types in sidebar search input
  → filterFilesByKeyword(keyword)                    local filename/category filter only
User presses Enter or clicks "搜索"
  → performSearch()                                  increments searchRequestId; disables button
    → api.search_files(keyword, caseSensitive)
      → webutils/rule_editor/browser.py search_files()   raw UTF-8-SIG text occurrence count
                                                     (BOM and invalid JSON remain searchable)
    → ignore response if a newer search/clear occurred
    → renderSearchCategories()                       grouped content-search results

File content loaded into editable CodeMirror (file-edit tab)
  → state.currentFile set, fileOriginalContent saved for diff
  → Ctrl+F/H opens CodeMirror search panel
    → pointer-capture drag + requestAnimationFrame transform
    → setSearchPanelPosition() clamps panel inside editor and restores position across tabs

User edits text in CodeMirror, clicks "比较变更"
  → diffAndTrackChanges()
    → getFileEditorDoc()                            get current CodeMirror text
    → diffJson(originalParsed, parsed)              recursive JSON diff
    → extractChangesFromDiff()                      convert to [{file, field_path, item_id, old_val, new_val}]
    → renderChangeList()                            show changes in bottom panel

User clicks "保存到游戏" (optional direct save)
  → saveEditedFile()
    → api.save_file_content(path, raw)              writes to game Lang file
    → webutils/rule_editor/browser.py save_file_content()
    保存后仅更新 diskContent，**保留 baselineContent 与 pendingChanges**（变更记录不销毁），保存后仍可「比较变更」→「智能生成规则集」

User clicks "智能生成规则集" (from changes panel or ruleset-edit tab)
  → generateRulesFromChanges()
    → state.smartChanges = state.pendingChanges
    → openSmartGenerationV3()                       当前主流程 (V3)
      → analyzeChangesV3(changes)
        → api.analyze_changes_v3(changes)           webutils/rule_editor/generate.py analyze_changes_v3()
        → 回退 analyzeChangesLocallyV3()            JS 本地分析
      → 按 (old_val, new_val, field_path) 分桶成组，每组附 _raw_changes 原始变更
      → 合并候选 = 语义验证（_detect_merge_candidates / detectMergeCandidatesLocally）：
        一组的规则(action_preview，字面全局替换)能推广覆盖另一组全部变更即可合并
      → _autoMergeCandidates() + _mergeTwoGroups() 自动合并高置信候选（保留推广方规则，不拼接冗余 action）
    → user selects scope → applyV3Group() / applyAllV3WithDedup()
      → builds rule → pushes to state.currentRuleset.rules
      → api.save_ruleset()                          persists to fancy/{name}.json
```

> 注：V1/V2 旧流程（analyze_changes / analyze_changes_v2 + _cluster_changes LCS 分组）仍保留，但入口已走 V3。

Key files: `webui/rule-editor.html`, `webui/js/rule-editor.js`, `webui/app.py` (RuleEditorAPI), `webutils/rule_editor/`

## 8. Text Beautification — Compile and Apply Rules

```
WebUI user applies text beautification
  → webui/js/features.js FancyManager              collects built-in/user rules + enable map
  → pywebview.api.fancy_main(configList, enableMap, modal.id)
  → webui/app.py LCTA_API.fancy_main()             passes modal_id through to fancy_main

Launcher finishes an enabled translation update
  → launcher/updates.py UpdateBase.run()
    → load_fancy_folder_rules()                     append user v2/bus rulesets
    → read config fancy_allow                       default {}

Both paths
  → webutils/function_fancy.py fancy_main(gamePath, package, rulesets, enableMap, modal_id=None)
    → _select_enabled_rulesets()                    discard disabled rules before compilation
    → compile each enabled ruleset, ordered bus-first
      → webutils/fancy/engine.py compile_rulesets()  v2 conditions/actions
      → webutils/fancy/bus.py compile_bus_ruleset() bus selectors/replacements + exact/dynamic file index
      (fancy_main fixed execution order: all bus 文本替换 rulesets run before all v2 文本美化 rulesets,
       stable within each engine — see _compile_mixed_rulesets)
      → CompiledRules.requires_skill_color
        → webutils/fancy/builtin_func.py SkillColorHandler.prepare() only when an enabled rule needs it
          → function_resource.py load_text_assets() (skips objects with missing/None containers)
          → fingerprinted-by-folder-name tmp/fancy/skill-colors.json cache (top-level account folders only)
    → scan language-package *.json files
      → v2/bus per-file matching and bus directory exclusions
        → bus reuses deduplicated matcher results and exact-file indexes
      → read UTF-8-SIG JSON
      → apply_bus() before apply_rules() in bus-first order
        → bus reuses resolved paths/string leaves and selector indexes within each file
      → compare final JSON with original and atomically replace only when changed
    → FancyRunStats                                  scanned/matched/changed/value/time/cache data
    → state-change logs via LogManager.log_modal_process() (规则集加载/编译完成/技能颜色缓存命中或重建/开始处理/完成汇总/每文件错误) —
      pushed to the modal when modal_id is given, otherwise plain file/console INFO on app.log;
      per-file error detail still logs to `fancy` logger with traceback
  → API 层 LCTA_API.fancy_main() 返回 {"success": bool, "message": str}；文件循环头 check_running
    支持取消（取消返回 "已取消"，前端 modal.cancel()）
```

```
Fancy page 保存当前 / 保存全部
  → webui/js/features.js FancyManager.saveCurrent()/saveAll()
  → pywebview.api.save_ruleset(name, payload)        main-window LCTA_API method
  → webutils/rule_editor/rules.py save_ruleset()
    → validate + compile, then save_ruleset_to_folder() → fancy/{name}.json
```

```
Bus import button
  → webui/js/features.js importBusRules()
  → webui/app.py LCTA_API.import_bus_rules()
  → webutils/function_fancy.py import_bus_rules_file()
    → webutils/fancy/bus.py is_bus_ruleset() or is_tiaozhua_config() or is_fl_config() or is_lcje_config()
    → validate or mechanically convert (LCJE accepts both 文件→路径 maps and `{mods:[{file,path,old,new}]}` records, converting each path to an exact-file `set`; FL converts file diffs through id matching/list positions to `set` rules)
    → save disabled-by-default user ruleset under fancy/
```

Key files: `webui/js/features.js`, `webui/app.py`, `launcher/updates.py`, `webutils/function_fancy.py`, `webutils/fancy/engine.py`, `webutils/fancy/bus.py`, `webutils/fancy/builtin_func.py`, `webutils/function_resource.py`

## 9. Config Management

```
Write: JS form change
  → pywebview.api.save_config()
  → webui/app.py                    LCTA_API.save_config()
  → globalManagers/ConfigManager.py ConfigManager.set(key, value)
  → write config.json               auto-save to disk

Read: ConfigManager.get(key)        dotted-path access, falls back to config_default.json

Key launcher config items:
  launcher.work.cdn_optimize (bool)     auto CDN optimize on launch
  launcher.work.cdn_auto_apply (bool)   auto write optimal IP to hosts
  launcher.work.cdn_cache_ttl (str)     cache validity in hours (0 = always retest)
  launcher.resource_update.enabled      enable fingerprint-gated official resource pre-download
  launcher.resource_update.localize     update official localize files
  launcher.resource_update.bundle       pre-populate Unity AssetBundle cache
  launcher.resource_update.lang_*       selected jp/en/kr localize scopes
  launcher.resource_update.jobs         concurrent download count
  launcher.resource_update.engine       auto / aria2 / builtin
  launcher.resource_update.retry_max    auto-retry rounds on transient download failure (0 = off)
  launcher.resource_update.retry_delay  seconds between retry rounds (min 5)
  launcher.resource_update.connection_limit  aria2 connections per file (1–16, default 8)

Validate: config_check.json         JSON schema mapping keys → types ("str", "bool", etc.)
          config_default.json       default values template
```

Files: `globalManagers/ConfigManager.py`, `config.json`, `config_default.json`, `config_check.json`, `webui/app.py`, `webutils/load.py`

## 10. Auto-Update

```
JS: user clicks "check for updates" or auto-check on startup
  → webui/app.py                    LCTA_API.check_update()
  → webutils/update.py              GitHub Releases API
    → webFunc/GithubDownload.py     fetch latest release info
    → compare versions              current vs latest tag
  → download & extract              fetch ZIP, extract (tempfile 临时目录，非应用目录内 updateCache)
  → webutils/update.py              Updater.install_requirements() 按包名比对（spec 归一化防误判）：
      - 新版本不再声明的旧依赖永久保留，不执行 pip uninstall；`delete_updating` 配置已移除
      - 新增/版本变动依赖在 GUI 内先用默认 PyPI 源安装
      - 默认源为网络失败 → 仅本次命令切换清华源重试；仍失败则中止文件替换，
        提示关闭系统代理/加速器后重试，不写 pending
      - 最终为 DLL 占用/权限/构建等非网络失败 → 仅该安装项写入
        %LOCALAPPDATA%/LCTA/pending_pip_ops.json；非 GUI 调用不得创建 pending
  → webutils/update.py              Updater.update_files() 替换文件（失败 return False 并还原
                                       install_requirements 写入的 pending 安装项；缓存仅清理自建
                                       临时目录，调用方传入的缓存目录保留）
  → restart required                manual program restart needed（非网络失败的依赖安装在重启后重试；
                                       更新完成提示按 pending 存在性联动"请重启程序"文案）
  → start_webui.py init_env()       下次启动：直接导入 globalManagers/pending_pip_ops.py（纯标准库，
                                       不触发 webutils 包导入），ctypes MessageBoxW 弹原生进度窗，
                                       apply_pending_pip_ops() 在加载任何第三方库之前仅重试安装
```

> 注：`perform_update_in_modal` 已把 modal_id 传给 Updater（下载阶段可取消），返回 `{"success": bool, "message": str}`；取消返回 `"已取消"` + `del_modal_list`。前端 `doUpdate` 对 `"已取消"` 走 `modal.cancel()`。

Files: `webui/app.py`, `webutils/update.py`, `webFunc/GithubDownload.py`, `start_webui.py`

## 11. Manual Update from Local Package

```
JS: user clicks "从本地更新包手动更新" in debug settings
  → webui/js/features.js            manualUpdateFromLocalZip()
    → pywebview.api.browse_file()   file picker dialog
    → confirm modal                 user confirms update
  → webui/app.py                    LCTA_API.perform_update_from_file()
    → extract zip                   validate start_webui.py + requirements.txt
    → webutils/update.py            Updater.install_requirements()
    → webutils/update.py            Updater.update_files()
  → restart required                manual program restart needed
```

> 注：`perform_update_from_file` 在依赖与文件替换之间已有 `check_modal_running` 检查点，取消返回 `"已取消"` + `del_modal_list`；前端特判 `"已取消"` 走 `modal.cancel()`。

Files: `webui/js/features.js`, `webui/app.py`, `webutils/update.py`

## 12. Drag-and-Drop File Installation

```
JS: user drags files onto window
  → js/features.js                  DragDropManager — drag counter, mask UI
    → on drop → onFileDropCallback(files)
  → webui/app.py                    on_drop() → passes file paths as JSON to JS
  → js/features.js                  setupDragDropCallback() receives files
    → pywebview.api.handle_dropped_files(files)
  → webui/app.py                    LCTA_API.handle_dropped_files(files_data)
    → webutils/drop/              evalFile() per file (detect.py → REGISTRY.detect), makeMessage() aggregation (message.py)
    → confirm modal                 user confirms operation
  → webui/app.py                    LCTA_API.eval_dropped_files(file_info, modal_id)
  → webutils/drop/eval_files.py evalFiles()
    → handler lookup:             REGISTRY.handler_for(file_type) → 对应分支处理器类
    → full/nofont:                handlers/translation.py install_translation_package() (7z support)
    → FLmod/jsononly:             handlers/archive_mod.py extract_zip_smartly() or copytree to mod_path
    → carra/rebank/bank/textFile/...:    handlers/copy_mod.py copy to mod_path
    → font:                       handlers/font.py save_cache_font() replace cache ChineseFont.ttf
    → busimport:                  handlers/bus_import.py import_bus_rules_file() to fancy/
    → update:                     handlers/update.py Updater() via webutils/update.py
    → progress:                   LogManager modal callbacks
```

> 注：`evalFiles` 中 handler 抛 `CancelRunning` 立即上抛（不再吞成 errors），`drops.py` 捕获后返回 `"已取消"`；存在错误时不推 100% 进度。前端 `setupDragDropCallback` 的 `.then` 按 success/`已取消` 分支调用 `complete()`/`cancel()`，`.catch` 兜底关闭窗口。

Files: `webui/js/features.js`, `webui/app.py`, `webutils/drop/`, `webutils/function_fancy.py`, `webutils/fancy/bus.py`, `webutils/update.py`

## 12.5 首页「一键配置」（自动启用可自动化功能 + 写入 Steam 启动项）

```
首页（dashboard-section）:
  → webui/sections/dashboard.html       「一键配置」主按钮（.setup-hero-btn）
       + 启用清单说明（setup-scope-card）+ 其余功能跳转入口（setup-links-grid）
       （原快捷入口卡片与四个状态总览卡已移除）
  → webui/js/features.js oneClickSetup()
      1) oneClickGetFancyEnabledMap()                读取文本美化启用 map（后端 get_fancy_rulesets
                                                      .data.enabled，失败回退 configCache 的 fancy_allow；
                                                      完全失败返回 null 跳过合并）
         → 合并后写入 fancy_allow JSON map（不覆盖用户其他勾选），启用「替换配置文件」规则集
      2) configManager.updateConfigValues({id: value})  批量启用可自动化配置
         （launcher-work-update=LM-G / launcher-work-mod / launcher-work-fancy /
           launcher-work-tiaozhua / launcher-work-cdn-optimize /
           launcher-work-cdn-auto-apply / launcher-work-crash-popup /
           launcher-work-gui-mode / launcher-resource-update-enabled /
           auto-check-update /
           调爪「替换」文本包 lc-tiaozhua-replace-3/5/7=true、replace-4/8=false(气泡互斥)）
         → pywebview.api.update_config_batch(configUpdates)  经 configKeyMap 映射持久化
      3) 写入 Steam 启动项：
         run_func('get_steam_launcher_status')
           → 非 lcta_current 且定位到 localconfig → doOneClickSteamWrite()
               → Steam 运行中就地 showConfirm（避免退出覆盖）
               → run_func('set_steam_launch_options', command)
                   webutils/function_steam_launcher.py set_steam_launch_options()
                   备份 localconfig.vdf.lcta.bak → 写 LaunchOptions
  ProgressModal 报表；风险（speed/input_bypass/cheat）与需手动选择
  （config API / download 汉化来源）不在此列，仅为跳转入口（cg 快捷入口已于 2026-09-05 移除）
```

Files: `webui/sections/dashboard.html`, `webui/js/features.js`, `webui/js/core.js`（configKeyMap）, `webui/js/modals.js`（ProgressModal/showConfirm）, `webutils/function_steam_launcher.py`

## 13. WebUI Startup Bootstrap

```
start_webui.py main()
  → if -launcher flag: start_launcher()        (launcher mode, see section 5)
  → else: start_webui()                        (WebUI mode)
    → init_env()                               设置 path_/is_frozen 等环境变量
    → check_webview2_environment()             WebView2 预检（与 pywebview edgechromium 探测一致）：
                                                 .NET Framework >= 4.6.2（HKLM NDp\v4\Full
                                                 Release >= 394802）检查（注册表读取失败/版本过低
                                                 仅打印警告，不阻断启动）；
                                                 64 位机器 HKLM 走 WOW6432Node\EdgeUpdate\Clients\{4个GUID}，
                                                 HKCU 走普通路径，且版本需 >= 86.0.622.0
                                                 （非数字版本号视为不可用，不因 int() 误阻断）；
                                                 PYWEBVIEW_GUI=qt 直接放行。
                                                 仅 WebView2 缺失/过旧 → MessageBox「缺少 WebView2 Runtime 或
                                                 .NET Framework 4.6.2+」+ webbrowser 打开官方
                                                 下载页 + return（不启动窗口）
    → from webutils.clr_bootstrap import ensure_clr  导入 pythonnet（netfx）
    → webui/app.py:main()                      (WebUI mode)
    → globalManagers/ConfigManager.py          init singleton, load config.json；
                                                 `from_disk` 标记 config.json 是否真实存在于磁盘，
                                                 init_config 据此判定 first_use（缺文件回退默认配置即首启，
                                                 调用 use_default() 写盘并 first_use=True）
    → globalManagers/LogManager.py             init logger
    → webui/app.py LCTA_API.__init__()         register all pywebview API methods
    → pywebview.create_window()                create native window
    → webui/index.html loads                   HTML/CSS/JS
      → js/init.js                             DOMContentLoaded → init()
      → js/features.js                         async init():
        → sections/preload.js                  loadSection('dashboard') — only dashboard preloaded
        → DragDropManager init                 drag-and-drop setup
        → initListManagers()                   creates managers (containers may not exist yet)
        → initNavigation()                     click handlers registered
    → pywebviewready event fires               JS ↔ Python bridge active
      → pywebview.api.get_startup_data()       single call returns full startup bundle
      → _pendingWelcomeContent                 deferred rendering for welcome section
      → 非首启默认 goAndShow('dashboard')     跳转「首页」（一键配置）；首启 goAndShow('welcome')
      → configManager.applyConfigToUI()        null-guarded, skips unloaded sections
      → toggle functions                       all null-guarded
      → fancyManager.init()                    null-guarded DOM access
      → check_show() / init_github() / init_log()
      → fire-and-forget:                       change_icon, init_cache, set_attr(http_port)

  User navigates to a section:
    → initNavigation async handler             await loadSection(name)
      → sections/preload.js                    fetch HTML → inject → onSectionLoaded(name)
        → [console.log]                        per-section debug log
        → section-specific init:               toggle funcs, list manager ref updates,
                                               select box values, DOM ref rebuilds
        → configManager.applyConfigToUI()      re-apply for newly injected elements
        → initTooltips() / initPasswordToggles()
      → section callbacks:                     refreshInstallPackageList, cdnManager.init, etc.
      → AnimationManager.fadeIn()
```

Files: `start_webui.py`, `webui/app.py`, `webui/index.html`, `webui/js/init.js`, `webui/js/core.js`, `webui/js/features.js`, `webui/js/modals.js`, `webui/sections/preload.js`, `webui/js/utils.js`

## 14. 调爪 Text Package Download & Import

```
User clicks 「下载(导入)调爪文本修改包」(download.html)
  → js/features.js downloadTiaozhua()
    → ProgressModal
    → configManager.updateConfigValues(collectConfigFromUI())   persist tiaozhua-install
    → pywebview.api.download_lanzou_tiaozhua(modal.id)
      → webui/app.py LCTA_API.download_lanzou_tiaozhua()
        → webutils/function_lanzou_tiaozhua.py function_lanzou_tiaozhua_main(modal_id)
          → fetch_file_list()                     qaiu /v2/getFileList?url=wwyi.lanzoub.com/b014wpn02j&pwd=fib6
          → check_tiaozhua()                      version = date in "0.xxx26.7.25.7z" filename
          → cache guard (cache_path/tiaozhua_version.txt, tiaozhua.7z)
          → download_tiaozhua()                   get_direct_download(fileId with ?webpage= token)
                                                 → download_with(parser url 302) → cache_path/tiaozhua.7z
          → if install: install_tiaozhua()        decompress_7z (7zr.exe，无 7z 时自动下载) → temp dir
              → scan root *.json → is_tiaozhua_config/is_bus_ruleset
              → import_bus_rules_file()           save as ruleset in fancy ruleset folder
```

> 注：前端 configManager 保存失败时窗口会 complete(false) 关闭；`download_with` 透传 `CancelRunning`（取消 → `"已取消"` 特判），下载失败不再被伪装成成功。

Launcher auto path: `launcher/updates.py UpdateBase.post_update` → `run_tiaozhua` (launcher.work.tiaozhua) → sets `ui_default.tiaozhua.install` → `function_lanzou_tiaozhua_main('安装调爪JSON')`.

### 14b. 调爪「替换」文本包 Download & Apply

```
User clicks 「下载并应用所选调爪替换文本包」(download.html)  或 launcher 更新后
  → js/features.js downloadTiaozhuaReplace()          (下载页手动)
    → pywebview.api.download_lanzou_tiaozhua_replace(modal.id)
  → launcher/updates.py run(): ui_default.tiaozhua.replace_* 任一启用
    → function_lanzou_tiaozhua_replace_main('安装调爪替换文本包')   (launcher 自动)
      → _select_replace_packages()       3/4/8 气泡互斥，仅留编号最小者
      → fetch_file_list()
      → for num in {3,4,5,7,8}: find_replace_file(prefix "n.") → 缺失跳过
      → 版本缓存 tiaozhua_replace_<n>.zip / _version.txt → download_with(parser 302)
      → install_replace_package(): zipfile 选择性读 `文件/*.json`
          → _sanitize_zip_member_name 校验 → 写入 resolve_replace_target_dir()
          (= get_active_lang_path + config.json lang，即 fancy 目标目录)，跳过 python/
```

> 包 6（技能被动饰品BUFF美化）永不集成（与文本美化功能重复）。独立开关在**汉化包下载页与 Launcher 页各有一份相同复选框**（下载页 `dl-tiaozhua-replace-*` / Launcher 页 `lc-tiaozhua-replace-*`，两套 id 映射同一 `ui_default.tiaozhua.replace_*` 配置键，页面间经 `bindTiaozhuaReplaceSync` 实时同步、进入页面时经 `syncTiaozhuaReplaceFromConfig` 兜底刷新，两页复选框旁均注明「与该页同步」）；三种气泡（3彩色/4无色/8旧翻译版）互斥：前端勾选其一自动取消其余两个（两页全量）并同步保存，后端 `_select_replace_packages` 兜底仅应用编号最小者。下载页「调爪文本修改包」拆为两张卡（修改包=导入规则集/替换包=覆盖文本，中间注明区别），Launcher 页「调爪替换文本包」卡移至「更新集成」之后并带锚点 `lc-card-tiaozhua-replace`。

Files: `webutils/function_lanzou_tiaozhua.py`, `webui/app_api/download.py`, `webui/sections/launcher-config.html`, `webui/sections/download.html`, `webui/js/core.js`, `webui/js/features.js`, `webui/js/utils.js`, `launcher/updates.py`, `config_check.json`

## 15. Official Resource Update — Manual and Launcher Paths

```
Manual path:
  Sidebar 「游戏资源更新」（页面内含 Launcher 集成介绍 + 跳转按钮；启用开关位于 Launcher 配置页「更新集成」，跳转带锚点 `goAndShow('launcher-config', 'lc-card-resource-update')` 直达卡片并高亮）
    → webui/js/utils.js goAndShow('resource-updater')
      → webui/sections/resource-updater.html + js/resource-updater.js
      → webui/app.py LCTA_API.resource_updater_start_update()
      → resource_updater/web_api.py ResourceUpdaterAPI.start_update()
        → background thread → resource_updater/core.py ResourceUpdater.run()
          → GameInfo.extract_tokens()            settings.json → S token; resources.assets → L token
          → GameInfo.catalog_url()               remote .hash location → matching catalog .bin URL
          → localize selected:
              …/{token}/Assets/Resources_moved/Localize/localize_<lang>.zip
              （前缀取自游戏 TextAssetPatchConfig._localizeDataPath；2026-11-26 版起
                CDN 已从 Assets/LocalizePatch/ 迁到该前缀，旧前缀在现网 token 上 404）
              → …/{token}/Assets/LocalizePatch/LocalizePatchInfo.json 列出全部文件
                Hash/Size：语言目录由 zip 提供；语言目录之外（Localize 根与 etc/）的
                文件逐文件下载并校验后落盘；同时统计 zip 与清单的 Hash 差异（只告警，
                CDN 侧 zip 可能落后于清单）
              → safe extraction into
              LimbusCompany_Data/Assets/Resources_moved/Localize/<lang>/
          → Bundle selected:
              remote catalog_S1.bin with game-compatible Unity headers (local catalog fallback)
              → bundle name/cache-key parsing → Unity cache <outer>/<inner>/__data + __info
              → failed/cancelled item removes its incomplete <outer>/<inner>/ directory
          → aria2c JSON-RPC if bundled/available; urllib fallback otherwise
        → failures: per-file WARNING logs (name + error code), collected into result["failed_items"]
          ({name, url, reason}); aria2 polling progress only logs when the finished count changes
        → transient failures auto-retry up to retry_max times with retry_delay backoff
          (aria2 error state is re-queued without cleanup; builtin downloader re-attempts the file)
        → exhausted retries run a Range probe (status + cf/x-amz headers) into failed_items[].diagnostics
        → result: service.record_update_result() merges only fully completed scopes into state,
          persists last_result {success, failed, retried, failed_items}, and re-marks nothing
          on failure — the Launcher re-runs failed scopes on the next launch
        → page shows last_result: failure list + 「重试失败项」 button (re-runs the full update;
          already-downloaded files are skipped by cache/existence checks)

Launcher path:
  launcher/main.py resource_update phase
    → launcher/gui_progress.py          (if gui_mode) shows 「游戏资源更新」phase label
    → resource_updater/service.py run_launcher_resource_update()
      → local SHA-256(LimbusCompany.exe), without an online version check
      → compare %LOCALAPPDATA%/LCTA/resource-updater/launcher-state.json
      → also verify saved localize languages / Bundle scope cover current config
      → unchanged + covered: skip
      → changed or missing scope: ResourceUpdater.run()
      → record_update_result() saves the new fingerprint only for fully completed scopes;
        failed scopes stay unmarked and re-run on the next launch
    → main.py logs failures item-by-item at WARNING ("游戏资源更新失败文件: …")
      and marks the resource-update phase red (✗) + status text in the GUI when failed > 0
```

Build path: `build.ps1` and `.github/workflows/release.yml` pin aria2 1.37.0, retry/validate the official release download, and copy `aria2c.exe` plus `COPYING` when available to `tools/aria2/` in full, compatible, and update artifacts.

Files: `resource_updater/core.py`, `resource_updater/service.py`, `resource_updater/web_api.py`, `webui/sections/resource-updater.html`, `webui/js/resource-updater.js`, `webui/css/layout-extras.css`, `webui/app.py`, `webui/sections/launcher-config.html`, `launcher/main.py`, `config_default.json`, `config_check.json`, `build.ps1`, `.github/workflows/release.yml`

## 15A. 服务器切换（已移除）→ 遗留快捷方式迁移

```
「服务器切换」功能（官服 ⇄ lethe 私服资源同步、Launcher 官服资源恢复、
桌面「开启 lethe 私服」快捷方式）已整体移除，迁往独立插件仓库
github.com/HZBHZB1234/KeepCachedVersions。

遗留迁移（启动早期，纯标准库）:
  start_webui.py init_env → _migrate_legacy_lethe_shortcut()
    → resource_updater/legacy_lethe_shortcut.py migrate_legacy_lethe_shortcut()
      若存在 %LOCALAPPDATA%/LCTA/resource-updater/server_switch/launch_lethe.cmd
      （旧快捷方式指向的脚本，先同步资源再启动私服 exe）则重写为弹窗提示：
      写 UTF-8 BOM 的 lethe_shortcut_notice.ps1（PowerShell MessageBox，Yes
      打开 GitHub 页面）→ .cmd 仅调用该 .ps1。桌面 .lnk 无需改动。
```

Files: `resource_updater/legacy_lethe_shortcut.py`, `start_webui.py`

## 15B. 游戏异常退出 → 日志导出（含启动器自身日志）

```
游戏进程退出，launcher/main.py 拿到 exit_code
  → main.py _flush_log_files()
      遍历 LogManager()._logger.handlers 的 logging.FileHandler 逐个 flush()
      （子日志器 fancy/rule_editor/llm_fancy 共享同一批 handler，刷主 logger 即全刷）
      → 保证落盘的 logs/app.log 含本次启动流程完整记录；异常一律吞掉不阻塞
  → 门控：launcher.work.crash_popup（默认 false，首页「一键配置」会开启）
      + crash_export.is_abnormal_exit(exit_code, game_process, cancel_event)
        （退出码非 0 / 非用户取消 / 游戏进程已创建 / 退出码不在
         launcher.work.crash_popup_ignored_codes 忽略列表）
  → gui_progress.py prompt_crash_export(exit_code)
      form.Invoke 同步切 GUI 线程 → 模态对话框（导出日志 / 忽略
      + 「忽略此种异常退出码」复选框，勾选后 add_ignored_exit_code 落盘、幂等）
  → 点「导出日志」→ crash_export.export_game_logs()
      collect_log_sources(include_launcher_logs=True) 组装来源：
        ├ 游戏侧  GAME_LOG_DIR/Player.log、Player-prev.log（存在才收）
        │         CRASH_DIR 递归全部文件 → zip 内 Crashes/<rel>
        └ 启动器侧 collect_launcher_log_sources()：
                  LAUNCHER_LOG_DIR(=logs)/app.log  → zip 内 LauncherLogs/app.log
                  （只收当前日志；轮转备份 app.log.* 不收——体积大、关联弱）
      → 打 zip（LCTA_游戏日志导出_<时间戳>.zip）到系统「下载」文件夹
        单文件读取失败仅跳过该文件并记日志，不中断打包
      → explorer /select 定位；无可导出内容返回 None 并提示
```

要点：
- `LAUNCHER_LOG_DIR` 是**相对 CWD** 的 `logs`，与 `LogManager` 默认 `log_dir="logs"` 对齐；
  `launcher.c` 与 `start_webui.py` 均把 CWD 设为应用目录，故打包态与开发态一致
- 导出前必须 flush，否则弹窗打包时磁盘上的 app.log 可能缺本次尾部日志
- 启动器日志单独放 `LauncherLogs/` 子目录，与游戏日志来源可区分

Files: `launcher/main.py`（`_flush_log_files` + 门控）, `launcher/crash_export.py`（`collect_launcher_log_sources`/`collect_log_sources`/`export_game_logs`）, `launcher/gui_progress.py`（弹窗文案与布局）, `webui/sections/launcher-config.html` + `webui/js/utils.js`（开关说明与 tooltip）, `tests/test_crash_export.py`, `tests/test_launcher_fixes.py`

## 16. Metadata 恢复（IL2CPP metadata 解密恢复，v2 全自动管线）

```
JS: user opens 侧边栏「Metadata 恢复」页（首次导航懒加载）
  -> webui/sections/preload.js        loadSection('metadata-recovery') -> onSectionLoaded
  -> webui/js/metadata-recovery.js    MetadataRecoveryPage.init() 刷新环境/输出目录/游戏推导状态
      (utils.js initNavigation 每次进入页面时再次 init)

步骤 1（环境检查）：JS refreshStatus() -> metadata_recovery_status()
  -> capstone_available(force) = universal/capstone_env 真实导入 + 反汇编自检
     （不再用 find_spec：装完但进程内加载不了时必须判定为不可用）；缺失时
     显示「一键安装 capstone」与检测详情；「重新检测」按钮走 refreshStatus(true)
  -> pywebview.api.metadata_recovery_install_capstone(modal.id)
  -> webui/app_api/metadata_recovery.py  -> webutils.metadata_recovery.install_capstone()
      ① 已可用则幂等跳过；② 当前解释器 subprocess pip install --upgrade capstone（逐行日志进模态窗口）；③ 缺 pip -> ensurepip 引导后重试；④ 网络失败 -> 清华源重试；⑤ 装完 capstone_env.reset() + smoke_test() 当场验证：成功 = success 且 need_restart=False（同一进程立即可用，无需重启）；pip 成功但进程内加载不了 -> 排入 pending_pip_ops + need_restart=True（下次启动自动重试）
  -> derive_game_files(ConfigManager().get('game_path')) 推导
     <游戏>/LimbusCompany_Data/il2cpp_data/Metadata/global-metadata.dat 与
     <游戏>/GameAssembly.dll，输入框为空时自动回填（可手动覆盖）

步骤 3（运行）：user clicks「开始恢复」-> ProgressModal
  -> pywebview.api.metadata_recovery_run(config, modal.id)   config={metadata_path, game_dll, expect_sha256}
  -> webui/app_api/metadata_recovery.py  后台线程 + add_modal_log / check_modal_running（取消）
  -> webutils/metadata_recovery/pipeline.py  run_recovery()
      capstone 检查 -> universal.pipeline.run()（on_log/cancel_check 贯穿）
      阶段1 locate   pe_loader.load_pe -> xorshift_scan.scan_pe 字节模板
                    + init_locator.locate 反扫函数起点 + 特征评分（无 IDA）
      阶段2 extract  extract_disasm.extract_from_disasm 指令级参数提取
      阶段3 verify   verify_structural.verify 布局自动判定 + 节段结构门
      阶段4 solve    solve_versioned.solve 锚点间隙链拼装（无参考文件）
      阶段5 rebuild  rebuild_validate.rebuild_standard + validate_standard 四重自验证
      -> 产物规范化：standard-rebuilt.dat + profile.json + run-report.json/md
      （可选）期望 SHA-256 自检门 -> verdicts.expect_sha
      阶段边界 cancel_check() 取消点；取消 -> 返回 "已取消" + del_modal_list
  -> 页面渲染 verdicts 徽标（locate/extract/verify/solve/rebuild/expect_sha）+ 输出文件列表

文件：webui/sections/metadata-recovery.html, webui/js/metadata-recovery.js,
      webui/app_api/metadata_recovery.py, webui/app.py, webutils/metadata_recovery/,
      webui/guide/metadata-recovery.md, .github/InitCode.py(js_files), tests/test_metadata_recovery.py
```

## 17. 泛用高速下载器（aria2c 独立窗口）

```
JS: 游戏资源更新页「打开高速下载器」按钮（resource-updater.js bindEvents）
  → pywebview.api.open_aria2_downloader()
  → webui/app_api/windows.py WindowMixin.open_aria2_downloader()
      → webview.create_window("LCTA - 高速下载器", webui/aria2-downloader.html,
                               js_api=Aria2DownloaderAPI()) + 主题注入
      → window.events.closed → aria2_manager.stop()（释放 aria2c 进程）

窗口初始化（webui/js/aria2-downloader.js init）:
  → api.get_state()          aria2c 可用性 + 服务状态 + ui_default.aria2_dl 配置快照
                             （默认目录经 shell.get_downloads_dir() 解析系统真实
                             「下载」已知文件夹；save_dir_exists=false 时显示
                             常驻警告 #adl-dir-warning，浏览成功后隐藏）
  → 可用则 api.start_server() → aria2_manager.start_server()
      → resolve_aria2_binary()（复用 resource_updater.core，随包 tools/aria2/aria2c.exe）
      → Aria2DlClient.start()  随机端口 + --rpc-secret + 并发/连接数/做种时间
                                （jobs/connection_limit/seed_time 来自配置）
      → 后台轮询线程 _poll_loop（1s）→ snapshot() → set_snapshot_callback 回调
          → window.__aria2DlDispatch({type:'snapshot', payload}) → renderTasks()
          显示名链：bittorrent.info.name → files[0].path 基名（全类型）→
          derive_display_name(url)（仅显示回退）

添加任务:
  → api.add_urls({urls, save_dir}) → aria2_manager.add_urls()
      → 保存目录必须已存在（is_dir 校验，不自动创建；缺失 → 报错「保存目录不存在」，
        不创建任务、不持久化）
      → 校验 http/https/ftp/magnet:? 前缀 + 去重 + 每行错误明细
      → client.add_uri(url, dir, out=None)   （不强制 out：落盘名由 aria2 按
        Content-Disposition 优先解析，哈希段 URL 不再落成长 hex 文件名；
        --content-disposition-default-utf8=true 保证中文文件名不乱码）
  → api.add_torrent({path, save_dir}) → aria2_manager.add_torrent()
      → 校验 .torrent 扩展名 → base64 → client.addTorrent()
  → 保存目录持久化 ui_default.aria2_dl.save_dir（仅任务添加成功时）

任务控制（每任务/全局）:
  → api.pause_task(gid)/resume_task(gid)/remove_task(gid)/pause_all()/resume_all()/purge_completed()
  → aria2_manager.pause()/resume()/remove()/...
      → aria2.pause → forcePause 兜底；remove → forceRemove → removeDownloadResult 兜底
  → 快照渲染：进度条/速度/大小/状态徽标；error 显示错误码+信息

磁力派生收养:
  → 磁力元数据取回后 aria2 以新 gid 派生文件下载
  → snapshot() 内 _adopt_magnet_children()：tell_active 中未知 gid 且 dir 匹配
     已完成元数据的磁力任务 → 收养进原任务记录（任务列表连续显示）

配置（ui_default.aria2_dl）:
  → save_dir/jobs(8)/connection_limit(16)/seed_time(0=不做种)
  → 窗口「保存设置」→ api.save_window_config() 持久化；修改后下次启动下载服务生效
  → 与 resource_updater 的 aria2 实例相互独立（各自进程/随机端口/secret）
```

Files: `webui/sections/resource-updater.html`, `webui/js/resource-updater.js`, `webui/app_api/windows.py`,
      `webui/aria2_downloader_api.py`, `webui/aria2-downloader.html`, `webui/js/aria2-downloader.js`,
      `webui/css/aria2-downloader.css`, `webutils/function_aria2_downloader.py`,
      `webutils/utils/shell.py`（get_downloads_dir）, `webutils/__init__.py`,
      `webui/app.py`（atexit 清理）, `config_default.json`, `config_check.json`, `.github/InitCode.py`（HTML 本地化）, `tests/test_aria2_downloader.py`



## 18. 加载页 CG 替换（锁定 + 贴图替换）

> **2026-09-05：该功能的全部 UI 入口已移除**（侧边栏 `#cg-btn` 导航按钮、首页「自定义加载页CG」快捷卡片、一键配置提示文案提及）。代码完整保留（本节调用链、cg.js/cg.html/后端 CgMixin/webutils/cg 均未改动），当前无入口可达；恢复需重新加入口标记。

原理（逆向自 GameAssembly.dll，详见 LimbusDecompile/docs/LOADING_CG_INJECT.md）:
  存档 save_slot_<id>.json = Base64(AES-256-CBC+PKCS7(JsonUtility JSON))
  密钥明文: HKCU\Software\ProjectMoon\LimbusCompany\LocalSave.LocalGameOptionData_*
  选图优先级: _forcedCharacterCgIdList > _cgIdList > 默认；ID 三态模型（2026-08-12 确认）：存档字符串 ID = "CG/<名>"(官方)/"BG/<名>"(自定义)，游戏 isFullPath = !StartsWith(ID,"CG/") && !StartsWith(ID,"BG/")，key = "Story_" + ID + ".png"（失败兜底 "Unit_" + ID + ".png"）；forced = List<LocalCharacterCGData>[{"id":N,"gacksung":bool}]（仅人格 CG，GetText="CG/{0}{1}"）；键形式 Story_CG/Unit_CG 为 catalog 索引/展示用（key_to_save_id 转换）；方案 A = forced 对象锁定（稳定，已验证）；方案 B = 注入 _cgIdList（不稳定，保存时被重建）
  bundle: %LOCALAPPDATA%\..\LocalLow\Unity\ProjectMoon_LimbusCompany\<h1>\<h2>\__data（unity_version 被抹除为 0.0.0，须 FALLBACK_UNITY_VERSION=6000.3.12f1）

锁定/取消锁定（即时写入，无备份）:
  JS: sections/cg.html + js/cg.js（CgPage，无风险门）
    -> api.cg_read(save_path) / cg_apply(save_path, forced_ids)
  -> webui/app_api/cg.py（CgMixin，写操作前 is_game_running() 拒绝）
  -> webutils/cg/save.py（注册表取 key/iv -> AES 解密 -> 改 _forcedCharacterCgIdList -> 加密写回）

扫描/预览/替换（方案 A）:
  JS: api.cg_scan_ids(modal.id, force)（ProgressModal 进度 + 取消；「强制全量重扫」复选框；返回 uncached/lockable 列表）；api.cg_apply（方案 A forced 对象）/ cg_inject_pool / cg_remove_pool（方案 B 解锁池）/ cg_preview(cg_id) / cg_replace(cg_id, img, modal.id) / cg_restore(cg_id)
  -> webutils/cg/bundle.py（ThreadPoolExecutor 增量扫 __data——v3 缓存按 bundle 路径键控（{version:3, scanned_at, bundles:{path:{size,hits}}, catalog:[...]}），同路径 bundle 不可变前提：路径存在+size 一致即跳过（零 UnityPy 打开），失效路径驱逐并清理 originals 还原数据，force=True 全量重扫，v1/v2 旧缓存（BG/ 错误 ID）作废重建，replace/restore 后同步 bundle size 防误重扫；ID = Story_CG/<名>/Unit_CG/<名>（container Story/CG/、Unit/CG/ 决定前缀）；catalog_S1.json 正则提取全量 ID 并入（未缓存仅可锁定）；Sprite 贴图引用取 typetree m_RD.texture（Unity 6 无 m_RenderDataKey PPtr）；
     替换 = set_image(原 format/mipcount) -> tex.save() -> bundle.save(packer="original") + version_player="limbus_modded"；
     原贴图字节留存 cache_path/cg/originals/ 供还原）

Files: `webui/sections/cg.html`, `webui/js/cg.js`, `webui/app_api/cg.py`,
      `webui/app.py`, `webutils/cg/save.py`, `webutils/cg/bundle.py`, `webutils/cg/__init__.py`, `webutils/__init__.py`,
      `webui/index.html`, `webui/sections/preload.js`, `webui/js/utils.js`, `webui/guide/cg.md`,
      `webui/css/components.css`（cg-chip/cg-list）, `.github/InitCode.py`（js_files）, `tests/test_cg_save.py`

## 19. 音频工具 / fsb 补丁模组（.rebank）

DLL 一键自动下载（DLL 缺失时的兜底路径）:

```
JS: sections/bank.html + js/bank.js（前端已接入）
  → pywebview.api.bank_download_dlls(force=False)
  → webui/app_api/bank.py（BankMixin 转发）
  → webutils/function_bank.py bank_download_dlls()
      已就绪（!force 且 find_dll_dir(default_dll_candidates()) 命中，source="already_present"）直接返回
      ui_default.bank.dll_url 配置 → download_with(url, tmp_zip)（source="configured_url"）
      否则官方 release → get_latest_release(*_REPO)（包装 GithubDownload.GithubRequester：
        先 update_config(ConfigManager().get("update_use_proxy", True)) 同步代理，
        GithubRequester 为惰性单例，启动期 webui/app_api/core.py init_request() 初始化）
        → release.get_asset_by_name("Fmod_Bank_Tools.zip")
        → download_with_github(asset, tmp_zip)（代理轮换 + modal 进度）
      → _extract_dlls_from_zip（校验 3 个 DLL 齐全，缺则抛 BankToolError 并清理半成品；
         写入中途失败时逐个删除已写文件防残留）
      → dest = 配置目录 ui_default.bank.dll_dir（补缺/force 覆盖场景优先）或
        default_download_dir()（%LOCALAPPDATA%/LCTA/fmod-dlls）→ 写回 ui_default.bank.dll_dir
      返回 {success, message, dir, source}（source ∈ configured_url | github_release | already_present）
```

音频工具页导出 .rebank 差分包（只含改动的 wav，rebank.json 记录 base_bank/format 等元信息）:

```
JS: sections/bank.html + js/bank.js（initBankSection；bankBusy 互斥防并发）
  → pywebview.api.bank_export_rebank(original, modded, out, name, version, author, desc, into_mod_folder)
  → webui/app_api/bank.py（BankMixin 转发）
  → webutils/function_bank.py bank_export_rebank（into_mod_folder 时复制进 get_mod_path()）
  → webutils/bank/rebank.py build_rebank()
      → fmod.extract_bank(FmodDlls, 原版 bank) 与 (模组版 bank) 各一次（FSB→WAV 解码）
        → dlls.py FmodDlls（FMOD/FSBANK ctypes 封装；DLL 定位 default_dll_candidates():
          配置 ui_default.bank.dll_dir → 环境变量 LCTA_FMOD_DLL_DIR → default_download_dir()
          → 仓库根 → tools/fmod → cwd）
      → 时长对比（wav_duration_file 3 位小数）→ modified/added → make_rebank() 打包 .rebank
```

启动应用链（.rebank 模组启动时自动补丁，补丁缓存命中免重编码）:

```
launcher: game_launch.prepare_mod()
  → sound.replace_sound(mod_folder, game_path)（enabled_mod_files 过滤 _disable；扫 .bank/.rebank 命中才起线程）
    → sound.sound_replace_thread()
        → wait_for_validation()（删最小 .bank 等游戏校验回滚，超时恢复备份）
        → .bank 模组备份为 .bak 后拷贝进 FMODBuilds/Desktop
        → launcher/bankmod.py apply_rebanks(mod_folder)
            → rebank_files_in 递归收集 .rebank（enabled_mod_files 过滤 _disable）
            → 逐模组 rebank.json base_bank 匹配游戏原版 bank（非法 base_bank 名——绝对路径或
              .. 穿越——记入 skipped 跳过）
            → 补丁缓存键 patch_cache_key(原版 bank sha256 | 模组摘要 | 质量 | 线程)，查
              %LOCALAPPDATA%/LCTA/mod-cache/bank/（rebank_cache_dir），meta.json 记录
              orig_sha256/replaced 等，命中直接复制产物（cache_hit），跳过重编码
            → 未命中：webutils/bank/rebank.py patch_banks（patch_options() 读
              ui_default.bank.quality/threads 配置，非硬编码）→ fmod.rebuild_bank（WAV→FSB）
              → atomic_write 原子替换目标 bank + 写缓存（prune_rebank_cache 按 LRU 淘汰）
            → 缺 DLL 时 FmodDlls 构造 auto_download=True → dlls.ensure_fmod_dlls()（锁内
              复查，并发只下载一次；显式 dll_dir 已配置则不自动下载，抛 BankDllMissingError）
        → 游戏退出 → restore_sound()（.bak 还原）
```

首次使用自动下载（FmodDlls 构造 auto_download=True，WebUI 与 Launcher 共用）:

```
任何需要 FMOD/FSBANK DLL 的路径（bank_extract/bank_rebuild/bank_export_rebank/
bank_convert_mod/bank_patch_full/launcher bankmod.patch_banks）:
  → webutils/bank/fmod.py 构造 FmodDlls
    → dlls.py FmodDlls.__init__（auto_download=True 且未显式指定 dll_dir 时）
    → dlls.py ensure_fmod_dlls(force=False)
        → 预先检查 find_dll_dir(default_dll_candidates()) 已就绪 → 直接返回（不下载）
        → threading.Lock 内复查缺失 DLL（missing_dlls）→ 仍缺才下载
          （并发调用方第二个线程在锁内复查后跳过，保证只下载一次）
        → ui_default.bank.dll_url 配置 → download_with；否则官方 GitHub release
          （get_latest_release + download_with_github，代理轮换）
        → 解压到 default_download_dir()（%LOCALAPPDATA%/LCTA/fmod-dlls）并写回配置
        → 失败抛 BankDllMissingError（调用方 UI 提示手动下载）
WebUI bank 页: refreshBankDllStatus 显示「缺少」时 js/bank.js requireBankDlls()
  非阻塞触发同一下载流程（toast 进度/失败提示，不锁页面）
```

Files: `webui/sections/bank.html`, `webui/js/bank.js`, `webui/app_api/bank.py`,
      `webui/app.py`, `webutils/function_bank.py`, `webutils/bank/`（dlls/format/fmod/wav/rebank/errors）,
      `launcher/sound.py`, `launcher/bankmod.py`,
      `config_default.json`（ui_default.bank.dll_dir / dll_url）, `tests/test_bank_rebank.py`,
      `tests/test_bank_fmod.py`, `tests/test_bank_dll_download.py`

## 20. Mod 镜像站集成（内置站点 / aria2 下载 / 登录态持久化）

侧边栏「常用工具」组 → `#mod-mirror-btn`（`openModMirror()`）
  → `pywebview.api.open_mod_mirror()`
  → `webui/app_api/mod_mirror.py`（ModMirrorMixin：`webview.create_window`，url = `base_url()/?embed=lcta`，1280x860，`js_api=ModMirrorWindowAPI`，单引用去重，关闭清理引用）

站点页面 → 登录（嵌入模式，embed.js 拦截 localStorage 3 键）
  → `window.pywebview.api.modMirrorBridge('save-auth', {access_token, refresh_token, user})`
  → `webui/mod_mirror_api.py`（ModMirrorWindowAPI）
  → `webutils/function_mod_mirror.py mod_mirror_save_auth`（写 `ui_default.mod_mirror.auth` JSON）
  → 下次打开窗口页面加载时 get-auth 恢复 → 登录状态跨会话持久化

站点详情页「下载标准版/下载」按钮（embed 模式，ModDetailView.vue）
  → `window.pywebview.api.modMirrorRequest({source:'lcta-mod-mirror', payload})`
  → ModMirrorWindowAPI 校验 source → 主窗口 `evaluate_js` 派发 `lcta-mod-download` CustomEvent
  → `webui/js/mod-mirror.js`（ProgressModal 进度 + 取消）
  → `pywebview.api.mod_mirror_request(payload, modal.id)`
  → `webui/app_api/mod_mirror.py`（ModMirrorMixin 转发，CancelRunning → 已取消 + del_modal_list）
  → `webutils/function_mod_mirror.py mod_mirror_request`：
      standard → `_download_aria2`（`_resolve_direct_url` 先用 requests 解析 API 域 302
        → 预签名 CDN 直链（dl.mods.lcta.top，不拦 aria2c TLS 指纹）→ `_aria2_acquire()` 取
         aria2c 单例池客户端（见下）→ 多连接下载，进度 5-85，`check_running` 取消；aria2c
         缺失/启动失败/任务 error（403 等）→ 降级 `_download_fallback`=`download_with`）
      → `_verify_expected`（size + SHA256）→ `_install_standard`（删旧同名/_disable →
         `_flatten_single_root` 展开单根目录包 → `_extract_zip_safe` 解压到
         `get_mod_path()/<name>`，下次启动游戏 launcher rglob 生效；进度 92→100；
         `_summarize_package` 汇总包内容并入完成 message）
      file → 下载到 `get_downloads_dir()` 不安装
      staging 复用：staging 目标已存在且内容 sha256 与期望一致 → 跳过下载直接复用

aria2c 单例池（并发下载共享同一实例，空闲自动退出）:
  → function_mod_mirror.py
      _aria2_acquire()        全局 _aria2_client 存活（process.poll() 未结束）→ 引用计数 +1 复用；
                               否则重建（resolve_aria2_binary + ui_default.aria2_dl 配置）
      _aria2_release()        引用计数 -1，归零记录空闲时间
      _aria2_reaper_loop()    守护线程，空闲 >30s → stop 置空（下个 acquire 惰性重建）
      stop_mod_mirror_aria2() webui/app.py atexit 注册，进程退出统一清理（不残留 aria2c）

Files: `webui/index.html`（#mod-mirror-btn）, `webui/js/mod-mirror.js`,
      `webui/app_api/mod_mirror.py`, `webui/mod_mirror_api.py`, `webui/app.py`,
      `webutils/function_mod_mirror.py`, `config_default.json` / `config_check.json`
      （ui_default.mod_mirror.base_url/auth）, `.github/InitCode.py`（js_files）,
      `tests/test_mod_mirror.py`, `webui/assets/update.md`；
      站点侧：LimbusAssetsUpload `frontend/src/embed.js` / `main.js` / `views/ModDetailView.vue`

## 15. 启动时清除「来自互联网」标记（MOTW 兼容性修复）

> 背景：资源管理器解压下载包会给整个目录的所有文件**同步**附加 `Zone.Identifier`
> ADS（要么全有、要么全无）。该标记导致 .NET 程序集（pythonnet/Python.Runtime.dll）
> 被系统阻止加载（「来自其他计算机的文件被阻止」）、可执行文件被 SmartScreen 拦截，
> 表现为「部分资源加载失败」。策略：启动时只探测**一个**探针文件，未标记零开销跳过，
> 标记则对应用根目录递归清除一次。

```
每次启动（WebUI 与 Launcher 两种模式均经此入口）:
  → start_webui.py init_env()                设置 path_（打包态 = <app>/code/）
      → _cleanup_motw_on_startup()           经 importlib.util 按文件路径直接加载
                                              webutils/utils/motw.py（避免触发
                                              webutils/__init__.py 重型第三方导入，
                                              init_env 阶段只加载标准库）
      → webutils/utils/motw.py cleanup_app_on_startup()
          → _app_code_root()                 path_ 环境变量；未设置时按 __file__ 推导
          → _probe_file()                    优先 code_root/start_webui.py，回退 motw.py 自身
          → has_zone_identifier(probe)       探测单个文件是否带 Zone.Identifier ADS
              · False → return 0（快路径，不遍历目录）
              · True  → _app_root()          打包态 = launcher.exe/launcher_debug.exe 所在
                                             上级目录（含 exe 本体），开发态 = code 根
              → clear_motw(app_root, recursive=True)   os.walk 递归删除每个文件的
                                              :Zone.Identifier ADS（\\?\ 长路径回退），
                                              返回清理文件数，best-effort 不抛错
          → 清理数 > 0 时追加写入 logs/app.log
```

Files: `start_webui.py`（`_cleanup_motw_on_startup`，init_env 内调用）, `webutils/utils/motw.py`,
      `webutils/utils/__init__.py`（导出）, `tests/test_motw.py`

## 21. 公告汉化（Notice 本地化，零注入路线）

> 背景：公告文本**不经过**官方 `Lang/` 语言包本地化系统（`Notice(NoticeDetail)` 是纯字段
> 拷贝、`LOCALIZE_LANGUAGE` 枚举只有 KR/EN/JP），所以改汉化包对公告零效果。公告存在两套
> 系统，由 `StaticDataManager.Instance.ControlCodeStaticData.isNoticeRenewal`(+0x110) 切换；
> 新系统 `NoticeManager` 从 `https://notice.limbuscompanyapi.com` 拉 `noticeMeta.json` 与
> 各篇 `noticeDetail_<id>_<lang>_<rev>.json`。可利用的两个判定特性：
> ① `NoticeManager.DownloadNoticeDetails`(0x18129EC10) 只以 `File.Exists` 判缓存命中
>    —— 文件在就永不下载；
> ② `RemoveInvalidNoticeFiles`(0x18129D9C0) 每次 meta 下载后（≥10 分钟一次）只删
>    「不在 `GetNoticeDetailFileNames(onlyValid:false)` 名单里」的文件。
> 因此把译文按**官方同名文件名**预置进 `noticeDetails/` 即可永久生效，无需注入/打补丁；
> 中文字形沿用汉化包的 TMP 全局 fallback（`TextMeshProLanguageSetter.UpdateTMP`）。

```
公告汉化页面（侧边栏「常用工具」组 → #notice-btn → goAndShow('notice')）
  → utils.js initNavigation 导航生命周期：进入 notice-section → noticePage.init()，
    离开 → noticePage.stop()（500ms 轮询 notice_get_status）
  → webui/js/notice.js → pywebview.api.notice_get_info()
  → webui/app_api/notice.py（NoticeMixin，_notice_manager() 私有名取单例）
  → webutils/notice/manager.py get_notice_manager()（模块级单例）
  → webutils/notice/core.py NoticeLocalizer.from_config()
      · 服务地址与全部策略**内置**（页面无任何配置项）：
        service_url = service.DEFAULT_SERVICE_URL（https://notice.lcta.top）、
        url_template = DEFAULT_URL_TEMPLATE、timeout=60、lang_mode='auto'、
        only_valid / verify_official / seed_meta 恒 True
      · load_meta()      GET https://notice.limbuscompanyapi.com/noticeMeta.json
                         （网络失败 → 回退本地 notice/noticeMeta.json）
      · resolve_language()  lang_mode='auto' → 由 noticeDetails/ 已有文件名后缀推断，
                         回退 EN（中文系统游戏落 default 分支使用英文公告）
      · enumerate_targets()  按语言枚举；DETAIL_NAME_RE 拒绝非法文件名
      · _classify()      missing（无文件）/ translated（sha256 与 state 记录一致）
                         / official（存在但指纹不符 = 官方原文或外部改动）

服务状态自动获取（页面加载 / 点「刷新状态」，无需用户配置）:
  → webui/js/notice.js loadServiceStatus() → pywebview.api.notice_service_status()
  → webutils/notice/manager.py NoticeManager.service_status()
  → webutils/notice/core.py NoticeLocalizer.service_status()
  → webutils/notice/service.py NoticeTranslationService.status()
      GET {base}/status（超时收紧到 STATUS_TIMEOUT=10s，体积上限 256KB）
  → 服务端 status JSON 取 state/cached/running/translated/failed 回填
    「翻译服务」「服务地址」两行（失败 → chip「无法连接」，不影响页面其余部分）

点「开始同步并汉化」→ notice_start_sync() → NoticeManager.start_sync(force=False)
  → 后台线程 threading.Thread(name='notice-localize', daemon=True)
  → NoticeLocalizer.sync(force, cancel_event, progress, deadline=None, targets_filter)
      ① seed_meta：meta 缺失时才补种（绝不覆盖，内容会被游戏重下）
      ② state.lang 与本次 lang 不一致 → 清空 state.files（旧语言文件将被游戏清理）
      ③ 逐条：not force 且本地存在 且 sha256 与 state 一致 → skipped（已汉化）
      ④ verify_official=True → 先 GET 官方原文（失败则 official_raw=None，跳过比对）
      ⑤ service.request(file_name) → GET {service_url}/noticeDetails/{file}
           （url_template 可配；失败分类 not_found/http/network/timeout/too_large/empty）
           · 响应是 {status, data} 信封（见下「翻译服务响应契约」）：
             status=ok → 取 data 作为译文；status=pending → 未命中缓存，等待重试
           · pending → 指数退避 1→2→4→8→16 秒（之后固定 16，最后一次按剩余预算
             截断）重试同一文件名，单篇累计等待上限 60 秒；等待期间受 cancel_event
             与 deadline（Launcher 启动预算）约束
           · 等待预算耗尽 → 该篇记 status=pending、result.pending=True、**停止本轮**、
             **不计入 failed**（服务端只是还没译好，剩余公告留待下次同步）
      ⑥ validate_translated(translated, official_raw) —— 硬门，不过一律不写：
           非 JSON / {"ok":false} 信封 / 缺 id·noticeType·content.list / 空 title /
           formatKey·formatValue 缺失或非字符串 / formatKey 序列与官方漂移 /
           id·noticeType 漂移  → 全部拒绝
           仅警告：sprList 漂移、标题与官方相同且无中日韩字符
      ⑦ 备份官方原文到 %LOCALAPPDATA%/LCTA/notice/originals/<file>（已存在则保留）
      ⑧ atomic_write_bytes(details_dir/<file>)  同目录临时文件 + fsync + os.replace
           （对齐游戏侧 DownloadHandlerFile 直写半截 JSON 且永不重下的历史坑）
      ⑨ 记 state（sha256/size/title/fetched_at/service/warnings）→ save_state
  → 进度经 progress(done,total,msg) 回写 NoticeManager，前端轮询刷新进度条与日志

翻译服务响应契约（服务端实现，客户端只发文件名、无需鉴权）:
  GET {service_url}/noticeDetails/{file}      （url_template 内置为 {base}/noticeDetails/{file}）
  200 + JSON 信封，由 status 决定语义:
    {"status": "ok",      "data": {…整篇公告 JSON…}}   译文就绪，data 即公告本体
    {"status": "pending", "message": "…"}               未命中缓存，客户端稍后重试
    {"status": "error",   "message": "…"}               服务端内部失败
  · data 与官方 NoticeDetail 同结构，仅 title 与 content.list[*].formatValue 为中文
  · pending 由**客户端**等待重试 —— 服务端不必阻塞请求或做长轮询
  · 拆信封在 service.parse_envelope()：缺 status → kind=protocol；
    status=ok 但无 data 对象 → kind=protocol；未知 status → kind=service_error；
    兼容旧错误信封 {"ok": false, "error": {…}}
  · 等待预算耗尽抛 NoticePendingError(reason=budget|deadline|cancelled)，
    sync() 据此分别映射为 pending / timed_out / cancelled

为什么只写一种语言的文件名:
  GetNoticeDetailFileNames(onlyValid:false)(0x18129DEB0) 每篇只返回**当前语言**的名字
  （实测 noticeDetail_200001_KR_219.json / _EN_219.json / _JP_219.json 三个不同名），
  多写的其它语言文件会在下次 meta 刷新被 RemoveInvalidNoticeFiles 删掉。

为什么 formatKey 是硬安全门:
  自创或丢失 formatKey → NoticeUIContentViewManager.FindEmptyContent 返回 null →
  sub_1807677F0（IL2CPP 空引用）抛异常 → 整篇公告正文渲染中断。
  另：HyperLink 的 formatValue 是**裸 URL**（如 https://twitter.com/LimbusCompany_B），
  绝不能翻译；SubTitle 用 <...>/[...] 包裹，翻译需保留包裹。

Launcher 集成（启动前自动同步）:
  Launcher 配置页 · 工作模式配置 → #launcher-notice-enabled（'notice.enabled'）
  → 首页「一键配置」oneClickSetup() 默认写入 'launcher-notice-enabled': true
  → launcher/main.py pipeline.on(PHASE_PREPARE_MOD, _prepare_notice_handler)
  → launcher/notice.py run_notice_sync(cancel_event)
      · notice.enabled 未开 / 模块导入失败 → {"skipped": True, ...}（静默）
      · budget = clamp(notice.launcher_timeout, 下限 5s，默认 30s)
      · NoticeLocalizer.from_config().sync(cancel_event, progress, deadline=monotonic()+budget)
      · 预算耗尽 → timed_out，只跳过剩余条目（已写入文件保持有效）
      · 服务端未命中缓存（pending）→ 等待同样受启动预算约束（预算不足即停手，
        默认 30s 预算小于客户端 60s 上限），日志记「服务端尚未命中缓存
        （已汉化 N 篇），剩余公告留待下次同步」（WARNING）
      · 任何异常只 _log_manager.log_error / log(level=logging.WARNING)，**不阻塞启动**

还原官方原文:
  notice_restore() → NoticeLocalizer.restore(files)
    · 仅当本地文件 sha256 与 state 记录一致才 unlink（已被游戏重下/外部改动 → 跳过并清状态）
    · 删除后游戏下次进大厅会重新下载官方原文

连通性测试:
  notice_test_service(file_name) → NoticeTranslationService.probe()
    · file_name 为空 → 取 enumerate_targets(only_valid=False) 第一篇
    · probe 只发**一次**请求、不等待重试；status=pending → 返回 pending=True
    · 返回 {file, title, bytes, elapsed, pending}，**不落盘**
    · pending=True 仍算 success（连接是通的，只是服务端还没译好），页面提示
      「服务可用，但该公告尚未命中缓存」

配置键（config_default.json / config_check.json 的 notice 段）:
  notice.enabled(bool)  —— Launcher 集成开关（首页一键配置默认开启）
  notice.launcher_timeout(int) —— Launcher 启动预算，默认 30s（无 UI，改配置文件）
  服务地址与其余策略**不再有配置键**：硬编码在内置常量里（页面无配置项）。
  Launcher 集成开关 `launcher-notice-enabled` 只放在 launcher-config.html 的
  「工作模式配置」卡片内（符合 AGENTS「Launcher 集成规范」），notice.html 上只有
  状态卡（含服务地址 / 服务状态自动获取）+ 集成介绍 + goAndShow('launcher-config') 跳转按钮。

服务端（tools/notice_server/，独立进程、不属于 LCTA 运行时、不参与打包；
HTTP 层 FastAPI + Uvicorn、LLM 输出解析 json_repair，
需 pip install -r tools/notice_server/requirements.txt）:
  GET {任意前缀}/{官方文件名}      （只取 basename，前缀随意）
    → 400  文件名不匹配 NOTICE_NAME_RE（顺带挡住 ../ 路径穿越）
    → {"status":"ok","data":{…}}        译文缓存命中，直接回整篇公告
    → {"status":"pending","message":…}  未命中：立刻回 pending + 后台线程翻译
        （并发已满时额外带 `reason:"busy"`，仅服务端内部/预热用来区分
         「还没派下去」与「正在翻译」；客户端只认 status，忽略多余字段）
    → {"status":"error","message":…}    最近一次失败（**只上报一次**，下次请求重新排队）
  GET / · /status · /healthz          状态页（缓存数 / 正在翻译 / 最近错误 / 预热状态）
  server.create_app(service, refresher=None)  FastAPI 路由工厂：状态页注册在 catch-all
    之前；传了 refresher 时 /status 带出 refresh{enabled,interval,languages,last_run,last}
  config.load_config()             默认值（config.py 的 DEFAULT_CONFIG，server.py 不内联）
    < config.json（translate 深合并）< CLI 参数；密钥回退 LCTA_NOTICE_API_KEY/OPENAI_API_KEY
  server.NoticeService.respond()   缓存命中判定 / 异步调度（max_concurrency 上限；
    同一文件的并发请求只翻译一次）/ 失败原因留存；缓存损坏自动删除重译
  refresher.NoticeRefresher        **定时预热（默认每 30 分钟）**：启动即跑第一轮，
    之后每 refresh_interval 秒（0 关闭，下限 60s）拉官方 noticeMeta.json
    （store.official_meta()，带 Cache-Control: no-cache 且不做内存缓存）→
    enumerate_notice_names(meta, refresh_languages, refresh_only_valid) 按语言枚举
    （白名单校验 + 过期过滤 + 去重）→ 未缓存的经 service.respond() 排队翻译
    （复用请求路径的并发上限与去重；并发已满时排队等名额，上限 120s，等不到留待下轮）；
    预热后客户端第一次请求通常直接命中 ok，不必等指数退避
  pipeline.NoticePipeline.translate()  官方原文 → build_slots → translator.translate
    → apply_translations（restore_wrapper 还原 <...>/[...] 包裹）
    → validate_payload 自检 → store.save_translated（原子写）
  translator.OpenAIChatTranslator   POST {base_url}/chat/completions，要求等长 JSON 数组；
    extract_json_array 三级容错（剥 <think>/围栏 → 严格 json.loads → json_repair 修截断/
    未转义换行/单引号/尾逗号/废话），修不回或长度/类型不符重试 max_retries 次后报错
    （宁可报错也不缓存坏结构）
  store.NoticeStore                官方原文（内存缓存）+ 官方清单（不缓存）+ 译文缓存；
    文件名白名单；原子写
  --backend fake 用 FakeTranslator（每段加 `【中】` 前缀）不配密钥先跑通链路
  --refresh-interval / --refresh-languages  覆盖预热间隔与语言
  验证：tests/test_notice_server.py（含定时预热、真实客户端 ↔ 真实 Uvicorn HTTP
    服务端端到端：状态路由 / 400 信封 / 任意前缀路由 / json_repair 容错解析）

Files: `webui/sections/notice.html`, `webui/js/notice.js`, `webui/guide/notice.md`,
      `webui/app_api/notice.py`, `webutils/notice/{__init__,paths,service,core,manager}.py`,
      `launcher/notice.py`, `launcher/main.py`（PHASE_PREPARE_MOD 注册）,
      `webui/sections/launcher-config.html`（#launcher-notice-enabled）,
      `webui/js/features.js`（一键配置 oneClickSetup）, `webui/sections/dashboard.html`,
      `webui/js/core.js`（configKeyMap）, `webui/js/utils.js`（noticePage 导航生命周期）,
      `webui/index.html`（#notice-btn / #notice-section / script）,
      `webui/css/layout-extras.css`（公告汉化段）, `config_default.json` / `config_check.json`,
      `tools/notice_server/{server,config,refresher,store,pipeline,translator}.py`,
      `.github/InitCode.py`（js_files）, `webutils/__init__.py`（导出）,
      `tests/test_notice_localize.py`, `tests/test_notice_server.py`, `webui/assets/update.md`



## 订阅工具安装管理（P6；2026-10-30 更名并接入订阅语义）

点击「订阅工具」导航（原「工具箱」）→ `toolboxManager.init()`（webui/js/toolbox-manager.js）
  → **无整页风险门控**（2026-11-01）：作弊入口在「设置与诊断」页，点击时
    先 `RiskGate.getConsent('cheat')`，未同意就地 `showConsentModal`，同意后
    `goAndShow('cheat')`；作弊页自身仍由 `cheat.html` + `cheat-shell.js` 门控
  → 页面骨架：状态条（账号/赛季/底座/游戏 + 上下文主操作，三态自动切换）
    + 四个子视图（目录 / 已安装 / 账号与订阅 / 设置与诊断）；HTML 生成全部在
    `webui/js/toolbox-views.js`（纯函数），事件用 `data-tb-action` 委托回 manager
  → 两段式状态（首屏毫秒级；在线分片失败不拖垮本地）：
    · `toolbox_status_local()`：`state.recover_if_needed(game_root)`（崩溃恢复）
      + `runtime.is_game_running()` + `install.list_installed()`（插件/文件包/非受管）
    · `toolbox_status_online()`：`season()`（公开价格/谜题开关）→ `access()`
      （登录时）→ `catalog()`（**名单对游客公开**，条目带 access_kind/
      downloadable/files）→ `current_user()` + `afdian_status()`；
      各项失败只进 `errors[part]`，前端按区域提示 + 重试
      ⚠️ **access 必须先于 catalog**：catalog 用 `get_optional_user`，过期 token
      会被降级为游客视图（downloadable 全 False）且不触发单飞刷新
    · 未登录 → 账号视图渲染登录表单（`toolbox_login` → `/api/auth/client/login`）；
      注册 / 找回密码经 `toolbox_open_site('/register'|'/forgot-password')`
      （白名单 + 系统浏览器，客户端不内嵌表单）

本地操作（**不需要联网、不需要赛季资格**）
  `toolbox_set_enabled`  → `install.set_enabled`
    启用 = 从 `.lcta-toolbox/disabled/<tool>/<release>/` 移回 `BepInEx/plugins/LCTA/<tool>/`
    停用 = 反向移动，**移出整个 BepInEx 加载树**（不是改配置布尔值）
  `toolbox_uninstall`    → `install.uninstall_plugin`（只删 manifest 记载且哈希未变的文件）
  `toolbox_rollback`     → `install.rollback_plugin`（从本地备份恢复，保持启停状态）
  `toolbox_verify_integrity` → `install.verify_integrity`（区分缺失/被改，提示修复）
  前置：`runtime.game_lock`（OS 级跨进程锁）→ `runtime.assert_can_install`（游戏运行中拒绝）

安装/更新（**一键安装契约，2026-10-30 清单驱动**）
  `toolbox_install(tool_id, release_id, confirm_foreign=False)` / `toolbox_install_runtime(...)`
    → `_toolbox_fetch_verified_manifest()`：`ToolboxApi.manifest()` → **Ed25519 验签**
      （webutils/toolbox/ed25519.py，纯 Python 实现，拒绝小阶点与 S>=L；
      缺公钥或验签失败一律拒绝）→ `install_kind` 白名单
      （bepinex_plugin_dll | runtime_zip_root，未知一律拒绝）→ files 非空
    → `_toolbox_download_all_files()`：**逐文件** `download_ticket()`（票据由服务端
      签发，file_name+sha256 必须与清单一致）→ `download.fetch_or_reuse()`
      （https 限制 + 强制 SHA256 校验 + 缓存污染重下）
    → 插件：`_toolbox_pack_plugin_stub()`（单 zip 直接复用；裸 DLL/多文件打包成
      临时 zip）→ `install.install_plugin()`；底座：`install.install_runtime()`
      （外部 loader 需 confirm_foreign 二次确认）
    → `archive.extract_zip_safe()`（Zip Slip/ADS/压缩炸弹/大小写冲突防护）
      → journal 事务提交 → manifest 原子写
  任何失败 → `state.restore_from_journal()` 回滚，不留半安装

订阅语义（页面，2026-11-01 重排为子视图）
  状态条：账号（用户名/未登录）· 赛季（名称/已解锁/未订阅）· 底座（版本/未安装）
    · 游戏目录（已就绪/运行中/未配置）；主操作三态：登录 → 刷新订阅 → 安装底座
  「目录」视图：工具条（搜索/筛选：全部·原创·转载·当前可下载·有新版本/排序：
    推荐·名称·版本序号/在网站查看/刷新）+ 卡片瀑布（封面、原创·订阅专享 /
    转载·免费徽标、安装类型、作者/分类/版本、已安装/可更新/需底座状态）
    + 详情抽屉（封面、图集、完整描述、文件清单与大小、target_dir、兼容与版本说明）
  「已安装」视图：底座卡（可更新提示与一键更新）+ 插件/文件包统一行列表
    （启停/目录/检查/回滚/卸载，卸载可勾选「同时删配置」）+ 非受管插件区
    （只列出，不自动删除或升级）+ 批量全部启用/停用 + 受管/下载目录直达
  「账号与订阅」视图：登录表单 / 用户名+登出 / 订阅来源（按月（至 expires_at
    日期）/按赛季）/ 未解锁 reason 文案；爱发电未绑定 →「关联账号」（
    `toolbox_afdian_bind_url` 取授权地址后**系统浏览器**打开，pywebview 内会 404），
    已绑定 →「刷新订阅状态」（`toolbox_afdian_refresh`，幂等）+ 手填订单号折叠区
    （`toolbox_verify_order`）；解谜仅站点 `PUZZLE_ENABLED=true` 时显示；
    「本机授权（TPM）」卡片在同一视图
  「设置与诊断」视图：游戏目录（保存 / 检查目录 `toolbox_validate_game_root`，
    只校验不落盘）+ 诊断 KV（桥协议版本/资源站地址/目录条目/已安装数/上次刷新
    + 分片错误）+ 全量完整性检查 + 旧版作弊工具箱入口 + Launcher 配置跳转
  更新检测：本地 manifest 的 `release_id`（含底座）≠ 目录 `release_id` → 「可更新」
    （版本字符串只展示，避免同版本重编译误判）
  任务坞：`toolbox_task_status` 快照（当前任务进度 + 最近 5 条历史），安装/下载
    期间 700ms 轮询；离开页面收起、回来重新拉取，关掉进度窗任务仍在后台完成

登录凭据：`session.CredentialStore`（Windows DPAPI 当前用户加密 + 原子写），
  检测到旧明文凭据时迁移后**删除**原文件

出站 HTTP（2026-11-04，修复 Cloudflare error 1010）：
  `webutils/toolbox/constants.py` 统一 `USER_AGENT = "LCTA/<版本> (Windows NT 10.0;
  Win64; x64)"`；`ToolboxApi._request`（api.py）与 `download_verified`（download.py）
  都必须显式带该 UA —— 否则 urllib 自动补默认的 `Python-urllib/x.y`，被站点
  Cloudflare WAF 按「浏览器签名」封禁（403 / `error 1010` / `browser_signature_banned`），
  导致登录/目录/订阅/授权/下载全部失败。`download.py` 另把 1010 单独识别为
  `BLOCKED_BY_SITE`（不再误报成 `TICKET_INVALID`）。CDN 域 `dl.mods.lcta.top` 同样受限。

游戏路径（2026-11-04，修复「订阅工具与设置页未共享同一份游戏路径」）：
  唯一事实来源 = 顶层 `game_path`（`webui/sections/settings.html` 的 `#game-path`）。
  读：`webutils/toolbox/config.py get_game_path()`（旧键 `ui_default.toolbox.game_root`
      仅作只读回退，读到即迁移到 `game_path`，之后不再写回）
    ← `webui/app_api/toolbox.py _toolbox_game_root()`（订阅工具桥全部动作）
    ← `launcher/toolbox_update.py _resolve_game_root()`（开局前自动更新）
  写：`config.set_game_path()` ← `toolbox_set_game_root`（订阅工具页「保存游戏目录」）
    ← 设置页 `#game-path` 的 configKeyMap 自动保存（两条路径都落到同一个键）
  选目录：`toolbox_pick_game_root()` 只校验不落盘（前端 `browseGameRoot()` 填入输入框，
  点保存才写）；保存后前端 `_syncGamePathToSettings()` 回填设置页输入框 + 配置缓存。

登录失效（2026-11-04，修复「令牌过期后不要求重新登录，只在设置里留一行小字」）：
  `ToolboxApi._request` 401 → `_refresh_once()` 失败 → 抛 `AuthRequiredError`
    （`auth = True` 机器可读标记；`code` 保留服务端 detail 原文便于排查）
  → `webui/app_api/toolbox.py _error_payload()` 认 `auth` 标记 → 统一 `code = auth_required`
  → `toolbox_status_online()`：access 片失败且 code=auth_required → `session_expired = True`
      并把 `logged_in` 改回 False（断网/403 等非 401 错误不会误判）
      另记 `_toolbox_session_expired` —— `_refresh_once` 失败会**清空 DPAPI 凭据**，
      下次 `is_logged_in()` 变 False，只靠当次 401 会让提示只闪一次；
      重新登录或主动登出时清掉该标记。
  → 前端 `toolbox-manager.js _checkSession()` → toast「登录已失效，请重新登录」+ `_promptRelogin()`
      （切账号页、聚焦用户名框；每会话一次）
  → 渲染 `toolbox-views.js statusbar()/account()`：账号格「登录已失效 · 请重新登录」、
      主操作变「重新登录」、账号页顶部 `#tb-session-expired` 横幅。

登录态变更即时刷新（2026-11-04，修复「登录状态更新后没有立即刷新」）：
  症状：在 Mod 镜像站窗口登录 / 点「同步登录态」/ 在别处登出后回到订阅工具页，
        状态条仍显示「未登录」，必须手动点刷新才对。
  根因：① 登录发生在**别的窗口**，主窗口页面收不到任何通知；② 即使收到，
        `init()` 有 15s 在线刷新节流，且 800ms 内二次 init 只 `_render()` 旧状态。
  推送：`ToolboxMixin._toolbox_notify_auth_changed(reason)`
        → `_window.evaluate_js` 派发 `lcta-toolbox-auth-changed` CustomEvent
  触发点：`toolbox_login` / `toolbox_logout` / `toolbox_sync_mirror_login` 成功后直接推；
        另有 `toolbox_status_online()` → `_toolbox_track_login_identity()`
        （`guest` / `user:<id或用户名>` / `expired` 身份**迁移**才推，首次只记基线，
         防止「刷新→查询→再刷新」自激回环）
  接收：`toolbox-manager.js` 脚本加载即注册 `bindToolboxAuthEvents`
        → `onAuthChanged()`：先记 `_authChangedAt`（页面不在前台也记），
          再 `refreshLocal()` + `refreshOnline(true)` 强制重拉
  切回：`init()` 发现 `_authChangedAt` 在 15s 内 → 跳过 15s 节流强制 `refreshOnline(true)`
        （覆盖「切走 → 去镜像站登录 → 切回」这条实际路径）
  镜像站状态卡：`webui/mod_mirror_api.py toolboxStatus()` 的游戏目录同样走
        `webutils.toolbox.config.get_game_path()`（不再读已降级的旧键）

本机授权覆盖（TPM，2026-11-05，修复「本机已有别的账号的授权时报错，无从操作」）：
  症状：点「授权本机」直接报「请先在另一账号取消授权」，而用户往往已经登录不上
        那个账号 —— 机器就此锁死，无法自助恢复。
  根因：TPM 密钥名是**固定常量** `LCTA-Authz-Device`，同一台机器上无论哪个账号
        登录，`export_public_key_der()` 导出的都是**同一个公钥**。服务端按公钥判定
        设备归属，于是第二个账号注册必然被拒。
  后端：`authz_tpm.prepare_new_key()` —— **只挑名字，不删任何东西**（顺序很关键）：
        默认名空着就用默认名；已被旧密钥占用（= 它就是上一把钥匙）则
        `new_key_name()` 生成带随机后缀的新名 —— 复用同名等于同一把私钥/公钥，
        服务端照样认定属于旧账号，等于没覆盖。
        `api.enable_device(overwrite=True)` 用新密钥注册成功**之后**才调
        `delete_other_keys(keep=...)` 清理旧密钥（默认名 + `device.json` 记录的上一名字）；
        ⚠️ 注册失败（设备数已满/网络失败）时旧密钥必须毫发无损 —— 早期实现「先删再注册」
        一旦被拒，用户既没新授权又丢了旧密钥，比原来的死局更糟。
        同时重生成 `device_id`（服务端可能按它或按公钥判重，两边都换才稳）。
        历史凭据没有 `tpm_key_name` 字段 → `key_name_for()` 回落默认名，签名不受影响。
  识别：`webui/app_api/toolbox.py _is_device_conflict(exc)` —— 同时看 code 片段
        （conflict/already/in_use/occupied/bound）与中文文案（取消授权/另一账号/
        已被授权…）。**只按 code 分支必然漏判**：服务端 code 无稳定契约。
        命中时不直接失败，回 `code = device_key_conflict` + `data.need_overwrite`，
        由前端决定（后端不替用户做「销毁旧身份」这个不可逆决定）。
  询问：`toolbox-manager.js authzEnable()` 收到该 code → `_confirmOverwriteKey()`
        （`ConfirmModal`，正文含服务端原文 + 后果说明 + 不可撤销提醒）→ 同意后
        带 `overwrite=true` 重试（最多两轮）。取消则 toast「本机密钥保持不变」，
        不写 `authz-msg`（`finally` 里的 `authzRefresh()` 会清空那段文字）。
  参数：`_as_bool()` 宽容解析 —— pywebview 有时把 `"false"` 当字符串传，直接
        `bool("false")` 会变成 True，等于用户没同意就覆盖了密钥。

Files: `webui/sections/toolbox.html`, `webui/js/toolbox-manager.js`,
      `webui/js/toolbox-views.js`（2026-11-01 新增渲染层）,
      `webui/css/components.css`（订阅工具样式段）,
      `webui/app_api/toolbox.py`, `webutils/toolbox/{paths,archive,state,runtime,
      install,ed25519,session,api,download,constants,config}.py`, `webui/app.py`（LCTA_API 混入）,
      `webui/js/utils.js`（导航生命周期）, `webui/sections/preload.js`（section 分发）,
      `webui/index.html`（#toolbox-btn / #toolbox-section / script 顺序）,
      `.github/InitCode.py`（js_files）, `webui/assets/update.md`,
      `tests/test_toolbox_{paths,state,install,ed25519,session,api,bridge,packaging,html_wiring}.py`,
      `tests/test_mod_mirror.py`,
      `docs/plans/2026-11-01-toolbox-tab-refactor.md`（重构计划）

### 2026-11-01 扩展：安装预览 / 文件包 / 仅下载 / 镜像站安装

- 侧边栏 `#cheat-btn` 改为 `data-hidden-default="1"` 隐藏项；入口移到
  `webui/sections/toolbox.html` 的「作弊工具箱（旧版功能）」卡片，
  点击 `goAndShow('cheat')`。`goAndShow()` 不再把隐藏入口重新显示。
- 「订阅工具 · 本机授权」卡片从 `sections/cheat.html` 迁入
  `sections/toolbox.html`；`authzRefresh/authzEnable/authzDisable/authzRevoke`
  并入 `toolbox-manager.js`（不再依赖 cheat 页 DOMContentLoaded）。
- 目录行新增「查看」预览：`toolbox-manager.js preview()` 用 `ModalWindow`
  展示版本/类型/访问分类/作者/简介/兼容与版本说明/文件清单/`target_dir`。
- 新增 `game_relative_files`：`webui/app_api/toolbox.py` 走
  `install.install_package()`；`webutils/toolbox/paths.py package_dir()` 校验
  签名清单里的 `target_dir`，`state.PackageEntry` 记录安装根，支持
  `uninstall_package/verify_integrity_package/rollback_package`；
  `state.Manifest` schema v1→v2 向后兼容，journal 条目带 `allowed_root`
  供崩溃回滚校验包根。
- 新增 `download_only`：不要求游戏目录，`download.save_to_downloads()`
  把已校验缓存复制到系统「下载」目录下的 `<tool_dir>/`。
- **2026-11-06 新增 `game_relative_zip`（解压包）**：清单只声明一个 `.zip`，
  客户端自己解压到 `target_dir`。桥 `webui/app_api/toolbox.py`
  `_toolbox_install_package_zip_impl()` → `install.install_package_zip()`：
  先 `archive.inspect_archive`（成员数/单成员/总大小/压缩比/大小写冲突/CRC）
  再 `archive.extract_zip_safe`（Zip Slip/UNC/ADS/设备名/尾点空格 + 可选
  `archive_prefixes` 布局白名单）解到 `.lcta-toolbox` 暂存，随后**与
  `game_relative_files` 共享** `_apply_package()` 落盘（target_dir 校验、
  目录重叠检测、逐文件备份 + journal、旧文件清理、manifest 记录）。
  卸载/回滚/完整性检查/启停全部复用 `install_package` 那一套，无需新代码。
  清单前置校验在 `_toolbox_fetch_verified_manifest()`：`TARGET_DIR_KINDS`
  决定 target_dir 必需，`manifest_bad_archive` 兜住「多工件 / 非 .zip」。
- Mod 镜像站窗口：`webui/mod_mirror_api.py` 新增
  `toolboxStatus/toolboxSyncLogin/toolboxInstallRequest/toolboxOpenToolbox/
  toolboxOpenDownloads`；安装请求只转发 `tool_id/release_id/action`，主窗口
  `toolboxManager.installFromMirror()` 重新走签名清单/票据/哈希校验。
  未登录时可把镜像站 access token 同步到 DPAPI（不导入 refresh token）。

### 2026-11-01 重构：两段式状态 / 子视图 / 任务坞

- 页面骨架重写（`webui/sections/toolbox.html`）：状态条 + 四个子视图
  （目录 / 已安装 / 账号与订阅 / 设置与诊断），去掉整页
  `data-risk-overlay="cheat"`；作弊入口改为点击时 `RiskGate.getConsent`
  就地门控（作弊页自身仍门控）。
- 渲染拆到 `webui/js/toolbox-views.js`（纯函数 `ToolboxViews.*`），
  `toolbox-manager.js` 只保留状态机/动作/事件；事件统一 `data-tb-action`
  委托，重绘不丢监听。新增 `<script>` 已同步 `webui/index.html` 与
  `.github/InitCode.py` 的 `js_files`（顺序：views 在 manager 之前）。
- 状态拆两段：`toolbox_status_local`（毫秒级、离线可用）+ `toolbox_status_online`
  （分片错误 `errors[part]`、`fetched_at`、`generation`）；`toolbox_status`
  保留为组合（旧字段 `online`/`online_error`/`catalog_error` 不变）。
- 错误统一 `{success:false, code, message}`，文案保持历史原文；新增错误码
  `no_game_root` / `manifest_unsigned` / `signature_invalid` / `install_kind_*` /
  `in_progress` / `invalid_target` 等，前端可据此分支（重试/引导/打开设置）。
- `toolbox_open_site(path)`：站点内部路径**白名单**（`/`、`/login`、`/register`、
  `/forgot-password`、`/toolbox`、`/me`）→ 系统浏览器；注册与找回密码不在客户端
  内嵌（2026-11-01 决策）。`toolbox_validate_game_root(path)` 只校验不落盘。
- `toolbox_task_status` 任务坞：`_ToolboxTaskRegistry` 记录当前任务与最近 5 条
  历史（`_toolbox_progress` 写入），安装/下载结束仍保留结果；切页/重开页面
  经 `init()` 重新拉取。抽屉与任务坞在 `init()` 时移到 `<body>`：`.content-section`
  的 `fadeInUp ... forwards` 会长期持有 transform，内部 `position:fixed` 会
  相对区块而非视口定位。
- 目录卡片化：封面/原创·转载徽标/类型/作者/版本 + 搜索/筛选/排序 + 详情抽屉
  （图集、完整描述、文件清单、target_dir、兼容与版本说明）；「可更新」按
  本地与目录的 `release_id` 比对（含底座）。已安装视图支持批量启停与卸载时
  「同时删配置」（`toolbox_uninstall(tool_id, remove_config)`）。