# 节目不是终点：按章节找到代码

节目：**只有2GB内存的旧手机，我让它离线跑起了AI助手！到底踩了多少坑？**（暂定）。YouTube未上传，链接见仓库根EPISODE_LINKS.json，暂留空；节目最终时码锁片后补齐。

|节目故事节点|仓库位置|观众可做的第一次尝试|
|---|---|---|
|AI一定要云端、大模型和新硬件吗？|README.md、docs/DEVELOPMENT.md|把愿望拆成录音、识别、检索、检测、生成、播报|
|先过32位旧系统这道门|scripts/check-device-environment.py、docs/BUILD.md|只读采集，确认真实ABI|
|0.5B模型的取舍|resources.json、tools/create_profile.py|不覆盖旧配置，生成自己的低资源配置|
|说话先录完整，再核对|android/.../PcmCaptureActivity.java、assistant/pcm.py|使用自写短句验收句尾和确认流程|
|有音乐却找不到|assistant/media.py、selection.py|自录样本建库，验证路径和格式|
|相机不必全靠大模型|compat/vivo-y51a/vision-lite/|修改支持类别的中文说明，再构建|
|声音自然了，后台却叫不醒|compat/vivo-y51a/TTS.md、api-client.py、termux-api-lite/|验证实际引擎和完成回调，按系统菜单配置必要权限|
|我该从哪里动手？|docs/QUICKSTART.md|选一个功能，带机型和最小复现参与开发|

节目用真机故事解释动机，仓库放实现和可复查边界。没有公开的个人日志和设备录像不作为观众必需材料。
