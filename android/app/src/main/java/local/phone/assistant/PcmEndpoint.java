package local.phone.assistant;

/** Optional energy endpoint, not a linguistic VAD. All input samples remain in the WAV. */
final class PcmEndpoint {
    private int frames, voicedFrames, quietFrames;
    private boolean speech;
    private double noise=100;
    private int threshold=400;
    boolean accept(short[] samples,int count){
        if(count<=0||count>samples.length)throw new IllegalArgumentException("invalid PCM block");
        double power=0;
        for(int i=0;i<count;i++){double value=samples[i];power+=value*value;}
        double rms=Math.sqrt(power/count);
        frames+=count;
        // Ignore the first 200 ms for endpoint decisions only, allowing cue decay.
        if(frames<=3200)return false;
        threshold=(int)Math.max(400,Math.min(2000,noise*3));
        if(rms>=threshold){
            voicedFrames+=count;quietFrames=0;
            if(voicedFrames>=1920)speech=true; // at least 120 ms of sustained energy
        }else{
            voicedFrames=0;
            if(speech)quietFrames+=count;
            else noise=.95*noise+.05*rms;
        }
        return speech&&frames>=28800&&quietFrames>=19200; // >=1.8 s window, 1.2 s quiet
    }
    boolean speechDetected(){return speech;}
    int thresholdRms(){return threshold;}
}
