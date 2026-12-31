> 迁移参考：以下为原机部署记录的脱敏副本，非通用安装步骤。新项目入口见仓库README与docs/QUICKSTART.md。

# vivo Y51A 低资源部署

本目录仅适配 vivo Y51A（Android 5.1.1/API22、ARMv7用户空间、约2GB内存），与2026-12-29封板版本分开管理。原版Android源码、后台源码和原APK不因本次适配修改；设备中的独立副本有启动环境和APE索引格式适配。

## 设备布局

- 程序：`/data/data/com.termux/files/home/phone-assistant-y51a/phone-assistant`
- 配置：`/data/data/com.termux/files/home/phone-assistant-y51a/config.json`
- 启动入口：`/system/bin/sh /data/data/com.termux/files/home/phone-assistant-y51a/start.sh start`，可将最后一项改为status/restart/stop。
- 模型及OCR数据：`/storage/sdcard1/Android/data/com.termux/files/phone-assistant/`
- 曲库：`/storage/sdcard1/Music`，已建立1749首索引（含13首APE）；未搬动、删除或修改用户音乐。
- 本地HTTP后台：`127.0.0.1:18765`；模型服务按需在`127.0.0.1:8081`启动。

只把模型/语言数据放在扩展卡，原生程序和Python环境留在内部Termux目录。专属扩展卡目录已实测读写可用；移动或卸载Termux前应另行备份该目录。

## 当前方案与边界

- Qwen2.5-0.5B-Instruct Q4_K_M，context1024、threads2、batch64，关闭模型启动预热。
- llama.cpp b4514，静态CPU后端；API22兼容补丁见deployment中的构建脚本。首次自我介绍任务43.163秒，不能承诺快速响应或与4GB原机相同的回答质量。
- 官方Vosk 0.3.75 ARMv7库及small-cn-0.22模型；使用原生PCM手动录音、先核对后执行。Vosk不绕过原版手动核对限制，不启用全局识别或持续唤醒。
- 中文TTS现采用本地兼容版 sherpa-onnx/Piper，语速1.0、音调1.0。已修复Android5原生库兼容和vivo后台启动限制；用户确认比原来明显自然、语速合适。冷启动调用、连续播报和缺失引擎报错验证通过，旧eSpeak保留。兼容包来源、构建、验证范围与回退说明见[TTS适配记录](TTS.md)。
- 本机有限Termux API兼容桥：从上游v0.47选取TTS、媒体播放、录音实现，使用匹配设备Termux的上游公开开发签名。它不是官方完整插件，无电话、短信、联系人等API。receiver以签名权限保护。
- Python API socket客户端只接受同UID peer；仅shim路径影响本部署，不替换系统Termux API工具。mpv通过本部署shim选OpenSL ES，避免常驻PulseAudio服务器。
- OCR为Tesseract4.1，中英文tessdata_fast，固定上游revision并校验Git blob。其它OCR语言未部署；翻译质量受小语言模型限制。
- 2026-12-31翻译排查：两次请求在参数校验阶段返回400，尚未进入模型；独立短句“你好。”译英文任务成功（translation_s=54.363，含当次启动等待），不能据此宣称长文或全部语言通过。Y51A 0.4.1/versionCode6增加空原文提示、4000字长度检查和主动“恢复识别原文”按钮，不自动覆盖用户草稿。已构建校验并推送安装器；安装和用户原场景复测待确认。原先400的具体输入未记录，不能断言原因为空文本。
- 语言选择入口：0.4.2/versionCode7在每张识字结果卡片加入“选择翻译目标”，用可滚动的语言对话框选择并保存目标，仍需主动点击翻译。解决结果区与页面顶部语言选择器相距较远的问题；不自动提交翻译、不覆盖原文。需安装后在真机复测选择与目标语言输出，未宣称各语种翻译已全部通过。
- 希伯来语请求适配：`hebrew_translation.py`与`patch-hebrew-backend.py`只作用于Y51A独立后台。失败任务各1039字符，模型日志显示固定180秒超时并取消推理；改为每段最多180字符/360 UTF-8字节、每段600秒等待、最多384输出tokens。逐段记录`translation_progress`，拒绝非希伯来文字输出、截断结果和部分完成的任务，不自动重试。文字脚本检查不等于翻译准确性：修复前的短句实测虽然输出希伯来文字，却存在语义偏差。原文较长时处理仍可能很慢；希伯来语能力受0.5B模型限制，不能据此宣称准确。设备补丁会备份core.py；后续同步源码时需重新应用该独立补丁，主项目源码保持封板。
- 希伯来语修复验证：5项单元测试通过；手机短句请求成功（41.816秒）；自建150字中文测试分2段完成，翻译196.870秒、自动播报116.070秒，任务成功。记录见`device-results/vivo-y51a-deploy-20261231/hebrew-*.json`。验证的是执行链路与文字脚本，不是专业翻译质量；用户原1039字全文尚未重新验收。无需重新安装App。
- pypdf4.3.1、OpenCC0.1.7安装于本项目vendor；antiword/ffmpeg/mpv等来自Android5冻结仓库，没有全系统升级。
- 不部署Whisper small或视觉模型。Y51A前端隐藏未部署的持续唤醒、系统语音、Whisper/旧录音和辨物入口，保留PCM、拍照读字、翻译、文档及音乐等入口。
- 辨物入口调整（0.4.3/versionCode8）：按用户要求，在镜头页保留“拍照辨物 · 暂未启用”按钮，点击仅显示用途与本机限制说明。现有ARMv7 llama-server实测拒绝`--mmproj`（exit1），视觉模型和投影文件均未配置；没有下载模型或进行图片推理，不能宣称该机绝对无法运行所有视觉方案。目前采用说明入口，未接到翻译、拍照或模型请求。构建和原debug签名校验通过，APK已推送并打开手机安装器；用户安装及按钮真机点击待验收。此前隐藏辨物入口的说明由此项取代。
- **实际辨物试用（0.4.4/versionCode9）取代上述说明入口**：已部署并在手机执行TensorFlow Lite ARMv7 + 约4MB SSD MobileNet量化检测模型，测试狗、人物及领带成功，空白图无可靠命中，单次推理约0.5秒。App增加独立的拍照/选图、本地名称与简介、现有中文TTS朗读页面。范围为80类常见物品，不能视作通用视觉大模型；无需联网推理，也不占用小语言模型生成介绍。已核对手机安装版本、打开辨物页面并观察实际结果；用户反馈“功能正常”，验收通过。维护本版本使用`build-lite-vision-app.py`；完整说明见[vision-lite/README.md](vision-lite/README.md)。

