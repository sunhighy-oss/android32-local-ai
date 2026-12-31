# 构建与旧环境

## Android前端（主机开发预览）

本仓库包含完整基础源码和Y51A覆盖层，编译产物为ARMv7检测库的开发预览。应用最低API22不代表所有模块在任何API22手机都已验证。target28是此本地试用方案，不是应用商店发行配置。

需要JDK、Android SDK platform35、Build Tools35.0.0。历史离线构建器使用以下布局：

```
.android-tools/jdk/Contents/Home/       # JDK目录，可用符号链接
.android-tools/sdk/                   # SDK目录，可用符号链接
.android-tools/y51a-vision-lite/       # 经固定摘要校验的AAR和模型包
```

使用你自己的Android调试密钥 `~/.android/debug.keystore`，构建器不会生成或分发作者密钥。新开发者可用JDK的keytool创建普通调试密钥：

```sh
keytool -genkeypair -keystore "$HOME/.android/debug.keystore" \
  -alias androiddebugkey -storepass android -keypass android \
  -keyalg RSA -keysize 2048 -validity 10000 -dname "CN=Android Debug"
```

先确认目标不存在，已有密钥不要覆盖。上述为标准开发调试口令，不用于发行签名。不同开发者签名不能直接覆盖已安装的同名App；发行时应建立自己的包名和签名策略。

下载检测依赖（网络可用时；失败不跳过摘要校验）：

```sh
python3 tools/fetch_resources.py --group vision
python3 compat/vivo-y51a/build-lite-vision-app.py
```

输出 `dist/vivo-y51a/phone-assistant-y51a.apk`。基础构建器支持首次使用本地开发密钥；已有 `dist/phone-assistant-debug.apk` 参考包时仍要求新旧签名相同。没有把作者的参考APK/密钥打包进源码。

## 32位llama.cpp参考路线

原机使用b4514、静态CPU、关闭OpenMP/native/llamafile/curl，ARMv7 NEON/softfp，-j1或-j2编译。源码包及0.5B量化模型在 `resources.json` 固定摘要，可选择：

```sh
python3 tools/fetch_resources.py --group llm
```

源码解压后参考 `compat/vivo-y51a/deployment/y51a-resume-build.sh` 对madvise做旧API适配，以及 `y51a-static-backend.sh` 关闭依赖新libc++ filesystem的动态插件查找。它们是原机参考脚本，不是通用可直接执行命令；阅读后只在自己的解压副本应用。

原机CMake参数：

```
-DCMAKE_BUILD_TYPE=Release -DBUILD_SHARED_LIBS=OFF
-DGGML_OPENMP=OFF -DGGML_NATIVE=OFF -DGGML_LLAMAFILE=OFF
-DLLAMA_CURL=OFF -DLLAMA_BUILD_TESTS=OFF
-DCMAKE_C_FLAGS='-march=armv7-a -mfpu=neon -mfloat-abi=softfp'
-DCMAKE_CXX_FLAGS='-march=armv7-a -mfpu=neon -mfloat-abi=softfp'
```

不适用于无NEON机器；旧编译器/头文件仍需逐机核对。原生启动wrapper给llama-server增加 `-b 64 -ub 64`，后台配置context1024、threads2、llm_prewarm=false。以文件路径配置模型，不将其误作HTTP模型名。

## Termux与可选TTS

Android5冻结包环境需逐个核对Python、clang、cmake、ffmpeg、mpv、Tesseract等，不运行全系统升级替代适配。本仓库不分发Termux APK或已编译运行库。原机使用过以下环境，需在Termux内或受控worker里设置：

```sh
export PREFIX=/data/data/com.termux/files/usr
export PATH="$HOME/phone-assistant-y51a/bin:$PREFIX/bin:/system/bin"
export TMPDIR="$PREFIX/tmp"
export LD_LIBRARY_PATH="$PREFIX/lib"
```

调用Android系统命令时须避免Termux库环境污染。run-as仅在安装包允许调试访问时可用，不保证所有Termux发行版支持。优先在Termux本身执行必要操作。

Termux API兼容桥是GPL-3.0独立子集，接口与Termux签名必须匹配。构建脚本要求手动提供已核对的上游公开开发签名，拒绝不匹配签名；不提供卸载数据绕过冲突的流程。见该子目录COPYING及NOTICE。

新中文TTS：来源、ELF和libc补丁在 `compat/vivo-y51a/`。`build-neural-tts-compat.py`要求来源APK摘要及本地编译兼容库，不能只改APK版本就得到兼容性。步骤见该目录TTS.md。此仓库不分发重新签名后的第三方引擎APK；二次分发前需核对引擎、语音资源及其依赖各自许可。原机成功不等于全机型成功。

## 保留脚本的范围

`scripts/`还包含源项目开发诊断工具，部分面向旧主项目的安装路径或较大模型。本项目QUICKSTART及tools/是32位入门路线；未列为已验证的历史安装、更新、打包脚本，不作为Y51A一键安装入口。不要运行父项目默认依赖安装来替代本页的旧环境适配。
