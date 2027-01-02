# Android32 Local AI｜32位旧手机本地AI助手

[English README](README.en.md) · [English release notes](docs/RELEASE_NOTES.en.md) · [Contributing in English](CONTRIBUTING.en.md)

**让一部约2GB内存、Android 5.1.1、ARMv7软件环境的旧手机，重新成为一个可以二次开发的离线助手。**

从 vivo Y51A 的真实部署中提取，包含Python后台、Android前端、PCM/Vosk识别接口、音乐媒体库、OCR/阅读能力，以及轻量物品检测和旧版中文TTS适配源码。推理在本机运行，安装资源需要下载。

这是开发底座，不是全机型一键刷机包。**已测：vivo Y51A / API22 / armeabi-v7a。** 其它32位机型、非NEON处理器或不同Termux签名需要单独适配。小模型回答慢且会错；不以“2GB能跑”承诺实用速度。

**先选路线：**64位系统及运行环境优先到[标准手机助手开源项目](https://github.com/sunhighy-oss/phone-assistant)；本项目主要面向32位旧Android兼容。具体判断见[项目选择指南](docs/PROJECT_SELECTION.md)，不要只看CPU宣传或内存容量。

- [从哪里开始](docs/QUICKSTART.md)：先只读自查，再按一个功能逐步搭建。
- [架构与二次开发](docs/DEVELOPMENT.md)：哪些任务交给哪个模块，如何替换它。
- [构建与旧系统适配](docs/BUILD.md)：独立构建、原生运行库、签名和旧环境边界。
- [节目与代码对照](docs/EPISODE.md)：跟着节目找到对应源码和小实验。
- [真机验收范围](docs/VALIDATION.md)：已测、未测分开列出。
- [许可与第三方组件](docs/THIRD_PARTY.md)：应用Apache-2.0；Termux API兼容桥独立GPL-3.0。

## 最小尝试

电脑已安装ADB、手机开启USB调试并授权后：

```sh
adb devices -l
python3 scripts/check-device-environment.py --serial YOUR_DEVICE_SERIAL
python3 tools/check_source.py
```

第一条采集脚本只读，不安装、不精简系统、不启动手机服务。输出报告保存在忽略的device-results/，不要把带个人设备信息的报告直接提交到公开仓库。

## 能力如何分工

|目的|组件|这部手机上的边界|
|---|---|---|
|对话|量化Qwen2.5-0.5B + llama.cpp CPU|低资源试用，复杂知识不可靠|
|听写|Android PCM + Vosk small-cn|先核对文字再执行|
|音乐|本地索引、全文/近似检索、选择队列|用户自行提供合法音乐；不包含曲库|
|读字|Tesseract + 中文/英文数据|OCR质量依赖照片和语言数据|
|辨物|TFLite 2.4 ARMv7 + SSD MobileNet|80类常见物品；不是通用视觉大模型|
|朗读|系统TTS + 可选Piper兼容方案|中文自然度获原机用户认可；新设备须复测|

模型、APK、原生二进制、密钥、私人配置、用户媒体、原始日志和录像不随源码包分发。不能直接从本仓库获得完整可安装环境；所需下载和构建步骤见文档。

本地项目已建立；拟发布到 `sunhighy-oss/android32-local-ai`，**远端发布尚未完成**。当前节目尚在制作，YouTube链接待成片上传后补入 `EPISODE_LINKS.json`。
