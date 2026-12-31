package local.phone.assistant;

/** Error descriptions kept independent of the vendor and Android runtime. */
final class NativeSpeechErrors {
    static String describe(int code){
        switch(code){
            case 1:return "网络请求超时，当前服务可能依赖网络；不会自动联网重试";
            case 2:return "网络错误，当前服务可能无法离线识别";
            case 3:return "录音失败，请检查麦克风占用和权限";
            case 4:return "识别服务错误，尚不能确认支持本次离线请求";
            case 5:return "服务不兼容或客户端调用失败";
            case 6:return "没有检测到说话，请等待就绪后再开口";
            case 7:return "没有匹配的识别结果，可改用输入法或Whisper";
            case 8:return "识别服务忙，请确认输入法和其他录音已停止";
            case 9:return "权限不足，可能是麦克风或厂商服务调用限制";
            case 10:return "调用过于频繁，请稍后再试";
            case 11:return "识别服务已断开";
            case 12:return "此服务不支持请求的语言";
            case 13:return "请求语言的模型不可用，助手不会自动下载";
            default:return "未分类错误，请保留错误码供排查";
        }
    }
}