## 前端授权修复

部署时后台重启导致原客户端缓存授权过期；照片POST返回401，Android5流式上传未按预期恢复。兼容包在修改请求前刷新授权，并识别HttpRetryException中的401，只允许已被拒绝的请求更新授权后重试，不对任意网络错误重放指令。

已在本机Android运行时测试：ApiClient先缓存旧授权→独立控制脚本重启后台→同一ApiClient上传自动生成的JPEG，任务成功。用户在兼容包更新后确认真实拍照读字正常。没有取消服务端授权或放宽Host检查。

## 构建与维护

`build-phone-app.py`在临时目录应用Y51A覆盖层，调用已有离线构建器；产物为`dist/vivo-y51a/phone-assistant-y51a.apk`，包名不变、versionCode8、保留原debug签名，主APK不覆盖。覆盖层保存在phone-app-overlay，回归探针在tests。

`build-api-lite.py --upstream-key <官方v0.47源码中的app/dev_keystore.jks>`构建本机API子集。只接受已核对的开发证书，不卸载或清除Termux来规避签名冲突。上游源码与许可证说明见termux-api-lite。

deployment保存分阶段脚本和资源来源收据，不是可无条件重复执行的一键脚本；涉及安装、重启和配置写入的步骤应结合设备现状执行。

## 验收进展

见`device-results/vivo-y51a-deploy-20261231/validation.json`及[环境评估](../../docs/analysis/vivo-Y51A环境评估-20261231.md)。

- 用户确认PCM识别→核对→回答→播报流程正常，中文播报及提示音可听；后续新引擎试听确认明显自然、语速合适。
- TXT/DOCX/EPUB/PDF合成样本解析通过；DOC仅安装antiword，未用DOC样本验收；用户确认样本文档朗读、暂停、继续正常。
- OCR合成英文图可运行，将“HELLO 123”读成“HELLO 125”，不作为准确率通过；用户在兼容包更新后确认真实拍照读字正常。
- 开机插件已安装打开，脚本已配置，插件已通过系统应用信息页移至内部存储，完整重启验收已通过：新boot-id、开机脚本状态码0、锁屏时后台健康接口ready，期间未手动打开Termux或启动后台。持续唤醒仍按低资源配置关闭。
- 本机单曲播放、停止及APE解码播放已验证；完整多曲队列、备份往返、长时待机仍未验收。

## 2026-12-31 自启动验收完成

首次重启解锁后仍无后台，随后在vivo i管家的“软件管理 → 权限管理 → 自启动管理”中发现Termux、Termux:Boot、API兼容桥和助手均被禁止。通过原生设置页面只允许这四项，并允许eSpeak关联启动；恢复原启动流程的Termux保活调用，加入启动日志时间戳。第二次重启后仍锁屏即已有后台进程，健康接口ready，启动日志11:18:18进入、11:18:25退出0。详见startup-verification.json；首次失败证据保留于startup-first-attempt.json。

Termux和Boot已通过系统应用信息页移至内部安装区；系统外置默认安装位置未改变。以后更新这两个包时应复核安装位置和vivo自启动设置。保活调用会保持Termux后台服务，若以后要停用助手，可另行停止服务并释放Termux唤醒锁。

本次基础部署及已列核心人工验收完成。发音质量后续已通过新引擎试听验收，详见TTS适配记录；不将该次重启证明扩展为长时稳定性、音乐队列、覆盖恢复或重启后的真实语音对话验收通过。

## 音乐库路径修正与APE兼容

媒体库为空的原因是部署时指向了默认空Music目录，实际文件位于扩展卡i音乐目录。已备份配置及SQLite索引，改用实际路径，完整读取1736首既有支持格式的标签，随后确认其余13首为APE并验证底层解码与播放。在本机独立assistant/media.py扫描扩展名列表中加入APE，增量补齐13首，最终1749首、标签错误0。原版主项目媒体源码未改；本机补丁有源码哈希及备份，后续更新设备源码时须保留或重新应用这一兼容补丁。

曲名搜索、简繁体搜索一致性、单曲播放与停止、APE短时播放均通过；最后播放器已停止。证据见music-final-verification.json等记录。完整重启启动机制沿用已通过的配置，本次只重启后台加载曲库路径，未额外重启整机。
