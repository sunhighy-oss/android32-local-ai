package local.phone.assistant;

/** Presentation only: no retry, provider selection, or execution decisions. */
final class TaskPresentation {
    static String label(String state,String stage,String tts,boolean transcript,boolean confirmed,boolean truncated){
        if(state.equals("cancelled"))return "已取消";
        if(state.equals("failed"))return "未完成";
        if(state.equals("queued"))return "排队中";
        if(state.equals("succeeded")){
            if(transcript)return confirmed?"核对文字已发送":"等待核对 · 尚未执行";
            if(tts.equals("partial_failed"))return "文字已生成 · 播报未完整完成";
            if(truncated)return "本段已结束 · 可继续补充";
            return "已完成";
        }
        switch(stage){
            case "scanning_music":return "正在更新音乐库 · 可取消";
            case "preparing_recording":return "准备录音 · 请等待开始提示音";
            case "recording":return "正在录音 · 请说指令";
            case "finalizing_recording":return "正在结束录音 · 暂勿继续说话";
            case "recognizing":return "正在识别 · 已结束收音";
            case "preparing_model":return "正在准备模型 · 无需重复提交";
            case "waiting_model":return "等待模型回答 · 无需重复提交";
            case "generating_and_speaking":return tts.equals("speaking")?"正在生成并分句播报":"正在生成回答";
            case "speaking_remaining":return tts.equals("disabled")?"回答生成收尾中":"回答已生成 · 正在播报";
            case "speaking":return "回答已生成 · 正在播报";
            case "translating":return "正在翻译";
            case "checking":return "正在检查拍摄与识别环境";
            case "capturing":return "正在拍照或处理照片";
            case "ocr":return "正在识别图片文字";
            case "identifying":return "正在辨物 · 请耐心等待";
            case "reply_interrupted":return "回答中断 · 正在结束播报";
            default:return "正在处理";
        }
    }
    static String recovery(String error,boolean hasText){
        if(error==null||error.isEmpty())return "";
        String preserved=hasText?"已收到的文字保留；":"";
        if(error.contains("取消"))return preserved+"任务已取消，不会自动重新执行。";
        if(error.contains("麦克风")||error.contains("录音占用")||error.contains("语音会话"))return preserved+"请先关闭录音窗口、输入法语音或唤醒监听，再重新录音。";
        if(error.contains("未识别到文字")||error.contains("字幕署名")||error.contains("清晰语音"))return preserved+"请在开始提示音后说话；可回放录音，或改用文字输入。";
        if(error.contains("模型")||error.contains("流式")||error.contains("llama"))return preserved+"可先检查设置中的后台连接；若仍失败，请保留错误信息。不会自动重发问题或重播。";
        if(error.contains("权限"))return preserved+"请在Android应用权限设置检查对应权限，再手动重试。";
        if(error.contains("空间")||error.contains("No space"))return preserved+"请先在设置预览存储清理；保留需要的素材后再确认删除。";
        return preserved+"请保留错误信息，检查后再手动重试；不会自动重复执行。";
    }
}
