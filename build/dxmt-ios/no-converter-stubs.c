/* no-converter-stubs.c - the two symbols the app takes from madeira-d3d12's
 * unix side when the Metal Shader Converter package is absent (CI, or any Mac
 * without the package). build.sh compiles this file only in that case, so a
 * build with the converter links the real definitions instead.
 *
 * madeira_ir_convert: winemetal_unix.c calls it for every D3D12 shader
 * conversion. It reports the refusal in ret_status, as the real one does, so
 * the D3D12 runtime names the failure instead of hitting an undefined symbol.
 * madeira_d3d12_canary_run_log: the in-app canary (ContentView.swift, gate
 * madeira.cfg d3d12 = 1). It reports one failed check, so the gate is not
 * reported as passing. */
#include <stdio.h>
#include "madeira_ir_abi.h"

int madeira_ir_convert(void *args) {
    struct madeira_ir_convert_args *a = (struct madeira_ir_convert_args *)args;
    if (a) {
        a->ret_len = 0;
        a->ret_len2 = 0;
        a->ret_status = MADEIRA_IR_NO_DYLIB;
        a->ret_error_code = 0;
        snprintf(a->ret_note, sizeof a->ret_note,
                 "the shader converter is not built into this app");
    }
    return 0;   /* the call itself succeeded; ret_status carries the outcome */
}

int madeira_d3d12_canary_run_log(const char *fixture_dir, const char *dylib_path,
                                 void (*sink)(const char *), const char *log_path,
                                 const char *build_id) {
    static const char line[] =
        "madeira-d3d12: M1 canary not run: the shader converter is not built into this app\n";
    (void)fixture_dir;
    (void)dylib_path;
    (void)build_id;
    fputs(line, stderr);
    if (sink) sink(line);
    if (log_path && *log_path) {
        FILE *f = fopen(log_path, "w");
        if (f) {
            fputs(line, f);
            fclose(f);
        }
    }
    return 1;
}
