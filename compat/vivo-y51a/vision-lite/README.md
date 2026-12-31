> 迁移参考：以下为原机部署记录的脱敏副本，非通用安装步骤。新项目入口见仓库README与docs/QUICKSTART.md。

# Y51A 轻量离线拍照辨物

这是实际执行图片推理的功能，与此前仅弹出说明的按钮不同。使用 COCO SSD MobileNet V1 量化检测模型和 TensorFlow Lite 2.4.0 ARMv7 CPU 运行库，绕开旧版 llama-server 不支持多模态的问题。

支持80类常见物品，包括人、猫、狗、杯子、手机、书、椅子等；它不是通用视觉大模型，不能辨认任意物品、品牌、具体动植物品种。介绍来自本项目编写的中文类别说明表，不由0.5B语言模型猜写。结果以“可能识别到”呈现，低于0.55参考分数的检测不展示；没有可靠命中时明确提示无法识别。参考分数不等于实测准确率，范围外物品仍可能被错认。

## 使用入口

安装0.4.4-y51a/versionCode9后，在镜头页点击“拍照辨物 · 离线试用”，进入独立页面：

1. 开启取景，确认画面并对准主体。
2. 点击“拍照辨物”，或者选择一张本地照片。
3. 查看可能的物品名称和简短介绍；使用现有中文TTS自动朗读，可再次点击朗读。

该页面不提交OCR、翻译或语言模型任务，不上传照片。运行库、模型和中文说明已打包进APK，安装后推理不需要联网。取景相机、推理句柄、临时输入和模型副本按生命周期释放；选图最多12MB，解码缩小至最长边约1280像素，模型输入为300×300的uint8 RGB。CPU线程数为2，不使用GPU或NNAPI。

## 实机证据

在用户的vivo Y51A（API22、32位ARMv7）上，用与App相同的检测代码和运行库经app_process实际执行：

| 测试图片 | 结果 | 推理耗时 |
| --- | --- | --- |
| TensorFlow示例狗照片 | 狗 | 486ms |
| TensorFlow示例人物照片 | 人、领带 | 489ms |
| 全黑空白图片 | 无可靠命中 | 475ms |

探针进程PSS约12–15MiB，仅代表该探针，不能作为完整相机/TTS App的内存用量。测试照片未打包进App；只在本地测试缓存中保留。两张示例照片和一张空白图不能证明总体准确率。

记录：`device-results/vivo-y51a-deploy-20261231/vision-lite-probes.json`。新APK构建、签名与内置模型校验通过。手机已安装0.4.4-y51a，已通过UI打开辨物页并显示真实交互产生的中文名称与简介；App诊断记录一次杯子类别命中，推理316ms。用户随后反馈“功能正常”，实际功能验收通过。完整记录见同目录`vision-lite-acceptance.json`；没有据此推算总体准确率，也没有将探针进程内存当作完整App内存。

## 构建和来源

资源缓存：`.android-tools/y51a-vision-lite/`。运行库和模型压缩包在构建时校验固定SHA-256，来源与校验值见`build-lite-vision-app.py`和`dist/vivo-y51a/vision-lite-resources.json`。

```sh
python3 compat/vivo-y51a/build-lite-vision-app.py
python3 compat/vivo-y51a/tests/build-lite-vision-probe.py
```

输出：`dist/vivo-y51a/phone-assistant-y51a.apk`，保留同一包名和debug签名。此构建器只在临时副本中扩展原离线构建流程，加入ARMv7原生库、模型与中文说明，不修改主项目封板源码。`build-phone-app.py`仍是早先说明按钮版本的基础构建器；今后维护可用辨物版请使用本目录上方的`build-lite-vision-app.py`，避免误退回说明入口。

Maven运行库与Google官方模型下载地址、许可证说明见`THIRD_PARTY_NOTICES.txt`。APK包含官方AAR内的完整LICENSE。部署资源下载脚本位于`../deployment/y51a-fetch-lite-vision.sh`，仅用于安装资源；实际识别不调用这些下载地址。
