/* API22 compatibility for process-lifetime TTS libraries. No system libraries changed. */
#include <pthread.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>
#include <limits.h>
#include <stdint.h>

/* Android API23 added DSO-aware registration. These Java-loaded TTS libraries stay
 * loaded for the entire process lifetime, so the API22 pthread registration keeps
 * the same prepare/parent/child callbacks without requiring unload bookkeeping. */
int __register_atfork(void (*prepare)(void), void (*parent)(void),
                     void (*child)(void), void *dso_handle) {
    (void)dso_handle;
    return pthread_atfork(prepare, parent, child);
}

/* Preserve the GNU variant's pointer-returning contract, not the POSIX int ABI. */
char *__gnu_strerror_r(int number, char *buffer, size_t length) {
    if (buffer != NULL && length > 0 && strerror_r(number, buffer, length) == 0)
        return buffer;
    return strerror(number);
}

/* Retain the fortified bounds check rather than silently dropping protection. */
ssize_t __write_chk(int fd, const void *buffer, size_t count, size_t buffer_size) {
    if (count > buffer_size || count > (size_t)SSIZE_MAX)
        abort();
    return write(fd, buffer, count);
}
