# 从一个可完成的小动作开始

先阅读[项目选择指南](PROJECT_SELECTION.md)。64位用户优先转标准项目，本页继续讲32位旧环境。

## 1. 看清自己的手机

主机运行README中的只读自查。核对SDK、CPU实际ABI、内存与可用内部空间。扩展卡容量不等于运行内存。原机约2GB内存、ARMv7、API22，有NEON；不是所有同容量手机都相同。

Termux、API、Boot的安装来源和签名必须匹配。本项目不提供通用精简清单，也不让你卸载Termux来解决签名问题。已有数据先正常备份。旧Android无法直接照搬现代Termux包安装教程；先解决已有环境能否运行Python、clang/cmake及需要的媒体/OCR工具，见BUILD.md。

## 2. 不接模型，先把后台跑通

Python后台使用标准库为主。先在电脑建立隔离环境检查，再转到手机，不要把桌面成功当成手机成功：

```sh
python3 tools/check_source.py
python3 -m unittest discover -s compat/vivo-y51a/tests -p 'test_tts_response.py'
python3 -m unittest discover -s compat/vivo-y51a/tests -p 'test_hebrew_translation.py'
```

手机推荐布局仍使用原机已验证的 `~/phone-assistant-y51a/phone-assistant/` 放本仓库源码，旁边放配置、bin及数据。这样Y51A前端的后台启动路径才一致。若改目录，同步修改前端与启动脚本，不只改配置文件。

```sh
# 在手机Termux中，进入上面的源码目录后执行；只生成新配置，不启动服务。
python tools/create_profile.py --output ../config.json \
  --model /YOUR_STORAGE/models/qwen2.5-0.5b-instruct-q4_k_m.gguf \
  --llama-bin /YOUR_HOME/phone-assistant-y51a/bin/llama-server \
  --music-dir /YOUR_MUSIC_DIRECTORY
```

将示例路径改为自己的真实路径。生成器拒绝覆盖已有配置，默认关闭播报、持续唤醒和LLM自动启动。先配置资源，再逐项启用。模型文件和本机原生运行程序不是一个东西。

后台路径准备好后，可运行：

```sh
ASSISTANT_CONFIG="$HOME/phone-assistant-y51a/config.json" bash scripts/service.sh start
```

此时模型、识别等未配置的功能不能工作。只先检查状态页，再加一个功能。Android 5环境可能还需为服务脚本设置PREFIX/PATH/LD_LIBRARY_PATH，示例见BUILD.md，不套用电脑环境变量。

## 3. 一次只加一个模块

1. **语音输出**：先用现有系统TTS读一句自写中文；兼容桥只在签名匹配时使用。
2. **音乐**：先索引一个含自录音频的小目录，确认单曲播放/停止，再加全文搜索。
3. **对话**：校验模型来源与摘要，准备原生llama-server，先命令行问一句，再接后台。配置 `llm_autostart` 前确认程序可用。
4. **识别**：准备Vosk ARMv7库及small-cn模型，配置 `vosk_library`、`vosk_model_archive`、`vosk_model`，测试PCM→文字核对；不跳过确认。
5. **OCR/朗读**：准备Tesseract语言数据及相应文件解析依赖，先用自己写的短文。
6. **辨物**：构建含轻量检测资源的兼容前端，先测常见物品，详情见vision-lite说明。

复现不要求先上新TTS。Piper兼容包是最后的可选进阶项目；普通系统TTS可先把流程走通。

## 4. 真实验收

从提示音后开始说话；核对文字再发送。分别验证播放停止、照片上传、朗读暂停继续、冷启动播报。最后才配置Termux:Boot并完整重启。vivo后台启动和关联启动是系统设置，不靠重试代码代替。其它厂商菜单可能不同。
