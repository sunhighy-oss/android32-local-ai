# 许可与第三方组件

本仓库是多组件集合，不把所有文件笼统声明为Apache。

|范围|许可及来源|本次分发|
|---|---|---|
|原手机助手、独立开发工具、中文类别说明|Apache-2.0；作者授权源项目，见LICENSE/NOTICE|源码|
|compat/vivo-y51a/termux-api-lite/|Termux:API v0.47，GPL-3.0；上游README保留，修改范围见该目录NOTICE.md，完整条款见COPYING|源码含改动，不包含APK/签名密钥|
|TFLite运行库、SSD MobileNet|TensorFlow项目，构建时从官方来源取资源；说明见vision-lite/THIRD_PARTY_NOTICES.txt，AAR内LICENSE由构建器写入APK|资源未打包；二次分发须保留对应许可|
|llama.cpp b4514|上游项目自己的许可；兼容参考只修改旧API及静态后端发现|不含上游源码包/程序|
|Qwen、Vosk及其模型|分别以对应版本模型卡、发行许可为准|不含权重或库；固定下载来源/摘要见resources.json|
|sherpa-onnx、Piper语音及其依赖|引擎、语音模型、phonemizer分别可能有不同许可，不能只沿用本仓库Apache声明|仅兼容工具源码；不分发原APK或本地重签名APK|
|提示音|原助手现有起止提示音，随作者授权源码复用|仅两段提示音；没有其它音乐/录音|

Termux兼容桥为独立Android包，通过系统接口与助手通信；修改或分发它时继续履行GPL。不能删掉COPYING改称Apache。新TTS重打包工具可以研究和本机使用，但向观众发布引擎APK前需要额外核对所有语音及原生依赖许可证。

GPL-3.0条款文本从本机已有第三方发行包所附完整GNU通用许可文本逐字复制；未把该第三方程序纳入本仓库。文档内第三方链接仅作为来源，不声称上游支持这部旧手机或认可本项目。
