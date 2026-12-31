export LD_LIBRARY_PATH=/data/data/com.termux/files/usr/lib
export PATH=/data/data/com.termux/files/usr/bin:/system/bin
export HOME=/data/data/com.termux/files/home
export PREFIX=/data/data/com.termux/files/usr
export TMPDIR=$PREFIX/tmp
set -e
cd "$HOME/phone-assistant-y51a/native/llama.cpp-b4514"
python - <<'PY'
from pathlib import Path
p=Path('ggml/src/ggml-backend-reg.cpp');s=p.read_text();a=s.index('static ggml_backend_reg_t ggml_backend_load_best(');b=s.index('\nvoid ggml_backend_load_all()',a)
s=s[:a]+'''// Y51A: CPU is statically registered; old libc++ has no filesystem implementation.
static ggml_backend_reg_t ggml_backend_load_best(const char *, bool, const char *) {
    return nullptr;
}
'''+s[b:];p.write_text(s)
PY
cmake --build build --target llama-server -j 1
./build/bin/llama-server --version
