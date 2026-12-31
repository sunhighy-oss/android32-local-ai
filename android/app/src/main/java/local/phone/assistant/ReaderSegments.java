package local.phone.assistant;

/** UTF-16 boundaries for verbatim TTS; works even without vendor range callbacks. */
final class ReaderSegments {
    static int start(String text,int offset){
        int value=Math.max(0,Math.min(offset,text.length()));
        if(value>0&&value<text.length()&&Character.isLowSurrogate(text.charAt(value))&&Character.isHighSurrogate(text.charAt(value-1)))value--;
        return value;
    }
    static int end(String text,int offset,boolean character){
        int begin=start(text,offset);if(begin>=text.length())return text.length();
        if(character)return begin+Character.charCount(text.codePointAt(begin));
        int limit=Math.min(text.length(),begin+96);
        if(limit<text.length()&&Character.isLowSurrogate(text.charAt(limit))&&Character.isHighSurrogate(text.charAt(limit-1)))limit--;
        if(limit==text.length())return limit;
        int sentence=-1,space=-1;
        for(int i=begin;i<limit;i++){
            char c=text.charAt(i);
            if("。！？!?；;\n".indexOf(c)>=0)sentence=i+1;
            if(Character.isWhitespace(c))space=i+1;
        }
        if(sentence>=begin+16)return sentence;
        if(space>=begin+16)return space;
        return limit;
    }
    static boolean current(String expected,int expectedPosition,int expectedEpoch,String book,int position,int epoch){
        return expected.equals(book)&&expectedPosition==position&&expectedEpoch==epoch;
    }
}
