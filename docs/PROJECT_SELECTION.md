# 先选项目，再下载模型

|实际软件环境|建议入口|还要核对什么|
|---|---|---|
|64位Android，且Termux运行环境也可用64位|标准项目：[sunhighy-oss/phone-assistant](https://github.com/sunhighy-oss/phone-assistant)|Android版本、可用内存、依赖和具体功能；标准安装主线为Android7+|
|64位Android，但当前Termux只有32位|先核对Termux发行来源与可用ABI，再决定路线|不为切换架构直接卸载已有环境；保留数据，区分CPU/系统/运行时|
|32位ARMv7旧Android，接近本次Y51A条件|本项目Android32 Local AI|NEON、API、工具链、签名、内部存储及厂商后台权限|
|64位但Android低于7|优先参考标准项目架构，旧环境单独评估|不能因为64位就承诺标准自动安装器支持|
|x86、无NEON的旧ARM或其它未验证平台|先只读自查与评估|本项目ARMv7检测库不适用，不能直接安装即保证功能|

两条路线的关系：标准项目是常规开发入口，本项目保存旧系统和32位环境的兼容经验；不把所有观众导向更窄的旧环境。二者不是按“2GB/4GB”机械划线，64位手机内存不足时同样需要小模型和资源预算。

电脑只读命令：

```sh
adb -s YOUR_DEVICE_SERIAL shell getprop ro.product.cpu.abilist
adb -s YOUR_DEVICE_SERIAL shell getprop ro.product.cpu.abilist64
adb -s YOUR_DEVICE_SERIAL shell getprop ro.zygote
adb -s YOUR_DEVICE_SERIAL shell getprop ro.build.version.sdk
```

在手机Termux内（已经有Python时）检查当前运行时：

```sh
python -c 'import struct; print(struct.calcsize("P") * 8)'
```

处理器宣传支持64位，不代表厂商装了64位系统；系统支持64位，也不代表当前安装的Termux一定是64位。不要只凭手机型号或内存作决定。

标准仓库链接来自已发布项目台账；本32位仓库远端仍待发布，状态见OPEN_SOURCE_STATUS.json。最终选择还需对应仓库的实际预检，不能由ABI一个字段证明整套能力可用。
