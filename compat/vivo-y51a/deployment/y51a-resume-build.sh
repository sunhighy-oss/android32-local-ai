export LD_LIBRARY_PATH=/data/data/com.termux/files/usr/lib
export PATH=/data/data/com.termux/files/usr/bin:/system/bin
export HOME=/data/data/com.termux/files/home
export PREFIX=/data/data/com.termux/files/usr
export TMPDIR=$PREFIX/tmp
set -e
cd "$HOME/phone-assistant-y51a/native/llama.cpp-b4514"
python - <<'PY'
from pathlib import Path
p=Path('src/llama-mmap.cpp');s=p.read_text()
if '#include <cerrno>' not in s:s='#include <cerrno>\n'+s
# Android API22 exposes madvise, not posix_madvise. Prefetch advice is optional.
s=s.replace('posix_madvise(', 'madvise(').replace('POSIX_MADV_WILLNEED','MADV_WILLNEED').replace('POSIX_MADV_RANDOM','MADV_RANDOM')
p.write_text(s)
PY
cmake --build build --target llama-server -j 2
