"""Build direct JNI TTS probe; does not depend on Android system-context binding."""
from pathlib import Path
source=Path(__file__).with_name('build-tts-probe.py')
code=source.read_text().replace('TtsSynthesisProbe.java','NativeTtsProbe.java').replace('y51a-tts-probe.jar','y51a-native-tts-probe.jar')
exec(compile(code,str(source),'exec'),{'__file__':str(source)})
