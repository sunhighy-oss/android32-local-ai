# 架构与二次开发

```mermaid
flowchart LR
    UI[Android界面] --> PCM[PCM录音]
    PCM --> V[Vosk离线识别]
    V --> Review[用户核对文字]
    Review --> API[Python后台]
    API --> L[llama.cpp / Qwen]
    API --> M[音乐索引与播放]
    API --> O[OCR与文档解析]
    UI --> D[TFLite物品检测]
    L --> T[系统TTS]
    O --> T
    D --> T
```

|你想改什么|源码入口|先做的小实验|
|---|---|---|
|识别和录音|android/.../PcmCaptureActivity.java、PcmEndpoint.java；assistant/pcm.py、vosk_runtime.py|自写短句、句尾完整、核对后发送|
|模型与回复|assistant/core.py、reply_policy.py、scripts/service.sh|固定问题记录整次耗时，区分加载/生成/播报|
|音乐检索|assistant/media.py、selection.py|自录音频标签和简繁别名，不用私人曲库做公开夹具|
|阅读与进度|assistant/reading.py；android/.../ReaderActivity.java、ReaderSegments.java|中文、标点、emoji的UTF-16进度恢复|
|辨物|compat/vivo-y51a/vision-lite/src/.../LiteObjectDetector.java、categories.tsv|改一个已支持类别的中文说明；换模型须同时适配输入/输出/标签|
|语音桥接|compat/vivo-y51a/api-client.py、termux-api-lite/src/.../TextToSpeechAPI.java|缺失引擎应报错，不能空应答假成功|
|Android5链接兼容|compat/vivo-y51a/elf_sysv_compat.py、tts_legacy_libc.c|仅对明确来源的ARMv7目标库操作，保留原文件|

上表android/...省略的前缀为 `android/app/src/main/java/local/phone/assistant/`。

低资源预算原则：大文件放合适存储，原生可执行环境留内部；上下文/线程受控，模型按需加载；用适合任务的工具，避免把OCR、检测、检索都变成大模型生成。更换新模型仍须核对许可证、内存、支持架构与实际质量。

本仓库直接保留源码快照，开发不依赖父仓库。兼容构建器在临时目录修改基础前端；维护辨物版使用 `build-lite-vision-app.py`，不要用旧说明按钮构建器作为最终产品。

建议贡献顺序：报告机型/API/ABI→给出不含隐私的最小复现→修改一个模块→本地测试→实机交互验收。提交时说明改变的行为和可观测结果。不要提交模型、密钥、原始录音、私人日志或曲库。
