> 迁移参考：以下为原机部署记录的脱敏副本，非通用安装步骤。新项目入口见仓库README与docs/QUICKSTART.md。

# Y51A 离线中文语音适配（2026-12-31）

用户试听新语音后确认：“比原来明显自然，语速合适”。现采用 sherpa-onnx/Piper `zh_CN-huayan-medium`，语速和音调均为1.0，离线合成。该单一中文音色不等同于情感配音或多语言语音包。

## Android 5 兼容处理

官方2.0.4 ARMv7包在此机因原生库缺少旧链接器要求的 `DT_HASH` 而崩溃。1.12.14同样需要兼容处理。本地兼容包在保留模型资源原字节的基础上补充 ELF SysV 符号查找表，并为旧 libc 提供必要接口；这不是未经修改的官方安装包。

- `elf_sysv_compat.py`：仅处理32位小端ARM共享库，保留符号序号及重定位，验证导出符号可查找。
- `tts_legacy_libc.c`：适配 atfork、GNU strerror_r 和带边界检查的 write 接口。
- `deployment/y51a-build-tts-legacy.sh`：在手机编译兼容库。
- `build-neural-tts-compat.py`：校验来源APK、重打包、签名、验证模型资源未变。安装包与来源摘要见 `dist/vivo-y51a/neural-tts-y51a-compat.json`。
- 安装包为 `dist/vivo-y51a/neural-tts-y51a-compat.apk`，使用本地调试签名。新安装或迁移时须先核对签名，不能直接覆盖不同签名的官方包。

引擎包名：`com.k2fsa.sherpa.onnx.tts.engine`，已通过系统界面移至内部存储。vivo i管家中已允许该引擎后台自启动，并允许 Termux API 兼容桥关联启动它；无需关闭全局启动管理。

## 已部署配置

助手0.4.5-y51a/versionCode10；Termux API兼容桥0.48/versionCode48。系统默认引擎改为上述中文引擎，后台shim跟随系统默认，语速1.0、音调1.0。辨物播报也使用1.0；文档朗读普通模式使用默认引擎，原有其它风格仍只是语速、音调调整。

后台及文档朗读分段缩短到约60字符，减少单次等待。文档进度继续使用原有UTF-16偏移规则。后台修改只在Y51A设备副本，原版源码保持封板。

兼容桥必须收到真实合成完成回调才返回成功，并检查实际绑定引擎，拒绝Android悄悄回退到Pico。初始化等待上限40秒，播报完成等待上限180秒；Python客户端拒绝空应答或无效完成计数。

设备备份：`$HOME/phone-assistant-y51a/tts-backups/20261231-152355`。本轮切换前系统默认为eSpeak，rate/pitch设置项未设置（null）；备份脚本在Termux身份下不能可靠读取这些系统项，以此人工核对记录为准。

## 验证及边界

真实原生合成成功：示例音频3.46秒，模型加载16.32秒、合成7.40秒、测得PSS约104MiB。随后经实际Android TTS服务及Termux API验证成功。允许后台启动后，清除缓存进程再调用默认引擎成功，整次短句含播报12.26秒；连续短句11.108秒。不存在的引擎被明确拒绝。主机端3项完成应答校验测试通过。

证据：`device-results/vivo-y51a-deploy-20261231/tts-native-synthesis.json`、`tts-profile-verification.json`、`tts-acceptance.json`。冷启动测试不是整机重启验收；长文连续朗读、新引擎下暂停续读和辨物页面的真实交互尚需日常使用复核。旧eSpeak保留，可以在系统“文字转语音输出”中切回；恢复后台代码前应核对备份及当前任务状态，避免覆盖后续修改。

用户提供的录音只用于本地排查，未加入项目或公开素材。
